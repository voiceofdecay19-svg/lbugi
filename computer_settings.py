"""System controls: volume, brightness, windows, tabs, power, dark mode, Wi-Fi ... on all 3 OSes."""
from __future__ import annotations

import re
import shutil
import subprocess
import threading
import time
from datetime import datetime

from ._util import IS_LINUX, IS_MAC, IS_WIN, hexed_home, log, run_cmd, user_dir

MOD = "command" if IS_MAC else "ctrl"
POWER_DELAY = 15
_pending: threading.Timer | None = None


def _pg():
    import pyautogui
    pyautogui.FAILSAFE = True
    return pyautogui


def _num(v, default=None):
    m = re.search(r"-?\d+", str(v or ""))
    return int(m.group()) if m else default


# ── volume ───────────────────────────────────────────────────────────────────
def _win_endpoint():
    from ctypes import POINTER, cast
    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
    dev = AudioUtilities.GetSpeakers()
    if hasattr(dev, "EndpointVolume"):  # newer pycaw
        return dev.EndpointVolume
    iface = dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
    return cast(iface, POINTER(IAudioEndpointVolume))


def get_volume() -> int | None:
    try:
        if IS_WIN:
            return round(_win_endpoint().GetMasterVolumeLevelScalar() * 100)
        if IS_MAC:
            return _num(run_cmd(["osascript", "-e", "output volume of (get volume settings)"])[1])
        rc, out = run_cmd(["pactl", "get-sink-volume", "@DEFAULT_SINK@"])
        m = re.search(r"(\d+)%", out)
        return int(m.group(1)) if m else None
    except Exception:
        return None


