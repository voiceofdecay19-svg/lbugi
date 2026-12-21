"""Process whatever file the user dropped on the upload panel (images, PDFs, docs, sheets,
code, audio, video, archives, slides). Optional libraries are imported only when needed."""
from __future__ import annotations

import csv
import json
import shutil
import subprocess
import tarfile
import zipfile
from pathlib import Path

from ._util import fmt_size, gemini, hexed_home, llm, log, run_cmd, vision

_CATS = {
    "image": {"jpg", "jpeg", "png", "gif", "webp", "bmp", "tiff", "svg", "ico"},
    "video": {"mp4", "avi", "mov", "mkv", "wmv", "flv", "webm", "m4v"},
    "audio": {"mp3", "wav", "ogg", "m4a", "aac", "flac", "wma", "opus"},
    "pdf": {"pdf"}, "word": {"doc", "docx"}, "excel": {"xls", "xlsx", "ods"}, "pptx": {"ppt", "pptx"},
    "code": {"py", "js", "ts", "jsx", "tsx", "html", "css", "java", "c", "cpp", "cs", "go", "rs", "rb", "php",
             "swift", "kt", "sh", "sql", "lua"},
    "archive": {"zip", "tar", "gz", "tgz", "bz2", "xz"}, "text": {"txt", "md", "rst", "log"},
    "csv": {"csv", "tsv"}, "json": {"json"}, "xml": {"xml"},
}
_DEFAULT = {"image": "describe", "pdf": "summarize", "word": "summarize", "text": "summarize", "excel": "analyze",
            "csv": "analyze", "json": "analyze", "xml": "analyze", "code": "explain", "audio": "transcribe",
            "video": "info", "archive": "list", "pptx": "summarize"}


def _cat(path: Path) -> str:
    ext = path.suffix.lower().lstrip(".")
    return next((c for c, e in _CATS.items() if ext in e), "unknown")


def _out(src: Path, suffix: str, ext: str | None = None) -> Path:
    return hexed_home("processed") / f"{src.stem}_{suffix}{ext or src.suffix}"


def _short(text: str, n: int = 1800) -> str:
    return text if len(text) <= n else text[:n] + f"… [{len(text)} characters total]"


def _ask(instr: str, text: str) -> str:
    return llm(f"{instr}\n\nCONTENT:\n{text[:30000]}", prefer="or")


def _transform(text: str, action: str, instruction: str) -> str:
    prompts = {
        "summarize": "Summarize this in 4-6 plain spoken sentences. No markdown.",
        "fix": "Fix spelling, grammar and clarity. Return only the corrected full text.",
        "reformat": "Reformat this cleanly with consistent structure. Return only the reformatted text.",
        "translate_hint": "Translate this as the instruction says. Return only the translation.",
        "to_bullet": "Convert this to concise bullet points, one per line starting with '- '.",
    }
    instr = instruction or prompts.get(action, prompts["summarize"])
    if action == "translate_hint" and instruction:
        instr = f"{instruction}. Return only the translation."
    return _ask(instr, text)


