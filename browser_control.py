"""Browser automation with Playwright.

Playwright's sync API is thread-bound, but tools are called from a thread pool, so one
dedicated worker thread owns the browser and every call is queued to it.
"""
from __future__ import annotations

import json
import queue
import re
import threading
from concurrent.futures import Future
from urllib.parse import quote_plus

from ._util import BASE_DIR, log

PROFILE_DIR = BASE_DIR / "config" / "browser_profile"


class _Worker:
    def __init__(self) -> None:
        self.q: queue.Queue = queue.Queue()
        self.state: dict = {}
        self.thread = threading.Thread(target=self._run, daemon=True, name="hexed-browser")
        self.thread.start()

    def _run(self) -> None:
        while True:
            fn, fut = self.q.get()
            try:
                fut.set_result(fn(self.state))
            except BaseException as e:  # noqa: BLE001
                fut.set_exception(e)

    def call(self, fn, timeout: float = 90):
        fut: Future = Future()
        self.q.put((fn, fut))
        return fut.result(timeout=timeout)


_worker: _Worker | None = None


def _w() -> _Worker:
    global _worker
    if _worker is None:
        _worker = _Worker()
    return _worker


def _alive(ctx) -> bool:
    try:
        ctx.pages  # noqa: B018
        return True
    except Exception:
        return False


def _page(st: dict, incognito: bool):
    from playwright.sync_api import sync_playwright
    if st.get("ctx") and (st.get("incognito") != incognito or not _alive(st["ctx"])):
        _close(st, keep_pw=True)
    if not st.get("ctx"):
        if "pw" not in st:
            st["pw"] = sync_playwright().start()
        pw = st["pw"]
        if incognito:
            st["browser"] = pw.chromium.launch(headless=False)
            st["ctx"] = st["browser"].new_context()
        else:
            PROFILE_DIR.mkdir(parents=True, exist_ok=True)
            st["ctx"] = pw.chromium.launch_persistent_context(str(PROFILE_DIR), headless=False, viewport=None,
                                                              args=["--start-maximized"])
        st["incognito"] = incognito
    ctx = st["ctx"]
    pages = ctx.pages
    return pages[-1] if pages else ctx.new_page()


def _close(st: dict, keep_pw: bool = False) -> None:
    for k in ("ctx", "browser"):
        try:
            if st.get(k):
                st[k].close()
        except Exception:
            pass
        st.pop(k, None)
    if not keep_pw and st.get("pw"):
        try:
            st["pw"].stop()
        except Exception:
            pass
        st.pop("pw", None)


def _find(page, description: str, kinds: tuple[str, ...]):
    rx = re.compile(re.escape(description), re.I)
    candidates = []
    for k in kinds:
        if k == "label":
            candidates.append(page.get_by_label(rx))
        elif k == "placeholder":
            candidates.append(page.get_by_placeholder(rx))
        elif k == "text":
            candidates.append(page.get_by_text(rx))
        elif k == "title":
            candidates.append(page.get_by_title(rx))
        elif k == "alt":
            candidates.append(page.get_by_alt_text(rx))
        else:
            candidates.append(page.get_by_role(k, name=rx))
    for loc in candidates:
        try:
            if loc.count() > 0 and loc.first.is_visible():
                return loc.first
        except Exception:
            continue
    return None


_CLICKABLE = ("button", "link", "menuitem", "tab", "checkbox", "radio", "text", "title", "alt")
_TYPABLE = ("label", "placeholder", "textbox", "searchbox", "combobox")


def _do(st: dict, p: dict) -> str:
    action = (p.get("action") or "").lower()
    if action == "close":
        _close(st)
        return "Browser closed."
    page = _page(st, bool(p.get("incognito")))

    if action == "go_to":
        url = (p.get("url") or "").strip()
        if not url:
            return "Which URL?"
        if not re.match(r"^\w+://", url):
            url = "https://" + url
        page.goto(url, wait_until="domcontentloaded", timeout=30000)
        return f"Opened {page.title() or url}."
    if action == "search":
        q = p.get("query") or p.get("text") or ""
        page.goto(f"https://duckduckgo.com/?q={quote_plus(q)}", wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(1500)
        return f"Searched for {q}. " + " ".join(page.inner_text("body").split())[:600]
    if action == "click":
        if p.get("selector"):
            page.click(p["selector"], timeout=8000)
        elif p.get("text"):
            page.get_by_text(p["text"], exact=False).first.click(timeout=8000)
        else:
            return "What should I click?"
        return "Clicked."
    if action == "type":
        if p.get("selector"):
            page.fill(p["selector"], p.get("text") or "", timeout=8000)
        else:
            page.keyboard.type(p.get("text") or "", delay=15)
        return "Typed."
    if action == "scroll":
        page.mouse.wheel(0, -700 if (p.get("direction") or "down").lower() == "up" else 700)
        return "Scrolled."
    if action == "press":
        page.keyboard.press(p.get("key") or "Enter")
        return f"Pressed {p.get('key') or 'Enter'}."
    if action == "get_text":
        sel = p.get("selector") or "body"
        return " ".join(page.inner_text(sel).split())[:3000]
    if action == "smart_click":
        el = _find(page, p.get("description") or p.get("text") or "", _CLICKABLE)
        if not el:
            return "I couldn't find that element."
        el.click(timeout=8000)
        return "Clicked."
    if action == "smart_type":
        el = _find(page, p.get("description") or "", _TYPABLE)
        if not el:
            return "I couldn't find that field."
        el.fill(p.get("text") or "", timeout=8000)
        return "Typed."
    if action == "fill_form":
        try:
            fields = json.loads(p.get("text") or "{}")
        except Exception:
            return "For fill_form, give the fields as a JSON object of label to value."
        done, missed = [], []
        for label, value in fields.items():
            el = _find(page, str(label), _TYPABLE)
            if el:
                el.fill(str(value), timeout=8000)
                done.append(label)
            else:
                missed.append(label)
        return f"Filled {', '.join(done) or 'nothing'}." + (f" Couldn't find: {', '.join(missed)}." if missed else "")
    return f"Unknown browser action: {action}"


def browser_control(parameters=None, player=None, **_) -> str:
    p = dict(parameters or {})
    log(player, f"SYS: browser → {p.get('action')}")
    try:
        return _w().call(lambda st: _do(st, p))
    except ImportError:
        return "Playwright isn't installed. Run: pip install playwright, then: playwright install."
    except Exception as e:
        msg = str(e)
        if "Executable doesn't exist" in msg:
            return "The browser engine isn't installed. Run 'playwright install' once, then try again."
        return f"Browser action failed: {msg[:200]}"