def set_volume(level: int) -> bool:
    level = max(0, min(100, level))
    try:
        if IS_WIN:
            _win_endpoint().SetMasterVolumeLevelScalar(level / 100, None)
            return True
        if IS_MAC:
            return run_cmd(["osascript", "-e", f"set volume output volume {level}"])[0] == 0
        if shutil.which("pactl"):
            return run_cmd(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{level}%"])[0] == 0
        return run_cmd(["amixer", "-D", "pulse", "sset", "Master", f"{level}%"])[0] == 0
    except Exception:
        return False


def _volume_step(delta: int) -> str:
    cur = get_volume()
    if cur is not None and set_volume(cur + delta):
        return f"Volume {max(0, min(100, cur + delta))} percent."
    key = "volumeup" if delta > 0 else "volumedown"  # fall back to media keys (2% per press)
    try:
        _pg().press(key, presses=max(1, abs(delta) // 2))
        return "Volume adjusted."
    except Exception as e:
        return f"Couldn't change the volume: {e}"


def _mute(on: bool | None) -> str:
    try:
        if IS_WIN:
            ep = _win_endpoint()
            ep.SetMute(int(not ep.GetMute()) if on is None else int(on), None)
        elif IS_MAC:
            muted = "true" if on is not False else "false"
            run_cmd(["osascript", "-e", f"set volume output muted {muted}"])
        else:
            run_cmd(["pactl", "set-sink-mute", "@DEFAULT_SINK@", "toggle" if on is None else ("1" if on else "0")])
        return "Done."
    except Exception:
        _pg().press("volumemute")
        return "Toggled mute."


# ── brightness ───────────────────────────────────────────────────────────────
def _brightness(delta: int | None = None, absolute: int | None = None) -> str:
    try:
        if IS_WIN:
            ps_get = "(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness).CurrentBrightness"
            cur = _num(run_cmd(["powershell", "-NoProfile", "-Command", ps_get], 10)[1], 50)
            target = absolute if absolute is not None else cur + (delta or 0)
            target = max(0, min(100, target))
            ps = ("(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods)"
                  f".WmiSetBrightness(1,{target})")
            rc, out = run_cmd(["powershell", "-NoProfile", "-Command", ps], 10)
            return f"Brightness {target} percent." if rc == 0 else "This display doesn't support software brightness."
        if IS_MAC:
            steps = max(1, abs(delta or 10) // 6)
            code = 144 if (delta or 0) >= 0 else 145
            for _ in range(steps):
                run_cmd(["osascript", "-e", f'tell application "System Events" to key code {code}'])
            return "Brightness adjusted."
        if shutil.which("brightnessctl"):
            arg = f"{absolute}%" if absolute is not None else f"{abs(delta or 10)}%{'+' if (delta or 0) >= 0 else '-'}"
            run_cmd(["brightnessctl", "set", arg])
            return "Brightness adjusted."
        if shutil.which("xbacklight"):
            run_cmd(["xbacklight", "-set" if absolute is not None else ("-inc" if (delta or 0) >= 0 else "-dec"),
                     str(absolute if absolute is not None else abs(delta or 10))])
            return "Brightness adjusted."
        return "I need brightnessctl installed to change brightness on Linux."
    except Exception as e:
        return f"Brightness change failed: {e}"


# ── power ────────────────────────────────────────────────────────────────────
def _power_now(kind: str) -> None:
    if IS_WIN:
        cmd = {"shutdown": ["shutdown", "/s", "/t", "0"], "restart": ["shutdown", "/r", "/t", "0"]}[kind]
    elif IS_MAC:
        verb = {"shutdown": "shut down", "restart": "restart"}[kind]
        cmd = ["osascript", "-e", f'tell app "System Events" to {verb}']
    else:
        cmd = ["systemctl", "poweroff" if kind == "shutdown" else "reboot"]
    subprocess.Popen(cmd)


def _schedule_power(kind: str) -> str:
    global _pending
    if _pending:
        _pending.cancel()
    _pending = threading.Timer(POWER_DELAY, _power_now, args=(kind,))
    _pending.daemon = True
    _pending.start()
    return f"{kind.title()} in {POWER_DELAY} seconds. Say cancel {kind} to stop it."


def _cancel_power() -> str:
    global _pending
    if _pending and _pending.is_alive():
        _pending.cancel()
        _pending = None
        return "Cancelled."
    return "Nothing was scheduled."


# ── misc OS ──────────────────────────────────────────────────────────────────
def _lock() -> str:
    if IS_WIN:
        subprocess.Popen(["rundll32.exe", "user32.dll,LockWorkStation"])
    elif IS_MAC:
        subprocess.Popen(["pmset", "displaysleepnow"])
    else:
        subprocess.Popen(["loginctl", "lock-session"])
    return "Locked."


def _sleep() -> str:
    if IS_WIN:
        subprocess.Popen(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"])
    elif IS_MAC:
        subprocess.Popen(["pmset", "sleepnow"])
    else:
        subprocess.Popen(["systemctl", "suspend"])
    return "Going to sleep."


def _wifi(on: bool) -> str:
    if IS_WIN:
        rc, out = run_cmd(["netsh", "interface", "set", "interface", "name=Wi-Fi",
                           f"admin={'enabled' if on else 'disabled'}"])
        return "Wi-Fi " + ("on." if on else "off.") if rc == 0 else "Windows needs administrator rights for that."
    if IS_MAC:
        rc, out = run_cmd("networksetup -listallhardwareports | awk '/Wi-Fi/{getline; print $2}'", shell=True)
        dev = out.strip() or "en0"
        run_cmd(["networksetup", "-setairportpower", dev, "on" if on else "off"])
        return "Wi-Fi " + ("on." if on else "off.")
    rc, _ = run_cmd(["nmcli", "radio", "wifi", "on" if on else "off"])
    return "Wi-Fi " + ("on." if on else "off.") if rc == 0 else "I need NetworkManager (nmcli) for that."


def _dark_mode(dark: bool) -> str:
    if IS_WIN:
        for name in ("AppsUseLightTheme", "SystemUsesLightTheme"):
            run_cmd(["reg", "add", r"HKCU\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
                     "/v", name, "/t", "REG_DWORD", "/d", "0" if dark else "1", "/f"])
    elif IS_MAC:
        run_cmd(["osascript", "-e", 'tell app "System Events" to tell appearance preferences to set dark mode to '
                 + ("true" if dark else "false")])
    else:
        run_cmd(["gsettings", "set", "org.gnome.desktop.interface", "color-scheme",
                 "prefer-dark" if dark else "default"])
    return "Dark mode on." if dark else "Light mode on."


_PROTECTED = {"explorer", "system", "csrss", "winlogon", "svchost", "services", "lsass", "dwm", "finder", "systemd",
              "init", "python", "pythonw", "hexed"}


def _close_app(name: str) -> str:
    import psutil
    name = (name or "").strip().lower().replace(".exe", "")
    if len(name) < 3:
        return "Which app should I close?"
    hits = []
    for pr in psutil.process_iter(["name"]):
        n = (pr.info["name"] or "").lower().replace(".exe", "")
        if name in n and n not in _PROTECTED:
            hits.append(pr)
    for pr in hits:
        try:
            pr.terminate()
        except Exception:
            pass
    return f"Closed {name}." if hits else f"{name} doesn't seem to be running."


def _screenshot() -> str:
    path = hexed_home("screenshots") / f"screenshot_{datetime.now():%Y%m%d_%H%M%S}.png"
    _pg().screenshot(str(path))
    return f"Screenshot saved as {path.name} in your Hexed folder."


def _type_text(text: str) -> str:
    if not text:
        return "What should I type?"
    try:
        import pyperclip
        pyperclip.copy(text)
        _pg().hotkey(MOD, "v")
    except Exception:
        _pg().write(text, interval=0.01)
    return "Typed it."


def _hot(*keys, msg="Done."):
    def fn(v=None, d=""):
        _pg().hotkey(*keys)
        return msg
    return fn


def _press(key, msg="Done."):
    def fn(v=None, d=""):
        _pg().press(key)
        return msg
    return fn


def _scroll(sign):
    def fn(v=None, d=""):
        _pg().scroll(sign * (_num(v, 5) * 100))
        return "Scrolled."
    return fn


_ACTIONS = {
    "volume_up": lambda v, d: _volume_step(_num(v, 10)),
    "volume_down": lambda v, d: _volume_step(-_num(v, 10)),
    "volume_set": lambda v, d: (f"Volume {_num(v)} percent." if _num(v) is not None and set_volume(_num(v))
                                else "Tell me the volume level, 0 to 100."),
    "mute": lambda v, d: _mute(True),
    "unmute": lambda v, d: _mute(False),
    "toggle_mute": lambda v, d: _mute(None),
    "brightness_up": lambda v, d: _brightness(delta=_num(v, 10)),
    "brightness_down": lambda v, d: _brightness(delta=-_num(v, 10)),
    "brightness_set": lambda v, d: _brightness(absolute=_num(v, 50)),
    "minimize": _hot("command", "m") if IS_MAC else _hot("win", "down"),
    "maximize": _hot("ctrl", "command", "f") if IS_MAC else _hot("win", "up"),
    "snap_left": _hot("win", "left"), "snap_right": _hot("win", "right"),
    "fullscreen": _hot("ctrl", "command", "f") if IS_MAC else _press("f11"),
    "close_window": _hot("command", "w") if IS_MAC else _hot("alt", "f4"),
    "switch_window": _hot("command", "tab") if IS_MAC else _hot("alt", "tab"),
    "show_desktop": _press("f11") if IS_MAC else _hot("win", "d"),
    "close_app": lambda v, d: _close_app(v),
    "new_tab": _hot(MOD, "t"), "close_tab": _hot(MOD, "w"), "reopen_tab": _hot(MOD, "shift", "t"),
    "next_tab": _hot("ctrl", "tab"), "prev_tab": _hot("ctrl", "shift", "tab"),
    "refresh": _hot(MOD, "r"), "back": _hot("command", "[") if IS_MAC else _hot("alt", "left"),
    "forward": _hot("command", "]") if IS_MAC else _hot("alt", "right"),
    "scroll_up": _scroll(1), "scroll_down": _scroll(-1),
    "page_up": _press("pageup"), "page_down": _press("pagedown"), "scroll_top": _press("home"), "scroll_bottom": _press("end"),
    "zoom_in": _hot(MOD, "="), "zoom_out": _hot(MOD, "-"), "zoom_reset": _hot(MOD, "0"),
    "select_all": _hot(MOD, "a"), "copy": _hot(MOD, "c"), "paste": _hot(MOD, "v"), "cut": _hot(MOD, "x"),
    "undo": _hot(MOD, "z"), "save": _hot(MOD, "s"), "find": _hot(MOD, "f"),
    "enter": _press("enter"), "escape": _press("esc"),
    "play_pause": _press("playpause"), "next_track": _press("nexttrack"), "prev_track": _press("prevtrack"),
    "screenshot": lambda v, d: _screenshot(),
    "type_text": lambda v, d: _type_text(v or ""),
    "lock": lambda v, d: _lock(), "sleep": lambda v, d: _sleep(),
    "shutdown": lambda v, d: _schedule_power("shutdown"), "restart": lambda v, d: _schedule_power("restart"),
    "cancel_shutdown": lambda v, d: _cancel_power(),
    "wifi_on": lambda v, d: _wifi(True), "wifi_off": lambda v, d: _wifi(False),
    "dark_mode": lambda v, d: _dark_mode(True), "light_mode": lambda v, d: _dark_mode(False),
}


def _resolve(action: str, desc: str, value) -> str | None:
    a = (action or "").strip().lower().replace(" ", "_").replace("-", "_")
    if a in _ACTIONS:
        return a
    t = f"{action} {desc}".lower().replace("_", " ")
    has = lambda *w: all(x in t for x in w)  # noqa: E731
    if "cancel" in t and any(k in t for k in ("shutdown", "restart", "shut down")):
        return "cancel_shutdown"
    if "shut" in t and "down" in t or "shutdown" in t or "power off" in t:
        return "shutdown"
    if "restart" in t or "reboot" in t:
        return "restart"
    if "unmute" in t:
        return "unmute"
    if "mute" in t:
        return "mute"
    if "volume" in t or "louder" in t or "quieter" in t:
        if has("up") or "louder" in t or "increase" in t or "raise" in t:
            return "volume_up"
        if has("down") or "quieter" in t or "lower" in t or "decrease" in t:
            return "volume_down"
        return "volume_set" if _num(value) is not None or _num(t) is not None else "volume_up"
    if "bright" in t:
        if "up" in t or "increase" in t or "brighter" in t:
            return "brightness_up"
        if "down" in t or "decrease" in t or "dim" in t:
            return "brightness_down"
        return "brightness_set"
    for kw, key in (("screenshot", "screenshot"), ("lock", "lock"), ("sleep", "sleep"), ("dark", "dark_mode"),
                    ("light mode", "light_mode"), ("minimi", "minimize"), ("maximi", "maximize"),
                    ("fullscreen", "fullscreen"), ("full screen", "fullscreen"), ("new tab", "new_tab"),
                    ("close tab", "close_tab"), ("next tab", "next_tab"), ("previous tab", "prev_tab"),
                    ("refresh", "refresh"), ("reload", "refresh"), ("zoom in", "zoom_in"), ("zoom out", "zoom_out"),
                    ("desktop", "show_desktop"), ("switch", "switch_window"), ("scroll up", "scroll_up"),
                    ("scroll down", "scroll_down"), ("type", "type_text"), ("close", "close_app" if value else "close_window")):
        if kw in t:
            return key
    if "wifi" in t or "wi-fi" in t:
        return "wifi_off" if ("off" in t or "disable" in t) else "wifi_on"
    return None


def computer_settings(parameters=None, response=None, player=None, **_) -> str:
    p = parameters or {}
    action, desc, value = p.get("action") or "", p.get("description") or "", p.get("value")
    key = _resolve(action, desc, value)
    if not key:
        return f"I don't know how to do '{action or desc}'."
    log(player, f"SYS: system → {key}")
    try:
        return _ACTIONS[key](value, desc)
    except ImportError as e:
        return f"That needs a package that isn't installed: {e.name}."
    except Exception as e:
        return f"{key} failed: {e}"
