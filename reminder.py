"""Reminders: persisted to config/reminders.json and fired by an in-app scheduler.

They fire while Hexed is running; ones that came due while it was closed fire at next launch.
"""
from __future__ import annotations

import json
import threading
import time
import uuid
from datetime import datetime, timedelta

from ._util import BASE_DIR, log, notify

STORE = BASE_DIR / "config" / "reminders.json"
_lock = threading.Lock()
_thread: threading.Thread | None = None
_ui = None
_speak = None


def _load() -> list[dict]:
    try:
        return json.loads(STORE.read_text(encoding="utf-8"))
    except Exception:
        return []


def _save(items: list[dict]) -> None:
    STORE.parent.mkdir(parents=True, exist_ok=True)
    STORE.write_text(json.dumps(items, indent=2), encoding="utf-8")


def _fire(item: dict, missed: bool = False) -> None:
    msg = item["message"]
    notify("Hexed reminder", msg)
    log(_ui, f"SYS: ⏰ reminder — {msg}")
    if _speak:
        late = " (it came due while you were away)" if missed else ""
        _speak(f"[REMINDER DUE] The user asked to be reminded{late}: {msg}. Tell them now, briefly.")


def _loop() -> None:
    while True:
        now = datetime.now()
        with _lock:
            items = _load()
            changed = False
            for it in items:
                if it.get("done"):
                    continue
                when = datetime.fromisoformat(it["when"])
                if when <= now:
                    it["done"] = True
                    changed = True
                    _fire(it, missed=(now - when) > timedelta(minutes=2))
            if changed:
                _save([i for i in items if not i.get("done") or
                       datetime.fromisoformat(i["when"]) > now - timedelta(days=1)])
        time.sleep(5)


def start(ui=None, speak=None) -> None:
    global _thread, _ui, _speak
    _ui, _speak = ui, speak
    if _thread and _thread.is_alive():
        return
    _thread = threading.Thread(target=_loop, daemon=True, name="hexed-reminders")
    _thread.start()


def reminder(parameters=None, response=None, player=None, **_) -> str:
    p = parameters or {}
    try:
        when = datetime.strptime(f"{p['date']} {p['time']}", "%Y-%m-%d %H:%M")
    except Exception:
        return "I need the date as YYYY-MM-DD and the time as HH:MM."
    if when <= datetime.now():
        return "That time has already passed."
    message = (p.get("message") or "Reminder").strip()
    with _lock:
        items = _load()
        items.append({"id": uuid.uuid4().hex[:8], "when": when.isoformat(timespec="minutes"),
                      "message": message, "done": False})
        _save(items)
    start(player or _ui, _speak)
    log(player, f"SYS: reminder set for {when:%a %d %b %H:%M}")
    return (f"Reminder set for {when:%A %B %d at %I:%M %p}. "
            "It fires while Hexed is running, or when you next launch it.")
