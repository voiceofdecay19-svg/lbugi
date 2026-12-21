"""File and folder management. Deletes go to the trash, never permanent."""
from __future__ import annotations

import os
import shutil
import time
from datetime import datetime
from pathlib import Path

from ._util import fmt_size, log, resolve_path, user_dir

_SKIP_DIRS = {"node_modules", ".git", "__pycache__", "AppData", "Library", ".cache", "$Recycle.Bin", "venv", ".venv"}


def _walk(root: Path, max_seconds: float = 15.0):
    deadline = time.time() + max_seconds
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in _SKIP_DIRS and not d.startswith(".")]
        yield Path(dirpath), files
        if time.time() > deadline:
            return


def file_controller(parameters=None, player=None, **_) -> str:
    p = parameters or {}
    action = (p.get("action") or "").lower()
    path = resolve_path(p.get("path"), default="desktop")
    log(player, f"SYS: files → {action} {path.name}")
    try:
        if action == "list":
            if not path.is_dir():
                return f"{path} is not a folder."
            items = sorted(path.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))
            shown = [("[folder] " if i.is_dir() else "") + i.name for i in items[:40]]
            more = f" …and {len(items) - 40} more." if len(items) > 40 else ""
            return f"{path.name} has {len(items)} items: " + ", ".join(shown) + more if items else f"{path.name} is empty."

        if action == "create_folder":
            path.mkdir(parents=True, exist_ok=True)
            return f"Created folder {path}."

        if action == "create_file":
            if path.exists():
                return f"{path.name} already exists. Use write to overwrite it."
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(p.get("content") or "", encoding="utf-8")
            return f"Created {path}."

        if action == "write":
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(p.get("content") or "", encoding="utf-8")
            return f"Wrote {path.name}."

        if action == "read":
            if not path.is_file():
                return f"{path} isn't a file."
            text = path.read_text(encoding="utf-8", errors="replace")
            return text[:6000] + (f"\n[truncated, {len(text)} characters total]" if len(text) > 6000 else "")

        if action == "delete":
            if not path.exists():
                return f"{path} doesn't exist."
            try:
                from send2trash import send2trash
            except ImportError:
                return "I won't delete without send2trash installed (it keeps deletions recoverable)."
            send2trash(str(path))
            return f"Moved {path.name} to the trash."

        if action in ("move", "copy"):
            dest = resolve_path(p.get("destination"), default="desktop")
            if not path.exists():
                return f"{path} doesn't exist."
            dest.parent.mkdir(parents=True, exist_ok=True)
            target = dest / path.name if dest.is_dir() else dest
            if target.exists():
                return f"{target} already exists; I won't overwrite it."
            if action == "move":
                shutil.move(str(path), str(target))
            elif path.is_dir():
                shutil.copytree(path, target)
            else:
                shutil.copy2(path, target)
            return f"{action.title()}d {path.name} to {target.parent}."

        if action == "rename":
            new = p.get("new_name")
            if not new or not path.exists():
                return "I need an existing path and a new name."
            target = path.with_name(Path(new).name)
            if target.exists():
                return f"{target.name} already exists."
            path.rename(target)
            return f"Renamed to {target.name}."

        if action == "find":
            name, ext = (p.get("name") or "").lower(), (p.get("extension") or "").lower()
            if ext and not ext.startswith("."):
                ext = "." + ext
            root = path if p.get("path") else user_dir("home")
            hits = []
            for d, files in _walk(root):
                for f in files:
                    if (not name or name in f.lower()) and (not ext or f.lower().endswith(ext)):
                        hits.append(d / f)
                        if len(hits) >= 15:
                            break
                if len(hits) >= 15:
                    break
            return "Found: " + "; ".join(str(h) for h in hits) if hits else "Nothing matched."

        if action == "largest":
            root = path if p.get("path") else user_dir("home")
            sizes = []
            for d, files in _walk(root, 20):
                for f in files:
                    try:
                        sizes.append(((d / f).stat().st_size, d / f))
                    except OSError:
                        pass
            sizes.sort(reverse=True)
            n = int(p.get("count") or 5)
            return "Largest files: " + "; ".join(f"{fp.name} {fmt_size(s)}" for s, fp in sizes[:n])

        if action == "disk_usage":
            u = shutil.disk_usage(path if path.exists() else Path.home())
            return f"{fmt_size(u.used)} used of {fmt_size(u.total)}, {fmt_size(u.free)} free."

        if action == "organize_desktop":
            from .desktop import desktop_control
            return desktop_control({"action": "organize", "mode": p.get("mode") or "by_type"}, player)

        if action == "info":
            if not path.exists():
                return f"{path} doesn't exist."
            st = path.stat()
            kind = "folder" if path.is_dir() else "file"
            return (f"{path.name}: {kind}, {fmt_size(st.st_size)}, modified "
                    f"{datetime.fromtimestamp(st.st_mtime):%Y-%m-%d %H:%M}, located in {path.parent}.")

        return f"Unknown file action: {action}"
    except Exception as e:
        return f"File operation failed: {e}"
