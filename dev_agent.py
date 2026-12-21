"""Builds a complete multi-file project: plan → write → install deps → open editor → run → self-fix."""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import venv
from pathlib import Path

from ._util import IS_WIN, clean_code, hexed_home, llm, llm_json, log, open_path

MAX_FIX_ROUNDS = 3


def _safe_rel(base: Path, rel: str) -> Path | None:
    target = (base / rel).resolve()
    return target if str(target).startswith(str(base.resolve())) else None


def _write_files(base: Path, files: list[dict]) -> list[str]:
    written = []
    for f in files:
        t = _safe_rel(base, f.get("path", ""))
        if not t or "content" not in f:
            continue
        t.parent.mkdir(parents=True, exist_ok=True)
        t.write_text(f["content"], encoding="utf-8")
        written.append(f["path"])
    return written


def _venv_python(base: Path) -> str:
    return str(base / ".venv" / ("Scripts/python.exe" if IS_WIN else "bin/python"))


def dev_agent(parameters=None, player=None, speak=None, **_) -> str:
    p = parameters or {}
    desc = (p.get("description") or "").strip()
    if not desc:
        return "What should the project do?"
    lang = (p.get("language") or "python").lower()
    timeout = int(p.get("timeout") or 30)

    log(player, "SYS: dev agent planning…")
    plan = llm_json(
        f"Plan a small, working {lang} project: {desc}\nReturn JSON: "
        '{"project_name":"snake_case","entry":"relative path of the file to run","packages":["pip/npm packages"],'
        '"files":[{"path":"relative/path","purpose":"one line"}]}. Maximum 8 files, include a README.md.')
    name = re.sub(r"\W+", "_", (p.get("project_name") or plan.get("project_name") or "project").lower()).strip("_")
    base = hexed_home("projects") / name
    n = 2
    while base.exists():
        base = hexed_home("projects") / f"{name}_{n}"
        n += 1
    base.mkdir(parents=True)
    entry = plan.get("entry") or "main.py"
    files_plan = plan.get("files") or [{"path": entry, "purpose": desc}]
    outline = "\n".join(f"- {f['path']}: {f.get('purpose', '')}" for f in files_plan)

    for f in files_plan:
        log(player, f"SYS: writing {f['path']}")
        code = clean_code(llm(
            f"Project: {desc}\nLanguage: {lang}\nFile plan:\n{outline}\n\nWrite the COMPLETE contents of {f['path']} "
            "so the whole project works together. Return ONLY the file in one fenced block.", prefer="gemini"))
        _write_files(base, [{"path": f["path"], "content": code}])

    pkgs = [x for x in (plan.get("packages") or []) if re.fullmatch(r"[\w.\-\[\]=<>~!,]+", str(x))]
    py = sys.executable
    if lang in ("python", "py") and pkgs:
        log(player, "SYS: installing dependencies in a project venv…")
        try:
            venv.create(base / ".venv", with_pip=True)
            py = _venv_python(base)
            (base / "requirements.txt").write_text("\n".join(pkgs) + "\n", encoding="utf-8")
            subprocess.run([py, "-m", "pip", "install", "-r", "requirements.txt"], cwd=base, timeout=400,
                           capture_output=True)
        except Exception as e:
            log(player, f"ERR: dependency install failed — {e}")
    elif lang in ("javascript", "js", "node") and pkgs and shutil.which("npm"):
        subprocess.run(["npm", "init", "-y"], cwd=base, capture_output=True)
        subprocess.run(["npm", "install", *pkgs], cwd=base, timeout=400, capture_output=True)

    code_cli = shutil.which("code")
    if code_cli:
        subprocess.Popen([code_cli, str(base)])
    else:
        open_path(base)

    runner = {".py": [py], ".js": ["node"], ".ts": ["npx", "ts-node"], ".go": ["go", "run"], ".rb": ["ruby"],
              ".sh": ["bash"]}.get(Path(entry).suffix)
    if not runner:
        return f"Built {len(files_plan)} files in {base}. I didn't run it (unknown entry type)."

    status = ""
    for attempt in range(MAX_FIX_ROUNDS + 1):
        log(player, f"SYS: running {entry} (attempt {attempt + 1})")
        try:
            r = subprocess.run(runner + [entry], cwd=base, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            status = f"It was still running after {timeout} seconds, which usually means a GUI or server started fine."
            break
        except FileNotFoundError:
            status = f"{runner[0]} isn't installed, so I couldn't run it."
            break
        if r.returncode == 0:
            status = "It ran cleanly."
            break
        err = (r.stderr or r.stdout)[-2500:]
        status = f"It still fails: {err[-200:]}"
        if attempt == MAX_FIX_ROUNDS:
            break
        sources = "\n\n".join(f"### {f['path']}\n{(base / f['path']).read_text(encoding='utf-8', errors='replace')[:6000]}"
                              for f in files_plan if (base / f["path"]).exists())
        try:
            fix = llm_json(f"The project crashed.\nERROR:\n{err}\n\nFILES:\n{sources}\n\nReturn JSON "
                           '{"files":[{"path":"...","content":"FULL corrected file"}]} with only the files that must change.')
            _write_files(base, fix.get("files", []))
        except Exception as e:
            status = f"Couldn't auto-fix: {e}"
            break
    return f"Project '{base.name}' is in {base} with {len(files_plan)} files. {status}"