# ── per category ─────────────────────────────────────────────────────────────
def _image(path: Path, p: dict) -> str:
    from PIL import Image
    a = p["action"]
    if a in ("describe", "ocr"):
        q = p.get("instruction") or ("Read all text in the image exactly." if a == "ocr" else
                                      "Describe this image in 3-4 plain spoken sentences.")
        mime = "image/jpeg" if path.suffix.lower() in (".jpg", ".jpeg") else "image/png"
        data = path.read_bytes()
        if path.suffix.lower() not in (".jpg", ".jpeg", ".png"):
            import io
            buf = io.BytesIO()
            Image.open(path).convert("RGB").save(buf, "PNG")
            data, mime = buf.getvalue(), "image/png"
        return vision(q, data, mime)
    img = Image.open(path)
    if a == "info":
        return f"{path.name}: {img.width}x{img.height}, {img.format}, {img.mode}, {fmt_size(path.stat().st_size)}."
    if a == "resize":
        if p.get("scale"):
            size = (int(img.width * float(p["scale"])), int(img.height * float(p["scale"])))
        else:
            w, h = p.get("width"), p.get("height")
            if not (w or h):
                return "Give a width, a height or a scale."
            size = (int(w or img.width * int(h) / img.height), int(h or img.height * int(w) / img.width))
        out = _out(path, f"{size[0]}x{size[1]}")
        img.resize(size, Image.LANCZOS).save(out)
        return f"Resized to {size[0]} by {size[1]}, saved as {out.name}."
    if a == "compress":
        out = _out(path, "compressed", ".jpg" if path.suffix.lower() in (".jpg", ".jpeg", ".png") else path.suffix)
        before = path.stat().st_size
        img.convert("RGB").save(out, quality=int(p.get("quality") or 70), optimize=True)
        return f"Compressed from {fmt_size(before)} to {fmt_size(out.stat().st_size)}: {out.name}."
    if a == "convert":
        fmt = (p.get("format") or "png").lower().lstrip(".")
        out = _out(path, "converted", "." + fmt)
        img.convert("RGB" if fmt in ("jpg", "jpeg") else img.mode).save(out)
        return f"Converted to {fmt}: {out.name}."
    return f"I can't {a} an image."


def _pdf_text(path: Path) -> str:
    from pypdf import PdfReader
    return "\n".join((pg.extract_text() or "") for pg in PdfReader(path).pages)


def _pdf(path: Path, p: dict) -> str:
    a = p["action"]
    if a == "info":
        from pypdf import PdfReader
        r = PdfReader(path)
        return f"{path.name}: {len(r.pages)} pages, {fmt_size(path.stat().st_size)}."
    text = _pdf_text(path)
    if not text.strip():
        return "That PDF has no extractable text; it may be a scan."
    if a == "extract_text":
        out = _out(path, "text", ".txt")
        out.write_text(text, encoding="utf-8")
        return f"Extracted {len(text)} characters to {out.name}. Start: {_short(text, 400)}"
    if a == "to_word":
        from docx import Document
        doc = Document()
        for para in text.split("\n\n"):
            doc.add_paragraph(para.strip())
        out = _out(path, "converted", ".docx")
        doc.save(out)
        return f"Converted to Word: {out.name}."
    return _transform(text, a, p.get("instruction", ""))


def _doc_text(path: Path) -> str:
    if path.suffix.lower() == ".docx":
        from docx import Document
        return "\n".join(par.text for par in Document(path).paragraphs)
    return path.read_text(encoding="utf-8", errors="replace")


def _wordlike(path: Path, p: dict) -> str:
    a = p["action"]
    if path.suffix.lower() == ".doc":
        return "Old .doc files aren't supported; save it as .docx first."
    text = _doc_text(path)
    if a == "word_count":
        return f"{len(text.split())} words, {len(text)} characters."
    result = _transform(text, a, p.get("instruction", ""))
    if a in ("fix", "reformat", "translate_hint", "to_bullet") and p.get("save", True):
        out = _out(path, a, ".docx" if path.suffix.lower() == ".docx" else ".txt")
        if out.suffix == ".docx":
            from docx import Document
            doc = Document()
            for line in result.split("\n"):
                doc.add_paragraph(line)
            doc.save(out)
        else:
            out.write_text(result, encoding="utf-8")
        return f"Saved as {out.name}. Preview: {_short(result, 400)}"
    return result


# tabular data -----------------------------------------------------------------
def _rows(path: Path) -> list[list]:
    ext = path.suffix.lower()
    if ext in (".csv", ".tsv"):
        with open(path, newline="", encoding="utf-8-sig", errors="replace") as f:
            return list(csv.reader(f, delimiter="\t" if ext == ".tsv" else ","))
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    return [["" if c is None else c for c in row] for row in wb.active.iter_rows(values_only=True)]


def _num(v):
    try:
        return float(str(v).replace(",", ""))
    except Exception:
        return None


