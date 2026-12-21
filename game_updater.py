"""Steam / Epic Games: list, install, update, download status, scheduled updates."""
from __future__ import annotations

import difflib
import json
import re
import threading
import time
from datetime import datetime
from pathlib import Path

from ._util import BASE_DIR, IS_LINUX, IS_MAC, IS_WIN, fmt_size, log, open_uri

SCHEDULE = BASE_DIR / "config" / "game_schedule.json"
_sched_thread: threading.Thread | None = None
_ui = None
_speak = None


# ── Steam ────────────────────────────────────────────────────────────────────
def _steam_root() -> Path | None:
    cands = []
    if IS_WIN:
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
                cands.append(Path(winreg.QueryValueEx(k, "SteamPath")[0]))
        except Exception:
            pass
        cands += [Path(r"C:\Program Files (x86)\Steam"), Path(r"C:\Program Files\Steam")]
    elif IS_MAC:
        cands.append(Path.home() / "Library/Application Support/Steam")
    else:
        h = Path.home()
        cands += [h / ".steam/steam", h / ".local/share/Steam", h / ".var/app/com.valvesoftware.Steam/.local/share/Steam"]
    return next((c for c in cands if (c / "steamapps").exists()), None)


def _steam_libraries(root: Path) -> list[Path]:
    libs = [root / "steamapps"]
    vdf = root / "steamapps" / "libraryfolders.vdf"
    if vdf.exists():
        for m in re.finditer(r'"path"\s+"([^"]+)"', vdf.read_text(encoding="utf-8", errors="ignore")):
            lib = Path(m.group(1).replace("\\\\", "\\")) / "steamapps"
            if lib.exists() and lib not in libs:
                libs.append(lib)
    return libs


def _acf(path: Path) -> dict:
    return dict(re.findall(r'"(\w+)"\s+"([^"]*)"', path.read_text(encoding="utf-8", errors="ignore")))


def _steam_games() -> list[dict]:
    root = _steam_root()
    if not root:
        return []
    games = []
    for lib in _steam_libraries(root):
        for f in lib.glob("appmanifest_*.acf"):
            try:
                d = _acf(f)
                flags = int(d.get("StateFlags", 0))
                to_dl, dl = int(d.get("BytesToDownload", 0) or 0), int(d.get("BytesDownloaded", 0) or 0)
                games.append({"name": d.get("name", f.stem), "appid": d.get("appid", ""), "flags": flags,
                              "needs_update": bool(flags & 2) or (to_dl > dl), "to_dl": to_dl, "dl": dl})
            except Exception:
                continue
    return sorted(games, key=lambda g: g["name"].lower())


# ── Epic ─────────────────────────────────────────────────────────────────────
def _epic_manifests() -> Path | None:
    p = (Path(r"C:\ProgramData\Epic\EpicGamesLauncher\Data\Manifests") if IS_WIN else
         Path.home() / "Library/Application Support/Epic/EpicGamesLauncher/Data/Manifests" if IS_MAC else None)
    return p if p and p.exists() else None


def _epic_games() -> list[dict]:
    d = _epic_manifests()
    if not d:
        return []
    out = []
    for f in d.glob("*.item"):
        try:
            j = json.loads(f.read_text(encoding="utf-8", errors="ignore"))
            out.append({"name": j.get("DisplayName", f.stem), "app": j.get("AppName", ""),
                        "incomplete": bool(j.get("bIsIncompleteInstall"))})
        except Exception:
            continue
    return sorted(out, key=lambda g: g["name"].lower())


def _match(name: str, games: list[dict]) -> dict | None:
    name = name.lower()
    sub = [g for g in games if name in g["name"].lower()]
    if sub:
        return sub[0]
    close = difflib.get_close_matches(name, [g["name"].lower() for g in games], n=1, cutoff=0.6)
    return next((g for g in games if g["name"].lower() == close[0]), None) if close else None


# ── actions ──────────────────────────────────────────────────────────────────
def _downloads_active() -> bool:
    return any(g["to_dl"] > g["dl"] for g in _steam_games())


def _watch_then_shutdown(speak) -> None:
    def run():
        deadline = time.time() + 8 * 3600
        quiet = 0
        while time.time() < deadline:
            quiet = 0 if _downloads_active() else quiet + 1
            if quiet >= 3:  # idle for ~90 s
                from .computer_settings import computer_settings
                if speak:
                    speak("[BACKGROUND TASK FINISHED — game_updater] Downloads are done; the PC will shut down in 15 "
                          "seconds unless the user says cancel shutdown. Tell them.")
                computer_settings({"action": "shutdown"})
                return
            time.sleep(30)
    threading.Thread(target=run, daemon=True).start()


