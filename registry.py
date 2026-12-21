"""Single place that maps tool names to implementations.

Modules are imported on first use, so a missing optional dependency only breaks its own tool.
"""
from __future__ import annotations

import importlib
import inspect
import threading
import traceback

_TOOLS = {
    "open_app":          ("open_app", "open_app"),
    "weather_report":    ("weather_report", "weather_action"),
    "browser_control":   ("browser_control", "browser_control"),
    "file_controller":   ("file_controller", "file_controller"),
    "send_message":      ("send_message", "send_message"),
    "reminder":          ("reminder", "reminder"),
    "youtube_video":     ("youtube_video", "youtube_video"),
    "file_processor":    ("file_processor", "file_processor"),
    "screen_process":    ("screen_processor", "screen_process"),
    "computer_settings": ("computer_settings", "computer_settings"),
    "desktop_control":   ("desktop", "desktop_control"),
    "code_helper":       ("code_helper", "code_helper"),
    "dev_agent":         ("dev_agent", "dev_agent"),
    "web_search":        ("web_search", "web_search"),
    "computer_control":  ("computer_control", "computer_control"),
    "game_updater":      ("game_updater", "game_updater"),
    "flight_finder":     ("flight_finder", "flight_finder"),
    "data_analysis":     ("data_analysis", "data_analysis"),
    "show_screen":       ("data_analysis", "show_screen"),
}

# Slow tools run in a thread; Hexed announces the result when they finish.
BACKGROUND = {"dev_agent", "flight_finder"}


def tool_names() -> list[str]:
    return list(_TOOLS)


def call_tool(name: str, args: dict, ui=None, speak=None) -> str:
    """Run a tool synchronously and return its text result."""
    if name not in _TOOLS:
        return f"Unknown tool: {name}"
    args = dict(args or {})
    if name == "file_processor" and not args.get("file_path") and ui is not None:
        cur = getattr(ui, "current_file", None)
        if cur:
            args["file_path"] = cur
    mod_name, fn_name = _TOOLS[name]
    fn = getattr(importlib.import_module(f"actions.{mod_name}"), fn_name)
    accepted = inspect.signature(fn).parameters
    kwargs = {"parameters": args}
    for key, val in (("response", None), ("player", ui), ("speak", speak), ("session_memory", None)):
        if key in accepted:
            kwargs[key] = val
    res = fn(**kwargs)
    return "Done." if res is None or res == "" else str(res)


def run_tool(name: str, args: dict, ui=None, speak=None, allow_background: bool = True) -> str:
    if allow_background and name in BACKGROUND and speak is not None:
        def worker():
            try:
                res = call_tool(name, args, ui, speak)
            except Exception as e:
                traceback.print_exc()
                res = f"failed: {e}"
            speak(f"[BACKGROUND TASK FINISHED — {name}] Result: {res}\n"
                  "Tell the user the outcome briefly, in your own words.")
        threading.Thread(target=worker, daemon=True).start()
        return f"{name} is running in the background. Tell the user it is underway; the result will arrive shortly."
    return call_tool(name, args, ui, speak)


def startup(ui=None, speak=None) -> None:
    """Start the background schedulers (reminders, scheduled game updates)."""
    try:
        from actions import reminder as _rem
        _rem.start(ui, speak)
    except Exception:
        traceback.print_exc()
    try:
        from actions import game_updater as _gu
        _gu.start_scheduler(ui, speak)
    except Exception:
        traceback.print_exc()
