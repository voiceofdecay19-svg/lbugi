"""Shared helpers for every Hexed action module.

Everything heavy (google-genai, pyautogui, playwright ...) is imported lazily by the
modules that need it, so a missing optional dependency only breaks that one tool.
"""
from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

SYSTEM = platform.system()  # "Windows" | "Darwin" | "Linux"
IS_WIN = SYSTEM == "Windows"
IS_MAC = SYSTEM == "Darwin"
IS_LINUX = SYSTEM == "Linux"


def _base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


BASE_DIR = _base_dir()
CONFIG_PATH = BASE_DIR / "config" / "api_keys.json"

# Tried in order; the first one that answers is remembered for the session.
# Google has been retiring/renaming Flash models, so config.json can override this
# with a "text_models" list.
DEFAULT_TEXT_MODELS = ["gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-2.5-flash"]


# ── config ───────────────────────────────────────────────────────────────────
def config() -> dict:
    try:
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def gemini_key() -> str:
    return (config().get("gemini_api_key") or "").strip()


def openrouter_key() -> str:
    return (config().get("openrouter_api_key") or "").strip()


# ── paths & OS helpers ───────────────────────────────────────────────────────
_WIN_SHELL = {
    "desktop": "Desktop",
    "documents": "Personal",
    "downloads": "{374DE290-123F-4565-9164-39C4925E467B}",
    "pictures": "My Pictures",
    "music": "My Music",
    "videos": "My Video",
}
_FOLDER_NAMES = {
    "desktop": "Desktop", "downloads": "Downloads", "documents": "Documents",
    "pictures": "Pictures", "music": "Music", "videos": "Videos",
}


def user_dir(name: str) -> Path:
    """desktop / downloads / documents / pictures / music / videos / home."""
    home = Path.home()
    key = (name or "home").strip().lower()
    if key not in _FOLDER_NAMES:
        return home
    if IS_WIN:
        try:
            import winreg
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
            ) as k:
                val, _ = winreg.QueryValueEx(k, _WIN_SHELL[key])
                p = Path(os.path.expandvars(val))
                if p.exists():
                    return p
        except Exception:
            pass
    if IS_LINUX:
        try:
            r = subprocess.run(["xdg-user-dir", _FOLDER_NAMES[key].upper()],
                               capture_output=True, text=True, timeout=3)
            p = Path(r.stdout.strip())
            if r.returncode == 0 and r.stdout.strip() and p.exists():
                return p
        except Exception:
            pass
    return home / _FOLDER_NAMES[key]


def hexed_home(*sub: str) -> Path:
    """~/Documents/Hexed[/sub...] — where Hexed saves anything it creates."""
    p = user_dir("documents").joinpath("Hexed", *sub)
    p.mkdir(parents=True, exist_ok=True)
    return p


def resolve_path(p: str | None, default: str = "desktop") -> Path:
    """Understands shortcuts like 'desktop', 'downloads/report.pdf', '~/x'."""
    raw = (p or "").strip().strip('"')
    if not raw:
        return user_dir(default)
    first, _, rest = raw.replace("\\", "/").partition("/")
    if first.lower() in _FOLDER_NAMES or first.lower() == "home":
        base = user_dir(first.lower())
        return base / rest if rest else base
    path = Path(os.path.expanduser(raw))
    return path if path.is_absolute() else Path.home() / path


def open_path(path: str | Path) -> None:
    path = str(path)
    try:
        if IS_WIN:
            os.startfile(path)  # type: ignore[attr-defined]
        elif IS_MAC:
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass


def open_uri(uri: str) -> bool:
    """Open a URL or custom-protocol URI (steam://, whatsapp://, https://...)."""
    try:
        if IS_WIN:
            os.startfile(uri)  # type: ignore[attr-defined]
        elif IS_MAC:
            subprocess.Popen(["open", uri])
        elif shutil.which("xdg-open"):
            subprocess.Popen(["xdg-open", uri], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            return webbrowser.open(uri)
        return True
    except Exception:
        try:
            return webbrowser.open(uri)
        except Exception:
            return False


def notify(title: str, message: str) -> None:
    """Best-effort desktop notification, no extra dependencies."""
    def _go():
        try:
            if IS_WIN:
                t = title.replace("'", "''")
                m = message.replace("'", "''")
                script = (
                    "Add-Type -AssemblyName System.Windows.Forms;"
                    "$n=New-Object System.Windows.Forms.NotifyIcon;"
                    "$n.Icon=[System.Drawing.SystemIcons]::Information;$n.Visible=$true;"
                    f"$n.ShowBalloonTip(8000,'{t}','{m}',[System.Windows.Forms.ToolTipIcon]::Info);"
                    "Start-Sleep -Seconds 9;$n.Dispose()"
                )
                subprocess.run(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", script],
                               timeout=20, capture_output=True)
            elif IS_MAC:
                t = title.replace('"', '\\"')
                m = message.replace('"', '\\"')
                subprocess.run(["osascript", "-e", f'display notification "{m}" with title "{t}"'], timeout=10)
            elif shutil.which("notify-send"):
                subprocess.run(["notify-send", title, message], timeout=10)
        except Exception:
            pass
    threading.Thread(target=_go, daemon=True).start()


def log(player, text: str) -> None:
    try:
        if player is not None:
            player.write_log(text)
    except Exception:
        pass


def fmt_size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def run_cmd(cmd, timeout: int = 30, shell: bool = False) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, shell=shell)
        return r.returncode, ((r.stdout or "") + (r.stderr or "")).strip()
    except subprocess.TimeoutExpired:
        return -1, f"timed out after {timeout}s"
    except FileNotFoundError:
        return -2, f"command not found: {cmd[0] if isinstance(cmd, list) else cmd}"
    except Exception as e:
        return -3, str(e)