def _table(path: Path, p: dict) -> str:
    rows = _rows(path)
    if not rows:
        return "The file is empty."
    head, body = [str(h) for h in rows[0]], rows[1:]
    a = p["action"]
    col = p.get("column")
    idx = head.index(col) if col in head else None
    if col and idx is None:
        return f"No column called {col}. Columns are: {', '.join(head)}."

    def save(rs: list[list], tag: str) -> str:
        out = _out(path, tag, ".csv")
        with open(out, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerows([head] + rs)
        return out.name

    if a == "info":
        return f"{len(body)} rows, {len(head)} columns: {', '.join(head)}."
    if a == "stats":
        parts = []
        for i, h in enumerate(head):
            vals = [n for n in (_num(r[i]) for r in body if i < len(r)) if n is not None]
            if vals and len(vals) >= len(body) * 0.6:
                parts.append(f"{h}: min {min(vals):g}, max {max(vals):g}, mean {sum(vals) / len(vals):.2f}")
        return f"{len(body)} rows. " + ("; ".join(parts) or "No numeric columns.")
    if a == "filter":
        if idx is None:
            return "Which column?"
        v, cond = str(p.get("value", "")), (p.get("condition") or "equals").lower()

        def ok(cell):
            c = str(cell)
            if cond == "contains":
                return v.lower() in c.lower()
            if cond in ("gt", "lt"):
                x, y = _num(c), _num(v)
                return x is not None and y is not None and (x > y if cond == "gt" else x < y)
            return c.lower() == v.lower()
        kept = [r for r in body if idx < len(r) and ok(r[idx])]
        return f"{len(kept)} of {len(body)} rows match. Saved as {save(kept, 'filtered')}."
    if a == "sort":
        if idx is None:
            return "Which column?"
        asc = p.get("ascending", True)
        keyf = lambda r: (_num(r[idx]) is None, _num(r[idx]) if _num(r[idx]) is not None else str(r[idx]))  # noqa: E731
        return f"Sorted by {col}. Saved as {save(sorted(body, key=keyf, reverse=not asc), 'sorted')}."
    if a == "convert":
        fmt = (p.get("format") or "csv").lower()
        out = _out(path, "converted", "." + fmt)
        if fmt == "json":
            out.write_text(json.dumps([dict(zip(head, r)) for r in body], indent=2, default=str), encoding="utf-8")
        elif fmt == "xlsx":
            import openpyxl
            wb = openpyxl.Workbook()
            for r in rows:
                wb.active.append(list(r))
            wb.save(out)
        else:
            save(body, "converted")
        return f"Converted to {fmt}: {out.name}."
    sample = "\n".join(",".join(map(str, r)) for r in rows[:40])
    return _ask(p.get("instruction") or "Analyze this table: what it contains, notable patterns, anything odd. "
                "4-5 plain spoken sentences.", f"{len(body)} rows. Header: {head}\n{sample}")


def _json(path: Path, p: dict) -> str:
    a = p["action"]
    raw = path.read_text(encoding="utf-8", errors="replace")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        return f"Invalid JSON: {e}"
    if a == "validate":
        return "Valid JSON."
    if a == "format":
        out = _out(path, "formatted")
        out.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return f"Formatted: {out.name}."
    if a == "to_csv":
        items = data if isinstance(data, list) else [data]
        keys = sorted({k for i in items if isinstance(i, dict) for k in i})
        out = _out(path, "converted", ".csv")
        with open(out, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=keys)
            w.writeheader()
            w.writerows([i for i in items if isinstance(i, dict)])
        return f"Converted to CSV: {out.name}."
    return _ask(p.get("instruction") or "Describe this JSON's structure and contents in 3-4 spoken sentences.", raw)


def _xml(path: Path, p: dict) -> str:
    import xml.dom.minidom as md
    raw = path.read_text(encoding="utf-8", errors="replace")
    try:
        dom = md.parseString(raw)
    except Exception as e:
        return f"Invalid XML: {e}"
    if p["action"] == "validate":
        return "Valid XML."
    if p["action"] == "format":
        out = _out(path, "formatted")
        out.write_text(dom.toprettyxml(indent="  "), encoding="utf-8")
        return f"Formatted: {out.name}."
    return _ask(p.get("instruction") or "Describe this XML in 3-4 spoken sentences.", raw)


def _code(path: Path, p: dict) -> str:
    a = p["action"]
    if a == "run":
        from .code_helper import run_file
        return run_file(path)
    src = path.read_text(encoding="utf-8", errors="replace")
    if a in ("explain", "review"):
        what = "Explain what this code does" if a == "explain" else "Review this code for bugs and improvements"
        return _ask(p.get("instruction") or f"{what} in 4-5 plain spoken sentences. No markdown.", src)
    if a in ("fix", "optimize", "document", "test"):
        from ._util import clean_code
        verb = {"fix": "Fix all bugs in", "optimize": "Optimize", "document": "Add docstrings and comments to",
                "test": "Write a complete unit test file for"}[a]
        new = clean_code(_ask(f"{verb} this code. {p.get('instruction', '')} Return ONLY the code in one fenced block.", src))
        out = _out(path, a)
        out.write_text(new, encoding="utf-8")
        return f"Done. Saved as {out.name} in your processed folder; the original is untouched."
    return f"I can't {a} code."


# media -------------------------------------------------------------------------
def _ff(args: list[str], out: Path) -> str:
    if not shutil.which("ffmpeg"):
        return "ffmpeg isn't installed; I need it for audio and video work."
    rc, msg = run_cmd(["ffmpeg", "-y", "-loglevel", "error", *args, str(out)], timeout=900)
    return f"Done: {out.name}." if rc == 0 else f"ffmpeg failed: {msg[-200:]}"


def _info(path: Path) -> str:
    if not shutil.which("ffprobe"):
        return f"{path.name}: {fmt_size(path.stat().st_size)}."
    rc, out = run_cmd(["ffprobe", "-v", "error", "-show_entries", "format=duration,bit_rate:stream=codec_name,width,height",
                       "-of", "json", str(path)])
    try:
        j = json.loads(out)
        dur = float(j["format"].get("duration", 0))
        streams = ", ".join(f"{s.get('codec_name')}" + (f" {s['width']}x{s['height']}" if "width" in s else "")
                            for s in j.get("streams", []))
        return f"{path.name}: {int(dur // 60)} min {int(dur % 60)} s, {streams}, {fmt_size(path.stat().st_size)}."
    except Exception:
        return f"{path.name}: {fmt_size(path.stat().st_size)}."


def _transcribe(path: Path, video: bool = False) -> str:
    tmp = hexed_home("processed") / f"{path.stem}_speech.mp3"
    msg = _ff(["-i", str(path), "-vn", "-ac", "1", "-ar", "16000", "-b:a", "48k"], tmp)
    src = tmp if tmp.exists() else path
    if not tmp.exists() and path.stat().st_size > 18_000_000:
        return msg
    mime = "audio/mpeg" if src.suffix == ".mp3" else f"audio/{src.suffix.lstrip('.')}"
    text = gemini("Transcribe this audio verbatim. Return only the transcript.", audio=(src.read_bytes(), mime))
    out = _out(path, "transcript", ".txt")
    out.write_text(text, encoding="utf-8")
    return f"Transcript saved as {out.name}. Start: {_short(text, 500)}"


def _av(path: Path, p: dict, video: bool) -> str:
    a = p["action"]
    if a == "info":
        return _info(path)
    if a == "transcribe":
        return _transcribe(path, video)
    if a == "trim":
        args = ["-i", str(path)]
        if p.get("start"):
            args = ["-ss", str(p["start"])] + args
        if p.get("end"):
            args += ["-to", str(p["end"])]
        return _ff(args + ["-c", "copy"], _out(path, "trimmed"))
    if a == "convert":
        fmt = (p.get("format") or ("mp4" if video else "mp3")).lstrip(".")
        return _ff(["-i", str(path)], _out(path, "converted", "." + fmt))
    if video and a == "extract_audio":
        return _ff(["-i", str(path), "-vn"], _out(path, "audio", "." + (p.get("format") or "mp3").lstrip(".")))
    if video and a == "extract_frame":
        return _ff(["-ss", str(p.get("timestamp") or "00:00:01"), "-i", str(path), "-frames:v", "1"],
                   _out(path, "frame", ".png"))
    if video and a == "compress":
        crf = str(max(18, min(40, 51 - int(p.get("quality") or 50) // 3)))
        return _ff(["-i", str(path), "-c:v", "libx264", "-preset", "veryfast", "-crf", crf, "-c:a", "aac"],
                   _out(path, "compressed", ".mp4"))
    return f"I can't {a} that."


def _archive(path: Path, p: dict) -> str:
    a = p["action"]
    is_zip = zipfile.is_zipfile(path)
    if a == "list":
        names = zipfile.ZipFile(path).namelist() if is_zip else tarfile.open(path).getnames()
        return f"{len(names)} entries: " + ", ".join(names[:25]) + (" …" if len(names) > 25 else "")
    if a == "extract":
        dest = Path(p["destination"]).expanduser() if p.get("destination") else hexed_home("extracted") / path.stem
        dest.mkdir(parents=True, exist_ok=True)
        root = dest.resolve()
        if is_zip:
            with zipfile.ZipFile(path) as z:
                for m in z.namelist():
                    if not str((dest / m).resolve()).startswith(str(root)):
                        return "That archive tries to write outside its folder; I refused to extract it."
                z.extractall(dest)
        else:
            with tarfile.open(path) as t:
                for m in t.getmembers():
                    if not str((dest / m.name).resolve()).startswith(str(root)):
                        return "That archive tries to write outside its folder; I refused to extract it."
                t.extractall(dest)
        return f"Extracted to {dest}."
    return f"I can't {a} an archive."


def _pptx(path: Path, p: dict) -> str:
    from pptx import Presentation
    prs = Presentation(path)
    slides = []
    for i, s in enumerate(prs.slides, 1):
        texts = [sh.text_frame.text for sh in s.shapes if sh.has_text_frame and sh.text_frame.text.strip()]
        slides.append(f"Slide {i}: " + " | ".join(texts))
    text = "\n".join(slides)
    if p["action"] == "extract_text":
        out = _out(path, "text", ".txt")
        out.write_text(text, encoding="utf-8")
        return f"{len(slides)} slides extracted to {out.name}."
    return _ask(p.get("instruction") or "Summarize this presentation in 4-6 plain spoken sentences.", text)


def file_processor(parameters=None, player=None, speak=None, **_) -> str:
    p = dict(parameters or {})
    raw = (p.get("file_path") or "").strip().strip('"')
    if not raw:
        return "No file is loaded. Drop one onto the upload panel first."
    path = Path(raw).expanduser()
    if not path.is_file():
        return f"I can't find {raw}."
    cat = _cat(path)
    if cat == "unknown":
        return f"I don't know how to process .{path.suffix.lstrip('.')} files."
    p["action"] = (p.get("action") or _DEFAULT.get(cat, "info")).lower().strip()
    if p.get("instruction") and p["action"] in ("describe", "summarize", "analyze", "explain"):
        pass  # instruction flows into the handlers
    log(player, f"SYS: file → {cat}/{p['action']} ({path.name})")
    try:
        handlers = {
            "image": _image, "pdf": _pdf, "word": _wordlike, "text": _wordlike, "excel": _table, "csv": _table,
            "json": _json, "xml": _xml, "code": _code, "archive": _archive, "pptx": _pptx,
            "audio": lambda pa, pr: _av(pa, pr, False), "video": lambda pa, pr: _av(pa, pr, True),
        }
        return _short(handlers[cat](path, p))
    except ImportError as e:
        return f"That needs a package that isn't installed: {e.name}."
    except Exception as e:
        return f"File processing failed: {str(e)[:200]}"
