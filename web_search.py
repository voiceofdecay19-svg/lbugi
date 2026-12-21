"""Web search (DuckDuckGo) with LLM summarisation and compare mode."""
from __future__ import annotations

import requests

from ._util import llm, log

_UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36"}


def _search(query: str, n: int = 6) -> list[dict]:
    try:
        try:
            from ddgs import DDGS
        except ImportError:
            from duckduckgo_search import DDGS
        with DDGS() as d:
            return [{"title": r.get("title", ""), "url": r.get("href", ""), "snippet": r.get("body", "")}
                    for r in d.text(query, max_results=n)]
    except ImportError:
        pass
    except Exception:
        pass
    # Fallback: DuckDuckGo's HTML endpoint
    from bs4 import BeautifulSoup
    html = requests.post("https://html.duckduckgo.com/html/", data={"q": query}, headers=_UA, timeout=10).text
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for res in soup.select(".result")[:n]:
        a, sn = res.select_one(".result__a"), res.select_one(".result__snippet")
        if a:
            out.append({"title": a.get_text(strip=True), "url": a.get("href", ""),
                        "snippet": sn.get_text(strip=True) if sn else ""})
    return out


def _page_text(url: str, limit: int = 2500) -> str:
    try:
        from bs4 import BeautifulSoup
        html = requests.get(url, headers=_UA, timeout=6).text
        soup = BeautifulSoup(html, "html.parser")
        for tag in soup(["script", "style", "nav", "footer", "header", "aside"]):
            tag.decompose()
        return " ".join(soup.get_text(" ", strip=True).split())[:limit]
    except Exception:
        return ""


def _gather(query: str, deep: int = 2) -> str:
    results = _search(query)
    if not results:
        return ""
    chunks = []
    for i, r in enumerate(results):
        body = _page_text(r["url"]) if i < deep else ""
        chunks.append(f"[{i + 1}] {r['title']}\n{r['snippet']}\n{body}")
    return "\n\n".join(chunks)


def web_search(parameters=None, player=None, **_) -> str:
    p = parameters or {}
    query = (p.get("query") or "").strip()
    if not query:
        return "What should I search for?"
    mode = (p.get("mode") or "search").lower()
    log(player, f"SYS: searching — {query}")
    try:
        if mode == "compare" and p.get("items"):
            aspect = p.get("aspect") or "specs"
            blocks = [f"### {item}\n{_gather(f'{item} {aspect}', deep=1)}" for item in p["items"]]
            return llm(f"Compare these items on {aspect} for the question '{query}'. Give a short spoken comparison "
                       f"and a one-sentence recommendation. No markdown.\n\n" + "\n\n".join(blocks)[:14000], prefer="or")
        material = _gather(query)
        if not material:
            return "The search returned nothing."
        return llm(
            f"Question: {query}\n\nSearch material:\n{material[:12000]}\n\nAnswer the question in 2-5 plain spoken "
            "sentences using only the material. If the sources disagree or lack the answer, say so. No URLs, no markdown.",
            prefer="or")
    except Exception as e:
        return f"Search failed: {e}"
