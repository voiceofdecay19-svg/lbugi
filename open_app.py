"""Open apps and websites on Windows, macOS and Linux."""
from __future__ import annotations

import re
import shutil
import subprocess
import time
import webbrowser

from ._util import IS_LINUX, IS_MAC, IS_WIN, log, open_uri

_SITES = {
    "youtube": "https://youtube.com", "gmail": "https://mail.google.com", "google": "https://google.com",
    "github": "https://github.com", "reddit": "https://reddit.com", "twitter": "https://x.com", "x": "https://x.com",
    "chatgpt": "https://chatgpt.com", "claude": "https://claude.ai", "netflix": "https://netflix.com",
    "maps": "https://maps.google.com", "google maps": "https://maps.google.com", "linkedin": "https://linkedin.com",
}

_WIN = {
    "chrome": "chrome", "google chrome": "chrome", "edge": "msedge", "microsoft edge": "msedge", "firefox": "firefox",
    "notepad": "notepad", "calculator": "calc", "calc": "calc", "paint": "mspaint", "explorer": "explorer",
    "file explorer": "explorer", "files": "explorer", "cmd": "cmd", "command prompt": "cmd", "terminal": "wt",
    "powershell": "powershell", "task manager": "taskmgr", "settings": "ms-settings:", "word": "winword",
    "excel": "excel", "powerpoint": "powerpnt", "outlook": "outlook", "vscode": "code", "vs code": "code",
    "visual studio code": "code", "obs": "obs64", "snipping tool": "snippingtool", "camera": "microsoft.windows.camera:",
}
_MAC = {
    "chrome": "Google Chrome", "vscode": "Visual Studio Code", "vs code": "Visual Studio Code", "terminal": "Terminal",
    "settings": "System Settings", "edge": "Microsoft Edge", "word": "Microsoft Word", "excel": "Microsoft Excel",
    "powerpoint": "Microsoft PowerPoint", "files": "Finder", "calculator": "Calculator", "notes": "Notes",
}
_LINUX = {
    "chrome": ["google-chrome", "chromium", "chromium-browser"], "vscode": ["code"], "vs code": ["code"],
    "terminal": ["gnome-terminal", "konsole", "x-terminal-emulator", "xterm"],
    "files": ["nautilus", "dolphin", "thunar", "nemo"], "calculator": ["gnome-calculator", "kcalc"],
    "settings": ["gnome-control-center", "systemsettings"], "text editor": ["gedit", "kate", "mousepad"],
}


def _looks_like_url(s: str) -> bool:
    return s.startswith(("http://", "https://", "www.")) or bool(re.fullmatch(r"[\w-]+(\.[\w-]+)+(/\S*)?", s))


def _start_menu_search(name: str) -> bool:
    try:
        import pyautogui
        pyautogui.press("win")
        time.sleep(0.6)
        pyautogui.write(name, interval=0.03)
        time.sleep(0.9)
        pyautogui.press("enter")
        return True
    except Exception:
        return False


def _popen(cmd) -> bool:
    try:
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=not IS_WIN)
        return True
    except Exception:
        return False


def open_app(parameters=None, response=None, player=None, **_) -> str:
    name = ((parameters or {}).get("app_name") or "").strip()
    if not name:
        return "Which app should I open?"
    key = name.lower()
    log(player, f"SYS: opening {name}")

    if _looks_like_url(key):
        url = name if name.startswith("http") else "https://" + name
        webbrowser.open(url)
        return f"Opened {url}."
    if key in _SITES:
        webbrowser.open(_SITES[key])
        return f"Opened {name} in the browser."

    if IS_WIN:
        import os
        target = _WIN.get(key, name)
        try:
            os.startfile(target)  # type: ignore[attr-defined]
            return f"Opened {name}."
        except OSError:
            pass
        exe = shutil.which(target)
        if exe and _popen([exe]):
            return f"Opened {name}."
        if _start_menu_search(name):
            return f"Searched the Start menu for {name} and launched the top result."
        return f"I couldn't find an app called {name}."

    if IS_MAC:
        app = _MAC.get(key, name)
        for candidate in (app, name.title()):
            if subprocess.run(["open", "-a", candidate], capture_output=True).returncode == 0:
                return f"Opened {candidate}."
        return f"I couldn't find an app called {name}."

    if IS_LINUX:
        for cand in _LINUX.get(key, []) + [key, key.replace(" ", "-")]:
            exe = shutil.which(cand)
            if exe and _popen([exe]):
                return f"Opened {name}."
        if shutil.which("gtk-launch") and subprocess.run(["gtk-launch", key.replace(" ", "-")],
                                                         capture_output=True).returncode == 0:
            return f"Opened {name}."
        return f"I couldn't find an app called {name}."

    return open_uri(name) and f"Opened {name}." or f"I couldn't open {name}."
