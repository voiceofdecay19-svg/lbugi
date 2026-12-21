"""Write, edit, explain, run and build single code files."""
from __future__ import annotations

import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from ._util import IS_WIN, clean_code, hexed_home, llm, log, open_path, resolve_path

_EXT = {"python": ".py", "py": ".py", "javascript": ".js", "js": ".js", "typescript": ".ts", "ts": ".ts",
        "html": ".html", "css": ".css", "java": ".java", "c": ".c", "cpp": ".cpp", "c++": ".cpp", "csharp": ".cs",
        "c#": ".cs", "go": ".go", "rust": ".rs", "ruby": ".rb", "php": ".php", "bash": ".sh", "shell": ".sh",
        "powershell": ".ps1", "sql": ".sql", "lua": ".lua", "kotlin": ".kt", "swift": ".swift"}
_RUNNERS = {".py": [sys.executable], ".js": ["node"], ".sh": ["bash"], ".ps1": ["powershell", "-File"],
            ".rb": ["ruby"], ".php": ["php"], ".go": ["go", "run"], ".lua": ["lua"], ".ts": ["npx", "ts-node"]}


def run_file(path: Path, args: str = "", timeout: int = 30) -> str:
    runner = _RUNNERS.get(path.suffix.lower())
    if path.suffix.lower() == ".html":
        open_path(path)
        return "Opened the page in your browser."
    if not runner:
        return f"I don't know how to run {path.suffix} files."
    try:
        r = subprocess.run(runner + [str(path)] + shlex.split(args or "", posix=not IS_WIN), capture_output=True,
                           text=True, timeout=timeout, cwd=str(path.parent))
        out = ((r.stdout or "") + (r.stderr or "")).strip()
        head = "Ran fine." if r.returncode == 0 else f"Exited with code {r.returncode}."
        return f"{head} Output: {out[:1500]}" if out else head
    except subprocess.TimeoutExpired:
        return f"Still running after {timeout} seconds, so I stopped it."
    except FileNotFoundError:
        return f"{runner[0]} isn't installed."


def _build(path: Path, args: str = "") -> str:
    ext, d = path.suffix.lower(), path.parent
    if ext == ".py":
        r = subprocess.run([sys.executable, "-m", "py_compile", str(path)], capture_output=True, text=True)
        return "Syntax check passed." if r.returncode == 0 else f"Syntax error: {r.stderr[:600]}"
    cmds = {".java": ["javac", str(path)], ".c": ["gcc", str(path), "-o", str(path.with_suffix(""))],
            ".cpp": ["g++", str(path), "-o", str(path.with_suffix(""))], ".go": ["go", "build", str(path)],
            ".rs": ["rustc", str(path)]}
    if (d / "package.json").exists():
        cmds[ext] = ["npm", "run", "build"]
    cmd = cmds.get(ext)
    if not cmd or not shutil.which(cmd[0]):
        return f"No build toolchain found for {ext} files."
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=str(d), timeout=180)
    return "Build succeeded." if r.returncode == 0 else f"Build failed: {(r.stderr or r.stdout)[:800]}"


def code_helper(parameters=None, player=None, speak=None, **_) -> str:
    p = parameters or {}
    action = (p.get("action") or "auto").lower()
    desc = (p.get("description") or "").strip()
    lang = (p.get("language") or "python").lower()
    fpath = resolve_path(p["file_path"]) if p.get("file_path") else None
    timeout = int(p.get("timeout") or 30)

    if action == "auto":
        if p.get("code") and not fpath:
            action = "explain"
        elif fpath and desc:
            action = "edit"
        elif fpath:
            action = "run"
        else:
            action = "write"
    log(player, f"SYS: code → {action}")
    try:
        if action == "write":
            if not desc:
                return "What should the code do?"
            ext = _EXT.get(lang, ".py")
            raw = llm(f"Write a complete, working {lang} program: {desc}\nReturn ONLY the code in one fenced block, "
                      "no explanation. Include brief comments.", prefer="gemini")
            code = clean_code(raw)
            if p.get("output_path"):
                out = resolve_path(p["output_path"])
                if out.suffix == "":
                    out = out / (re.sub(r"\W+", "_", desc.lower())[:30].strip("_") + ext)
            else:
                out = hexed_home("code") / (re.sub(r"\W+", "_", desc.lower())[:30].strip("_") + ext)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(code, encoding="utf-8")
            return f"Wrote {out.name} ({len(code.splitlines())} lines) to {out.parent}."

        if action == "edit":
            if not fpath or not fpath.is_file():
                return "Which file should I edit?"
            src = fpath.read_text(encoding="utf-8", errors="replace")
            raw = llm(f"Apply this change to the file below: {desc}\nReturn the COMPLETE updated file in one fenced "
                      f"block, nothing else.\n\nFILE {fpath.name}:\n{src[:40000]}", prefer="gemini")
            new = clean_code(raw)
            fpath.with_suffix(fpath.suffix + ".bak").write_text(src, encoding="utf-8")
            fpath.write_text(new, encoding="utf-8")
            return f"Updated {fpath.name}. The original is saved as {fpath.name}.bak."

        if action == "explain":
            code = p.get("code") or (fpath.read_text(encoding="utf-8", errors="replace") if fpath and fpath.is_file() else "")
            if not code:
                return "Give me some code or a file to explain."
            return llm(f"Explain this code in 3-5 plain spoken sentences, no markdown:\n{code[:30000]}", prefer="or")

        if action == "run":
            if not fpath or not fpath.is_file():
                return "Which file should I run?"
            return run_file(fpath, p.get("args") or "", timeout)

        if action == "build":
            if not fpath or not fpath.is_file():
                return "Which file should I build?"
            return _build(fpath, p.get("args") or "")

        return f"Unknown code action: {action}"
    except subprocess.TimeoutExpired:
        return "That took too long and was stopped."
    except Exception as e:
        return f"Code task failed: {e}"
