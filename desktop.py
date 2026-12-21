"""Desktop control: wallpaper, tidy-up (moves, never deletes), listing, stats."""
from __future__ import annotations

import shutil
import subprocess
from collections import Counter
from datetime import datetime
from pathlib import Path

import requests

from ._util import IS_LINUX, IS_MAC, IS_WIN, fmt_size, hexed_home, log, run_cmd, user_dir

_TYPES = {
    "Images": {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".svg", ".heic"},
    "Videos": {".mp4", ".mov", ".avi", ".mkv", ".webm"},
    "Audio": {".mp3", ".wav", ".flac", ".m4a", ".ogg"},
    "Documents": {".pdf", ".doc", ".docx", ".txt", ".md", ".odt", ".rtf", ".ppt", ".pptx"},
    "Spreadsheets": {".xls", ".xlsx", ".csv", ".ods"},
    "Code": {".py", ".js", ".ts", ".html", ".css", ".java", ".c", ".cpp", ".go", ".rs", ".json", ".sh"},
    "Archives": {".zip", ".rar", ".7z", ".tar", ".gz"},
    "Installers": {".exe", ".msi", ".dmg", ".pkg", ".deb", ".appimage"},
}


def _category(path: Path) -> str:
    ext = path.suffix.lower()
    for name, exts in _TYPES.items():
        if ext in exts:
            return name
    return "Other"


def _loose_files(desktop: Path) -> list[Path]:
    keep = {".lnk", ".url", ".ini"}
    return [f for f in desktop.iterdir()
            if f.is_file() and not f.name.startswith(".") and f.suffix.lower() not in keep]


def _move_into(files: list[Path], base: Path, mode: str) -> int:
    n = 0
    for f in files:
        sub = _category(f) if mode == "by_type" else datetime.fromtimestamp(f.stat().st_mtime).strftime("%Y-%m")
        target_dir = base / sub
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / f.name
        if target.exists():
            target = target_dir / f"{f.stem}_{int(datetime.now().timestamp())}{f.suffix}"
        shutil.move(str(f), str(target))
        n += 1
    return n


def _set_wallpaper(path: Path) -> str:
    path = path.resolve()
    if not path.is_file():
        return f"{path} isn't a file."
    if IS_WIN:
        import ctypes
        ctypes.windll.user32.SystemParametersInfoW(20, 0, str(path), 3)  # type: ignore[attr-defined]
    elif IS_MAC:
        run_cmd(["osascript", "-e", f'tell application "System Events" to set picture of every desktop to "{path}"'])
    else:
        for key in ("picture-uri", "picture-uri-dark"):
            run_cmd(["gsettings", "set", "org.gnome.desktop.background", key, f"file://{path}"])
    return f"Wallpaper set to {path.name}."


def desktop_control(parameters=None, player=None, **_) -> str:
    p = parameters or {}
    action = (p.get("action") or "").lower()
    desktop = user_dir("desktop")
    task = (p.get("task") or "").lower()
    if action == "task":  # natural-language fallback
        for key in ("organize", "clean", "list", "stats"):
            if key in task:
                action = key
                break
        else:
            return "I can organize, clean, list or show stats for the desktop, or set the wallpaper."
    log(player, f"SYS: desktop → {action}")
    try:
        if action == "wallpaper":
            return _set_wallpaper(Path(p.get("path") or ""))
        if action == "wallpaper_url":
            url = p.get("url") or ""
            r = requests.get(url, timeout=20)
            r.raise_for_status()
            ext = ".png" if "png" in r.headers.get("content-type", "") else ".jpg"
            dest = hexed_home("wallpapers") / f"wallpaper_{datetime.now():%Y%m%d_%H%M%S}{ext}"
            dest.write_bytes(r.content)
            return _set_wallpaper(dest)
        if action == "organize":
            n = _move_into(_loose_files(desktop), desktop / "Organized", p.get("mode") or "by_type")
            return f"Organized {n} files into folders on your desktop. Nothing was deleted."
        if action == "clean":
            stamp = datetime.now().strftime("%Y-%m-%d")
            n = _move_into(_loose_files(desktop), desktop / f"Cleanup {stamp}", "by_type")
            return f"Moved {n} loose files into a Cleanup {stamp} folder. Nothing was deleted."
        if action == "list":
            names = sorted(i.name for i in desktop.iterdir() if not i.name.startswith("."))
            return f"{len(names)} items on the desktop: " + ", ".join(names[:30]) if names else "The desktop is empty."
        if action == "stats":
            files = [f for f in desktop.iterdir() if f.is_file()]
            counts = Counter(_category(f) for f in files)
            total = sum(f.stat().st_size for f in files)
            folders = sum(1 for i in desktop.iterdir() if i.is_dir())
            return (f"{len(files)} files ({fmt_size(total)}) and {folders} folders. "
                    + ", ".join(f"{c} {k}" for k, c in counts.most_common()))
        return f"Unknown desktop action: {action}"
    except Exception as e:
        return f"Desktop action failed: {e}"
