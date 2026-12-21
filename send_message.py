"""Send a message by driving the messaging app's desktop client (WhatsApp, Telegram, ...)."""
from __future__ import annotations

import re
import time
from urllib.parse import quote

from ._util import IS_MAC, log, open_uri

MOD = "command" if IS_MAC else "ctrl"
_SEARCH_KEYS = {"whatsapp": (MOD, "f"), "telegram": (MOD, "k"), "signal": (MOD, "f"), "discord": (MOD, "k"),
                "slack": (MOD, "k")}


def _paste(text: str) -> None:
    import pyautogui
    import pyperclip
    pyperclip.copy(text)
    pyautogui.hotkey(MOD, "v")


def send_message(parameters=None, response=None, player=None, session_memory=None, **_) -> str:
    p = parameters or {}
    receiver = (p.get("receiver") or "").strip()
    text = (p.get("message_text") or "").strip()
    platform_name = (p.get("platform") or "whatsapp").strip().lower()
    if not receiver or not text:
        return "I need both a recipient and a message."

    digits = re.sub(r"[^\d+]", "", receiver)
    is_number = len(re.sub(r"\D", "", digits)) >= 7 and not re.search(r"[A-Za-z]", receiver)

    try:
        import pyautogui

        if platform_name == "whatsapp" and is_number:  # deep link: no contact search needed
            open_uri(f"whatsapp://send?phone={digits.lstrip('+')}&text={quote(text)}")
            time.sleep(4)
            pyautogui.press("enter")
            log(player, f"SYS: WhatsApp message to {receiver}")
            return f"Sent the WhatsApp message to {receiver}. I can't verify delivery."

        from .open_app import open_app
        open_app({"app_name": platform_name}, player=player)
        time.sleep(5)  # let the app come to the front
        keys = _SEARCH_KEYS.get(platform_name, (MOD, "f"))
        pyautogui.hotkey(*keys)
        time.sleep(0.6)
        _paste(receiver)
        time.sleep(1.6)
        pyautogui.press("enter")
        time.sleep(1.0)
        _paste(text)
        time.sleep(0.4)
        pyautogui.press("enter")
        log(player, f"SYS: {platform_name} message to {receiver}")
        return (f"Typed and sent the message to {receiver} on {platform_name.title()}. "
                "I drove the app blind, so check the chat if it matters.")
    except ImportError as e:
        return f"Messaging needs a package that isn't installed: {e.name}."
    except Exception as e:
        return f"Couldn't send the message: {e}"
