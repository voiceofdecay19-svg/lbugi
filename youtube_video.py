"""YouTube: play, summarize (via transcript), info, trending."""
from __future__ import annotations

import re
import webbrowser
from urllib.parse import quote_plus

import requests

from ._util import hexed_home, llm, log, open_path

_HEAD = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
         "Accept-Language": "en-US,en;q=0.9"}
_COOKIES = {"CONSENT": "YES+1", "SOCS": "CAI"}


def _video_id(text: str) -> str | None:
    m = re.search(r"(?:v=|youtu\.be/|shorts/|embed/)([\w-]{11})", text or "")
    return m.group(1) if m else None


def _search_first(query: str) -> str | None:
    html = requests.get(f"https://www.youtube.com/results?search_query={quote_plus(query)}",
                        headers=_HEAD, cookies=_COOKIES, timeout=10).text
    m = re.search(r'"videoId":"([\w-]{11})"', html)
    return m.group(1) if m else None


def _oembed(vid: str) -> dict:
    try:
        return requests.get("https://www.youtube.com/oembed",
                            params={"url": f"https://www.youtube.com/watch?v={vid}", "format": "json"},
                            timeout=8).json()
    except Exception:
        return {}


def _transcript(vid: str) -> str:
    from youtube_transcript_api import YouTubeTranscriptApi
    try:  # v1.x API
        api = YouTubeTranscriptApi()
        try:
            fetched = api.fetch(vid, languages=["en"])
        except Exception:
            tl = api.list(vid)
            fetched = next(iter(tl)).fetch()
        return " ".join(s.text for s in fetched)
    except AttributeError:  # old API
        return " ".join(x["text"] for x in YouTubeTranscriptApi.get_transcript(vid))


def youtube_video(parameters=None, response=None, player=None, **_) -> str:
    p = parameters or {}
    action = (p.get("action") or "play").lower()
    query, url = (p.get("query") or "").strip(), (p.get("url") or "").strip()

    try:
        if action == "play":
            if not query and not url:
                webbrowser.open("https://www.youtube.com")
                return "Opened YouTube."
            vid = _video_id(url) or _search_first(query)
            if not vid:
                webbrowser.open(f"https://www.youtube.com/results?search_query={quote_plus(query)}")
                return "I couldn't pick a single video, so I opened the search results."
            webbrowser.open(f"https://www.youtube.com/watch?v={vid}")
            title = _oembed(vid).get("title", "the video")
            log(player, f"SYS: playing {title}")
            return f"Playing {title}."

        if action in ("summarize", "get_info"):
            vid = _video_id(url) or (_search_first(query) if query else None)
            if not vid:
                return "Give me a video URL or a search phrase."
            info = _oembed(vid)
            title, author = info.get("title", "Unknown title"), info.get("author_name", "unknown channel")
            if action == "get_info":
                return f"'{title}' by {author}. https://www.youtube.com/watch?v={vid}"
            try:
                text = _transcript(vid)
            except Exception as e:
                return f"No transcript available for '{title}' ({str(e)[:80]})."
            summary = llm(f"Summarize this YouTube video titled '{title}' in 4-6 plain spoken sentences. "
                          f"No markdown.\n\nTRANSCRIPT:\n{text[:28000]}", prefer="or")
            if p.get("save"):
                safe = re.sub(r"[^\w\- ]", "", title)[:60].strip() or vid
                path = hexed_home("summaries") / f"{safe}.txt"
                path.write_text(f"{title}\n{author}\nhttps://www.youtube.com/watch?v={vid}\n\n{summary}\n", encoding="utf-8")
                open_path(path)
                summary += " I saved it to a text file."
            return f"{title}: {summary}"

        if action == "trending":
            region = (p.get("region") or "US").upper()
            try:
                from ddgs import DDGS
            except ImportError:
                from duckduckgo_search import DDGS
            with DDGS() as d:
                vids = list(d.videos(f"trending videos today {region}", max_results=5))
            if not vids:
                webbrowser.open("https://www.youtube.com/results?search_query=trending")
                return "I opened a trending search on YouTube."
            return "Trending now: " + "; ".join(v.get("title", "") for v in vids)

        return f"Unknown YouTube action: {action}"
    except Exception as e:
        return f"YouTube request failed: {e}"