def _update(platform: str, game: str, speak, shutdown: bool) -> str:
    notes = []
    if platform in ("steam", "both"):
        games = _steam_games()
        if not games and not _steam_root():
            notes.append("Steam isn't installed here.")
        else:
            targets = [_match(game, games)] if game else [g for g in games if g["needs_update"]]
            targets = [t for t in targets if t]
            if game and not targets:
                notes.append(f"I couldn't find '{game}' in your Steam library.")
            for t in targets:
                open_uri(f"steam://install/{t['appid']}")
                time.sleep(1)
            if targets:
                notes.append("Steam is updating " + ", ".join(t["name"] for t in targets[:6]) + ".")
            elif not game:
                open_uri("steam://open/downloads")
                notes.append("All Steam games are up to date.")
    if platform in ("epic", "both"):
        if not _epic_manifests():
            notes.append("Epic Games Launcher not found.")
        else:
            open_uri("com.epicgames.launcher://store/library")
            notes.append("Opened the Epic launcher; it updates games itself when auto-update is on.")
    if shutdown:
        _watch_then_shutdown(speak)
        notes.append("I'll shut the PC down once downloads finish.")
    return " ".join(notes)


def _status() -> str:
    active = [g for g in _steam_games() if g["to_dl"] > g["dl"]]
    if not active:
        return "No Steam downloads in progress."
    return "; ".join(f"{g['name']} {100 * g['dl'] // max(g['to_dl'], 1)}% ({fmt_size(g['to_dl'] - g['dl'])} left)"
                     for g in active)


# ── scheduler ────────────────────────────────────────────────────────────────
def _load_sched() -> dict | None:
    try:
        return json.loads(SCHEDULE.read_text(encoding="utf-8"))
    except Exception:
        return None


def _sched_loop() -> None:
    last_run = ""
    while True:
        s = _load_sched()
        now = datetime.now()
        key = now.strftime("%Y-%m-%d")
        if s and now.hour == s["hour"] and now.minute == s["minute"] and last_run != key:
            last_run = key
            try:
                msg = _update(s.get("platform", "both"), "", _speak, bool(s.get("shutdown_when_done")))
                log(_ui, f"SYS: scheduled game update — {msg}")
            except Exception as e:
                log(_ui, f"ERR: scheduled update failed — {e}")
        time.sleep(20)


def start_scheduler(ui=None, speak=None) -> None:
    global _sched_thread, _ui, _speak
    _ui, _speak = ui, speak
    if _sched_thread and _sched_thread.is_alive():
        return
    _sched_thread = threading.Thread(target=_sched_loop, daemon=True, name="hexed-game-sched")
    _sched_thread.start()


def game_updater(parameters=None, player=None, speak=None, **_) -> str:
    p = parameters or {}
    action = (p.get("action") or "update").lower()
    platform = (p.get("platform") or "both").lower()
    game = (p.get("game_name") or "").strip()
    log(player, f"SYS: games → {action}")
    try:
        if action == "list":
            parts = []
            if platform in ("steam", "both"):
                parts.append("Steam: " + (", ".join(g["name"] for g in _steam_games()) or "none found"))
            if platform in ("epic", "both"):
                parts.append("Epic: " + (", ".join(g["name"] for g in _epic_games()) or "none found"))
            return ". ".join(parts)
        if action == "update":
            return _update(platform, game, speak, bool(p.get("shutdown_when_done")))
        if action == "install":
            if p.get("app_id") or platform == "steam":
                appid = p.get("app_id")
                if not appid:
                    return "I need the Steam AppID to install a new game."
                open_uri(f"steam://install/{appid}")
                return f"Asked Steam to install app {appid}. Confirm the dialog in Steam."
            if game:
                open_uri(f"https://store.epicgames.com/en-US/browse?q={game.replace(' ', '%20')}")
                return f"Opened the Epic store search for {game}. Installing needs a click in the launcher."
            return "Which game?"
        if action == "download_status":
            return _status()
        if action == "schedule":
            s = {"hour": int(p.get("hour", 3)), "minute": int(p.get("minute", 0)), "platform": platform,
                 "shutdown_when_done": bool(p.get("shutdown_when_done"))}
            SCHEDULE.parent.mkdir(parents=True, exist_ok=True)
            SCHEDULE.write_text(json.dumps(s), encoding="utf-8")
            start_scheduler(player or _ui, speak or _speak)
            return f"Game updates scheduled daily at {s['hour']:02d}:{s['minute']:02d} while Hexed is running."
        if action == "cancel_schedule":
            SCHEDULE.unlink(missing_ok=True)
            return "Scheduled updates cancelled."
        if action == "schedule_status":
            s = _load_sched()
            return (f"Daily at {s['hour']:02d}:{s['minute']:02d} for {s['platform']}." if s else "Nothing is scheduled.")
        return f"Unknown game action: {action}"
    except Exception as e:
        return f"Game task failed: {e}"
