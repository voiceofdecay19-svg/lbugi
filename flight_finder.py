"""Google Flights lookup via headless Playwright + LLM extraction."""
from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import quote

from ._util import hexed_home, llm, log, open_path


def flight_finder(parameters=None, player=None, **_) -> str:
    p = parameters or {}
    origin = (p.get("origin") or "").strip()
    dest = (p.get("destination") or "").strip()
    date = (p.get("date") or "").strip()
    if not (origin and dest and date):
        return "I need an origin, a destination and a date."
    ret, pax, cabin = (p.get("return_date") or "").strip(), int(p.get("passengers") or 1), (p.get("cabin") or "").strip()

    q = f"Flights from {origin} to {dest} on {date}"
    if ret:
        q += f" returning {ret}"
    if cabin and cabin.lower() != "economy":
        q += f" {cabin} class"
    if pax > 1:
        q += f" for {pax} passengers"
    url = f"https://www.google.com/travel/flights?q={quote(q)}&hl=en"
    log(player, f"SYS: searching flights {origin} → {dest}")

    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            ctx = browser.new_context(locale="en-US", viewport={"width": 1400, "height": 1000})
            page = ctx.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=40000)
            for label in ("Accept all", "Reject all"):  # EU consent wall
                try:
                    page.get_by_role("button", name=label).first.click(timeout=2500)
                    break
                except Exception:
                    pass
            page.wait_for_timeout(6000)
            text = " ".join(page.inner_text("body").split())[:9000]
            browser.close()
    except ImportError:
        return "Playwright isn't installed, so I can't check flights."
    except Exception as e:
        return f"Flight search failed: {str(e)[:160]}"

    try:
        answer = llm(
            f"This is the text of a Google Flights results page for: {q}.\nPick the best 3 options (cheapest, "
            "fastest, best overall). For each give airline, price, departure and arrival times, duration and stops, in "
            "short spoken sentences. If the page shows no flight results, say so plainly. No markdown.\n\n" + text,
            prefer="or")
    except Exception as e:
        return f"I loaded the page but couldn't read it: {e}"

    if p.get("save"):
        safe = re.sub(r"\W+", "_", f"{origin}_{dest}_{datetime.now():%Y%m%d_%H%M}")
        path = hexed_home("flights") / f"{safe}.txt"
        path.write_text(f"{q}\n{url}\n\n{answer}\n", encoding="utf-8")
        open_path(path)
        answer += " Saved to a text file."
    return answer
