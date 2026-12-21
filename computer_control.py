"""Low-level mouse/keyboard control, on-screen element finding (vision), and form-fill data."""
from __future__ import annotations

import io
import random
import shutil
import string
import subprocess
import time
from datetime import datetime

from ._util import IS_LINUX, IS_MAC, IS_WIN, gemini, hexed_home, log, parse_json

MOD = "command" if IS_MAC else "ctrl"
_FIRST = ["Alex", "Jordan", "Taylor", "Morgan", "Casey", "Riley", "Sam", "Jamie", "Avery", "Quinn"]
_LAST = ["Smith", "Rivera", "Nguyen", "Kowalski", "Okafor", "Silva", "Tanaka", "Haddad", "Meyer", "Lindgren"]
_CITIES = ["Austin", "Berlin", "Lisbon", "Toronto", "Osaka", "Denver", "Dublin", "Oslo"]


def _paste_text(pg, text: str) -> None:
    try:
        import pyperclip
        pyperclip.copy(text)
        pg.hotkey(MOD, "v")
    except Exception:
        pg.write(text, interval=0.01)


def _random(kind: str) -> str:
    kind = (kind or "name").lower()
    first, last = random.choice(_FIRST), random.choice(_LAST)
    rnd = lambda n: "".join(random.choices(string.ascii_lowercase + string.digits, k=n))  # noqa: E731
    return {
        "first_name": first, "last_name": last, "name": f"{first} {last}", "full_name": f"{first} {last}",
        "email": f"{first}.{last}{random.randint(10, 99)}@example.com".lower(),
        "username": f"{first}{last}{random.randint(100, 999)}".lower(),
        "password": "".join(random.choices(string.ascii_letters + string.digits + "!@#$%", k=16)),
        "phone": "+1" + "".join(random.choices(string.digits, k=10)), "city": random.choice(_CITIES),
        "number": str(random.randint(1, 9999)), "text": rnd(12),
        "address": f"{random.randint(10, 999)} {random.choice(_LAST)} Street, {random.choice(_CITIES)}",
    }.get(kind, rnd(10))


def _locate(description: str):
    """Ask a vision model where something is. Returns (x, y) in real screen pixels or None."""
    import pyautogui
    img = pyautogui.screenshot().convert("RGB")
    sw, sh = pyautogui.size()
    small = img.copy()
    small.thumbnail((1600, 1600))
    buf = io.BytesIO()
    small.save(buf, "JPEG", quality=85)
    raw = gemini(
        f"Find this UI element on the screenshot: {description}\n"
        'Reply with JSON only: {"found":true,"box_2d":[ymin,xmin,ymax,xmax]} using coordinates normalised to 0-1000, '
        'or {"found":false}.', images=[(buf.getvalue(), "image/jpeg")], json_mode=True)
    data = parse_json(raw)
    if isinstance(data, list):
        data = data[0] if data else {}
    box = data.get("box_2d") if isinstance(data, dict) else None
    if not box or data.get("found") is False or len(box) != 4:
        return None
    ymin, xmin, ymax, xmax = box
    return int((xmin + xmax) / 2000 * sw), int((ymin + ymax) / 2000 * sh)


def computer_control(parameters=None, response=None, player=None, **_) -> str:
    p = parameters or {}
    a = (p.get("action") or "").lower()
    try:
        import pyautogui
    except ImportError:
        return "pyautogui isn't installed, so I can't control the mouse and keyboard."
    pyautogui.FAILSAFE = True
    pyautogui.PAUSE = 0.05
    log(player, f"SYS: control → {a}")
    x, y = p.get("x"), p.get("y")

    try:
        if a in ("type", "smart_type"):
            text = p.get("text") or ""
            if a == "smart_type" or not text.isascii():
                if p.get("clear_first", True) and a == "smart_type":
                    pyautogui.hotkey(MOD, "a")
                    pyautogui.press("backspace")
                _paste_text(pyautogui, text)
            else:
                pyautogui.write(text, interval=0.01)
            return "Typed."
        if a == "clear_field":
            pyautogui.hotkey(MOD, "a")
            pyautogui.press("backspace")
            return "Cleared."
        if a in ("click", "double_click", "right_click"):
            kw = {"x": x, "y": y} if x is not None and y is not None else {}
            {"click": pyautogui.click, "double_click": pyautogui.doubleClick, "right_click": pyautogui.rightClick}[a](**kw)
            return f"{a.replace('_', ' ').title()}ed."
        if a == "hotkey":
            keys = [k.strip().lower() for k in (p.get("keys") or "").replace(" ", "").split("+") if k]
            if not keys:
                return "Which keys?"
            pyautogui.hotkey(*["command" if (k == "cmd" or (k in ("ctrl", "control") and IS_MAC and False)) else k
                               for k in keys])
            return f"Pressed {'+'.join(keys)}."
        if a == "press":
            pyautogui.press((p.get("key") or "enter").lower())
            return f"Pressed {p.get('key') or 'enter'}."
        if a == "scroll":
            amt = int(p.get("amount") or 3) * 100
            d = (p.get("direction") or "down").lower()
            if d in ("left", "right"):
                pyautogui.hscroll(amt if d == "right" else -amt)
            else:
                pyautogui.scroll(amt if d == "up" else -amt)
            return "Scrolled."
        if a == "move":
            if x is None or y is None:
                return "I need x and y."
            pyautogui.moveTo(x, y, duration=0.2)
            return "Moved."
        if a == "copy":
            pyautogui.hotkey(MOD, "c")
            time.sleep(0.2)
            try:
                import pyperclip
                return f"Copied: {pyperclip.paste()[:300]}"
            except Exception:
                return "Copied."
        if a == "paste":
            if p.get("text"):
                _paste_text(pyautogui, p["text"])
            else:
                pyautogui.hotkey(MOD, "v")
            return "Pasted."
        if a == "screenshot":
            from pathlib import Path
            path = Path(p["path"]) if p.get("path") else hexed_home("screenshots") / f"shot_{datetime.now():%H%M%S}.png"
            pyautogui.screenshot(str(path))
            return f"Saved screenshot to {path}."
        if a == "wait":
            time.sleep(min(float(p.get("seconds") or 1), 30))
            return "Waited."
        if a == "focus_window":
            title = p.get("title") or ""
            if IS_WIN:
                import pygetwindow as gw
                wins = gw.getWindowsWithTitle(title)
                if not wins:
                    return f"No window matching {title}."
                w = wins[0]
                if w.isMinimized:
                    w.restore()
                w.activate()
            elif IS_MAC:
                subprocess.run(["osascript", "-e", f'tell application "{title}" to activate'])
            elif shutil.which("wmctrl"):
                subprocess.run(["wmctrl", "-a", title])
            else:
                return "I need wmctrl installed to focus windows on Linux."
            return f"Focused {title}."
        if a in ("screen_find", "screen_click"):
            desc = p.get("description") or ""
            pos = _locate(desc)
            if not pos:
                return f"I couldn't see '{desc}' on the screen."
            if a == "screen_click":
                pyautogui.click(*pos)
                return f"Clicked {desc}."
            return f"Found {desc} at {pos[0]}, {pos[1]}."
        if a == "random_data":
            return _random(p.get("type") or "name")
        if a == "user_data":
            from memory.memory_manager import load_memory
            field = (p.get("field") or "name").lower()
            ident = load_memory().get("identity", {})
            entry = ident.get(field) or ident.get(f"user_{field}")
            return entry["value"] if entry else f"I don't know your {field} yet."
        return f"Unknown control action: {a}"
    except Exception as e:
        return f"Control action failed: {e}"
