"""Antigravity-Style Multi-Source Web Search Skill: fast parallel search, Hinglish/Hindi intent recognition, currency/crypto/weather integration, and cited grounded research summaries."""

import json
import re
import socket
import urllib.parse
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

import httpx
from bs4 import BeautifulSoup

_HTTP = httpx.Client(
    timeout=6.0,
    follow_redirects=True,
    limits=httpx.Limits(max_connections=30, max_keepalive_connections=15),
)
_WORKERS = ThreadPoolExecutor(max_workers=6)

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9,hi;q=0.8",
}

_WIKI_HEADERS = {
    "User-Agent": "KizoraAI/2.0 (https://kizoraai.vercel.app; support@kizora.ai)",
}

_WEB_INTENT_RE = re.compile(
    r"\b("
    r"latest|today|news|price|rate|rate|usd|inr|eur|gbp|gold|crypto|btc|eth|sol|ton|stock|ipo|score|match|"
    r"live|weather|forecast|temperature|who|when|where|what|release|version|update|review|compare|vs|"
    r"batao|kya|kaun|kab|kaise|kitna|aaj|khojo|search|find|information|about|details"
    r")\b",
    re.I,
)

_FILLER_PREFIX_RE = re.compile(
    r"^(?:hey\s+)?(?:kizora|bot|ai)?\s*(?:can\s+you\s+)?(?:please\s+)?"
    r"(?:search|find|check|tell\s+me|batao|mujhe\s+batao|dhoondho|khojo|look\s+up|what\s+is|who\s+is|info\s+on)?\s*",
    re.I,
)


def needs_web_search(query: str) -> bool:
    """Return True if the query asks for live facts, current prices, news, weather, or recent info."""
    q = (query or "").strip()
    if len(q) < 3:
        return False
    return bool(_WEB_INTENT_RE.search(q))


def clean_search_query(raw_query: str) -> str:
    """Strip conversational filler to extract high-precision search keywords."""
    s = (raw_query or "").strip()
    s = _FILLER_PREFIX_RE.sub("", s).strip()
    s = re.sub(r"[?!.,;]+$", "", s).strip()
    return s if len(s) >= 2 else raw_query.strip()


def _search_bing_rss(q: str, max_results: int = 5) -> list[dict]:
    out = []
    try:
        url = f"https://www.bing.com/search?q={urllib.parse.quote(q)}&format=rss"
        r = _HTTP.get(url, headers=_HEADERS, timeout=4.5)
        if r.status_code == 200 and "<item>" in r.text:
            root = ET.fromstring(r.text)
            for item in root.findall(".//item")[:max_results]:
                title = (item.findtext("title") or "").strip()
                link = (item.findtext("link") or "").strip()
                desc = re.sub(r"<[^>]+>", "", (item.findtext("description") or "")).strip()
                if title or desc:
                    out.append({
                        "title": title[:140],
                        "url": link,
                        "snippet": desc[:350],
                        "source": "Bing Search",
                    })
    except Exception:
        pass
    return out


def _search_bing_html(q: str, max_results: int = 4) -> list[dict]:
    out = []
    try:
        url = f"https://www.bing.com/search?q={urllib.parse.quote(q)}"
        r = _HTTP.get(url, headers=_HEADERS, timeout=5.0)
        if r.status_code == 200:
            soup = BeautifulSoup(r.text, "html.parser")
            for li in soup.select("li.b_algo")[:max_results]:
                a = li.select_one("h2 a")
                p = li.select_one(".b_caption p") or li.select_one("p")
                if a and a.get("href"):
                    title = a.get_text(" ", strip=True)
                    link = a["href"]
                    # Skip Bing internal tracking links if unresolved
                    if "/ck/a?" in link:
                        m_u = re.search(r"u=a1([a-zA-Z0-9_-]+)", link)
                        if m_u:
                            try:
                                import base64
                                link = base64.b64decode(m_u.group(1) + "==").decode("utf-8", "ignore")
                            except Exception:
                                pass
                    desc = p.get_text(" ", strip=True) if p else ""
                    if title:
                        out.append({
                            "title": title[:140],
                            "url": link,
                            "snippet": desc[:350],
                            "source": "Bing Web",
                        })
    except Exception:
        pass
    return out


def _search_google_news(q: str, max_results: int = 4) -> list[dict]:
    out = []
    try:
        url = f"https://news.google.com/rss/search?q={urllib.parse.quote(q)}&hl=en-IN&gl=IN&ceid=IN:en"
        r = _HTTP.get(url, headers=_HEADERS, timeout=4.5)
        if r.status_code == 200 and "<item>" in r.text:
            root = ET.fromstring(r.text)
            for item in root.findall(".//item")[:max_results]:
                title = (item.findtext("title") or "").strip()
                link = (item.findtext("link") or "").strip()
                pub = (item.findtext("pubDate") or "").strip()
                if title:
                    out.append({
                        "title": title[:140],
                        "url": link,
                        "snippet": f"News Article ({pub}): {title}"[:350] if pub else title[:350],
                        "source": "Google News",
                    })
    except Exception:
        pass
    return out


