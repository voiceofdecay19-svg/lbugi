"""Long-term memory for Hexed.

Shape on disk (memory/long_term.json):
    {"identity": {"name": {"value": "Sam", "updated": "2026-12-20"}}, "preferences": {...}, ...}

The Live model writes facts directly through the save_memory tool; this module also runs
a background extraction pass after each exchange (via OpenRouter free models first, to
spare Gemini quota).
"""
from __future__ import annotations

import json
import os
import re
import threading
from datetime import date
from pathlib import Path

from actions._util import BASE_DIR, llm_json

MEMORY_PATH = BASE_DIR / "memory" / "long_term.json"
CATEGORIES = ("identity", "preferences", "projects", "relationships", "wishes", "notes")
MAX_PER_CATEGORY = 60
MAX_PROMPT_CHARS = 3000

_lock = threading.Lock()


def _empty() -> dict:
    return {c: {} for c in CATEGORIES}


def _read() -> dict:
    try:
        data = json.loads(MEMORY_PATH.read_text(encoding="utf-8"))
    except Exception:
        return _empty()
    if not isinstance(data, dict):
        return _empty()
    for c in CATEGORIES:
        if not isinstance(data.get(c), dict):
            data[c] = {}
    return data


def load_memory() -> dict:
    with _lock:
        return _read()


def _norm_key(k: str) -> str:
    k = re.sub(r"[^a-z0-9]+", "_", str(k).strip().lower()).strip("_")
    return k[:48]


def update_memory(data: dict) -> None:
    """Merge {category: {key: {"value": v}} | {key: v}} into long-term memory."""
    if not isinstance(data, dict) or not data:
        return
    today = date.today().isoformat()
    with _lock:
        mem = _read()
        for cat, items in data.items():
            if not isinstance(items, dict):
                continue
            cat = cat if cat in CATEGORIES else "notes"
            for key, val in items.items():
                if isinstance(val, dict):
                    val = val.get("value")
                key = _norm_key(key)
                val = str(val).strip() if val is not None else ""
                if not key or not val:
                    continue
                mem[cat][key] = {"value": val[:200], "updated": today}
            if len(mem[cat]) > MAX_PER_CATEGORY:  # drop the stalest
                keep = sorted(mem[cat].items(), key=lambda kv: kv[1].get("updated", ""), reverse=True)
                mem[cat] = dict(keep[:MAX_PER_CATEGORY])
        MEMORY_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = MEMORY_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(mem, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, MEMORY_PATH)


def format_memory_for_prompt(memory: dict) -> str:
    lines = []
    for cat in CATEGORIES:
        items = (memory or {}).get(cat) or {}
        for key, entry in items.items():
            val = entry.get("value") if isinstance(entry, dict) else entry
            if val:
                lines.append(f"- {cat}/{key}: {val}")
    if not lines:
        return ""
    text = "[LONG-TERM MEMORY — facts the user has told you; use naturally, never recite them]\n"
    text += "\n".join(lines)
    return text[:MAX_PROMPT_CHARS] + "\n\n"


# ── background extraction ────────────────────────────────────────────────────
_PERSONAL = re.compile(
    r"\b(my|i am|i'm|i’m|i like|i love|i hate|i prefer|i work|i live|i study|i have|i want|"
    r"i need to|i plan|i'm going|i’m going|remember|call me|we are|our)\b", re.I)


def should_extract_memory(user_text: str, jarvis_text: str = "", api_key: str | None = None) -> bool:
    """Cheap local gate so we don't spend an LLM call on every command."""
    t = (user_text or "").strip()
    if len(t) < 8:
        return False
    if _PERSONAL.search(t):
        return True
    # Non-ASCII text is probably another language our English regex can't judge.
    return (not t.isascii()) and len(t.split()) >= 4


_EXTRACT_SYSTEM = (
    "You extract DURABLE personal facts about the user from one exchange with their assistant. "
    "Return ONLY a JSON object keyed by category: identity (name, age, city, job, language), "
    "preferences (likes, dislikes, favourites, hobbies), projects (things they are building), "
    "relationships (family, friends, colleagues), wishes (plans, goals, things to buy), "
    "notes (habits, schedule, other). Each category maps snake_case keys to short English values. "
    "Return {} when the user stated nothing durable about themselves. "
    "NEVER store passwords, API keys, card or ID numbers, or health details. "
    "Do not store one-off commands, questions, or facts about the assistant."
)


def extract_memory(user_text: str, jarvis_text: str = "", api_key: str | None = None) -> dict:
    prompt = f"USER SAID: {user_text}\nASSISTANT REPLIED: {jarvis_text}\n\nJSON:"
    data = llm_json(prompt, system=_EXTRACT_SYSTEM, prefer="or")
    if not isinstance(data, dict):
        return {}
    clean: dict = {}
    for cat, items in data.items():
        if not isinstance(items, dict):
            continue
        for key, val in items.items():
            if isinstance(val, dict):
                val = val.get("value")
            if isinstance(val, (str, int, float)) and str(val).strip():
                clean.setdefault(cat if cat in CATEGORIES else "notes", {})[key] = {"value": str(val).strip()}
    return clean