# ── language models ──────────────────────────────────────────────────────────
_gclient = None
_good_model: str | None = None
_dead_models: set[str] = set()


def _genai_client():
    global _gclient
    if _gclient is None:
        from google import genai
        _gclient = genai.Client(api_key=gemini_key())
    return _gclient


def _text_models() -> list[str]:
    models = config().get("text_models") or DEFAULT_TEXT_MODELS
    if _good_model and _good_model in models:
        models = [_good_model] + [m for m in models if m != _good_model]
    return [m for m in models if m not in _dead_models]


def gemini(prompt: str, *, system: str | None = None, images: list[tuple[bytes, str]] | None = None,
           json_mode: bool = False, audio: tuple[bytes, str] | None = None) -> str:
    """One-shot Gemini call (text, optional images/audio). Falls through the model list."""
    global _good_model
    from google.genai import types

    parts = []
    for data, mime in images or []:
        parts.append(types.Part.from_bytes(data=data, mime_type=mime))
    if audio:
        parts.append(types.Part.from_bytes(data=audio[0], mime_type=audio[1]))
    parts.append(prompt)
    cfg = types.GenerateContentConfig(
        system_instruction=system,
        response_mime_type="application/json" if json_mode else None,
    )
    last = None
    for model in _text_models():
        try:
            r = _genai_client().models.generate_content(model=model, contents=parts, config=cfg)
            if r.text:
                _good_model = model
                return r.text.strip()
        except Exception as e:  # 404 = retired model, 429 = quota: try the next one either way
            last = e
            s = str(e)
            if "404" in s or "NOT_FOUND" in s:
                _dead_models.add(model)
    raise RuntimeError(f"Gemini failed: {str(last)[:200]}")


def _or_text(prompt: str, system: str | None, max_tokens: int, temperature: float) -> str:
    import or_client
    if not or_client.has_key():
        raise RuntimeError("no OpenRouter key")
    kwargs = {"max_tokens": max_tokens, "temperature": temperature}
    if system:
        kwargs["system"] = system
    return or_client.client.chat(prompt, **kwargs)


def llm(prompt: str, system: str | None = None, *, max_tokens: int = 2048,
        temperature: float = 0.5, prefer: str = "gemini") -> str:
    """Text completion. prefer='gemini' for quality/latency, 'or' for bulk/background work."""
    order = ["gemini", "or"] if prefer == "gemini" else ["or", "gemini"]
    errors = []
    for src in order:
        try:
            if src == "gemini":
                if not gemini_key():
                    continue
                return gemini(prompt, system=system)
            if not openrouter_key():
                continue
            return _or_text(prompt, system, max_tokens, temperature)
        except Exception as e:
            errors.append(f"{src}: {str(e)[:120]}")
    raise RuntimeError("No language model answered. " + " | ".join(errors) if errors
                       else "No API keys configured.")


def parse_json(raw: str):
    s = (raw or "").strip()
    if s.startswith("```"):
        s = re.sub(r"^```[a-zA-Z]*\s*", "", s)
        s = re.sub(r"\s*```$", "", s)
    try:
        return json.loads(s)
    except Exception:
        pass
    for open_c, close_c in (("{", "}"), ("[", "]")):
        a, b = s.find(open_c), s.rfind(close_c)
        if a != -1 and b > a:
            try:
                return json.loads(s[a:b + 1])
            except Exception:
                continue
    raise ValueError(f"model did not return JSON: {s[:160]}")


def llm_json(prompt: str, system: str = "Return ONLY valid JSON. No markdown fences, no commentary.",
             prefer: str = "gemini"):
    return parse_json(llm(prompt, system=system, prefer=prefer, temperature=0.2))


def vision(prompt: str, image: bytes, mime: str = "image/png") -> str:
    errors = []
    if gemini_key():
        try:
            return gemini(prompt, images=[(image, mime)])
        except Exception as e:
            errors.append(str(e)[:120])
    if openrouter_key():
        try:
            import base64
            import or_client
            return or_client.client.vision(prompt, base64.b64encode(image).decode(), mime)
        except Exception as e:
            errors.append(str(e)[:120])
    raise RuntimeError("Vision failed. " + " | ".join(errors))


def clean_code(text: str) -> str:
    """Strip markdown fences from a model's code answer."""
    m = re.search(r"```[a-zA-Z0-9_+#-]*\n(.*?)```", text, re.S)
    if m:
        return m.group(1).rstrip() + "\n"
    return text.strip() + "\n"