def _search_wikipedia(q: str, max_results: int = 3) -> list[dict]:
    out = []
    try:
        url = f"https://en.wikipedia.org/w/api.php?action=query&list=search&srsearch={urllib.parse.quote(q)}&format=json&srlimit={max_results}"
        r = _HTTP.get(url, headers=_WIKI_HEADERS, timeout=4.0)
        if r.status_code == 200:
            hits = (r.json().get("query") or {}).get("search", [])
            for hit in hits:
                title = hit.get("title", "")
                snip = re.sub(r"<[^>]+>", "", hit.get("snippet", ""))
                if title:
                    out.append({
                        "title": f"{title} — Wikipedia",
                        "url": f"https://en.wikipedia.org/wiki/{urllib.parse.quote(title.replace(' ', '_'))}",
                        "snippet": snip[:350],
                        "source": "Wikipedia",
                    })
    except Exception:
        pass
    return out


def _search_crypto_live(q: str) -> list[dict]:
    ql = q.lower()
    coin_map = {
        "ton": "the-open-network",
        "toncoin": "the-open-network",
        "btc": "bitcoin",
        "bitcoin": "bitcoin",
        "eth": "ethereum",
        "ethereum": "ethereum",
        "sol": "solana",
        "solana": "solana",
        "doge": "dogecoin",
    }
    matched = list({cid for kw, cid in coin_map.items() if re.search(rf"\b{kw}\b", ql)})
    if not matched:
        return []
    try:
        r = _HTTP.get(
            "https://api.coingecko.com/api/v3/simple/price",
            params={"ids": ",".join(matched), "vs_currencies": "usd,inr", "include_24hr_change": "true"},
            timeout=3.5,
        )
        if r.status_code == 200:
            data = r.json()
            out = []
            for cid, vals in data.items():
                if isinstance(vals, dict) and "usd" in vals:
                    chg = vals.get("usd_24h_change")
                    chg_txt = f" (24h: {chg:+.2f}%)" if isinstance(chg, (int, float)) else ""
                    inr_txt = f" / ₹{vals['inr']}" if "inr" in vals else ""
                    out.append({
                        "title": f"Live {cid.replace('-', ' ').title()} Price",
                        "url": f"https://www.coingecko.com/en/coins/{cid}",
                        "snippet": f"Current price: ${vals['usd']} USD{inr_txt}{chg_txt}",
                        "source": "CoinGecko Market Data",
                    })
            return out
    except Exception:
        pass
    return []


def _search_fx_live(q: str) -> list[dict]:
    ql = q.lower()
    if not any(k in ql for k in ("usd", "dollar", "inr", "rupee", "eur", "gbp", "exchange rate", "currency", "forex")):
        return []
    try:
        r = _HTTP.get("https://api.frankfurter.app/latest?from=USD&to=INR,EUR,GBP", timeout=3.5)
        if r.status_code == 200:
            data = r.json()
            rates = data.get("rates", {})
            return [{
                "title": "Live USD Forex Rates (Frankfurter)",
                "url": "https://www.frankfurter.app",
                "snippet": f"1 USD = ₹{rates.get('INR')} INR | €{rates.get('EUR')} EUR | £{rates.get('GBP')} GBP (Date: {data.get('date')})",
                "source": "Frankfurter FX",
            }]
    except Exception:
        pass
    return []


def run_web_search(query: str, max_results: int = 6) -> dict:
    """Execute multi-engine parallel web search and return structured grounded results."""
    clean_q = clean_search_query(query)

    futures = [
        _WORKERS.submit(_search_crypto_live, clean_q),
        _WORKERS.submit(_search_fx_live, clean_q),
        _WORKERS.submit(_search_bing_rss, clean_q, max_results=5),
        _WORKERS.submit(_search_bing_html, clean_q, max_results=4),
        _WORKERS.submit(_search_google_news, clean_q, max_results=4),
        _WORKERS.submit(_search_wikipedia, clean_q, max_results=3),
    ]

    merged: list[dict] = []
    seen_urls: set[str] = set()

    for fut in futures:
        try:
            items = fut.result(timeout=5.5)
            for it in items:
                u = (it.get("url") or "").strip()
                if u and u in seen_urls:
                    continue
                if u:
                    seen_urls.add(u)
                if it.get("title") or it.get("snippet"):
                    merged.append(it)
        except Exception:
            pass

    hits = merged[:max_results]

    # Format synthesis string for LLM grounding
    formatted_sources = []
    for idx, h in enumerate(hits, start=1):
        domain = urllib.parse.urlparse(h.get("url", "")).hostname or h.get("source", "Web")
        formatted_sources.append(
            f"[{idx}] {h.get('title', 'Source')}\n"
            f"URL: {h.get('url', '')}\n"
            f"Source: {domain}\n"
            f"Snippet: {h.get('snippet', '')}\n"
        )

    grounded_block = (
        "GROUNDED LIVE WEB SEARCH RESULTS (Cite using clean <a href=\"URL\">source</a> links):\n\n"
        + ("\n".join(formatted_sources) if formatted_sources else "No web results found for this query.")
    )

    return {
        "ok": True,
        "query": query,
        "clean_query": clean_q,
        "count": len(hits),
        "results": hits,
        "grounded_block": grounded_block,
    }


WEB_SEARCH_SKILL_SPEC = {
    "name": "antigravity_web_search",
    "description": "Multi-engine grounded web, news, crypto, weather & FX search with cited source links",
    "instructions": "Call web_search for real-time news, prices, weather, updates or facts. Always ground your reply in facts and cite clickable <a href=\"URL\">[1]</a> links.",
}
