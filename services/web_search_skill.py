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
    r"latest|today|tonight|tomorrow|news|price|rate|rates|usd|inr|eur|gbp|gold|silver|petrol|diesel|"
    r"crypto|btc|eth|sol|ton|toncoin|gram|stock|nifty|sensex|ipo|score|match|cricket|ipl|"
    r"technical|analytic|chart|analysis|support|resistance|pivot|rsi|macd|adx|market|"
    r"live|weather|forecast|temperature|mausam|khabar|taza|bhav|who|when|where|what|release|version|update|review|compare|vs|"
    r"batao|kya|kaun|kab|kaise|kitna|aaj|kal|khojo|sea+rch|serch|seach|find|information|about|details"
    r")\b",
    re.I,
)

_DEEP_FETCH_HINT_RE = re.compile(
    r"\b(gold|silver|rate|price|score|match|ipl|result|latest|today|aaj|release|version|ceo|winner|nifty|sensex)\b",
    re.I,
)

_FILLER_PREFIX_RE = re.compile(
    r"^(?:hey\s+)?(?:kizora|bot|ai)?\s*(?:can\s+you\s+)?(?:please\s+)?"
    r"(?:sea+rch|serch|seach|find|check|tell\s+me|batao|mujhe\s+batao|dhoondho|khojo|look\s+up|what\s+is|who\s+is|info\s+on)?\s*",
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
        r = _HTTP.get("https://api.frankfurter.dev/v1/latest?from=USD&to=INR,EUR,GBP", timeout=3.5)
        if r.status_code != 200:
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


def _search_weather_live(q: str) -> list[dict]:
    ql = q.lower()
    if not re.search(r"\b(weather|forecast|temperature|mausam|temp|rain|barish)\b", ql):
        return []
    city_m = re.search(
        r"(?:in|of|at|for|me|ka)\s+([a-zA-Z][a-zA-Z\s]{1,28}?)(?:\s+(?:today|tomorrow|weather|forecast|mausam|temperature|ka|ki|kya|hai)\b|$)",
        q,
        re.I,
    )
    city = (city_m.group(1).strip() if city_m else "").strip()
    if not city:
        for tok in q.split():
            tl = tok.strip("?,.").lower()
            if tl not in {"weather", "forecast", "temperature", "mausam", "today", "aaj", "ka", "in", "of", "kya", "hai", "batao", "kizora", "the", "is"} and len(tl) >= 3:
                city = tok.strip("?,.")
                break
    if not city:
        return []
    try:
        geo = _HTTP.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": city, "count": 1, "format": "json"},
            timeout=3.0,
        )
        if geo.status_code != 200:
            return []
        locs = (geo.json() or {}).get("results") or []
        if not locs:
            return []
        loc = locs[0]
        w = _HTTP.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": loc["latitude"],
                "longitude": loc["longitude"],
                "current": "temperature_2m,relative_humidity_2m,apparent_temperature,wind_speed_10m",
                "daily": "temperature_2m_max,temperature_2m_min",
                "timezone": "auto",
                "forecast_days": 1,
            },
            timeout=3.0,
        )
        if w.status_code != 200:
            return []
        cur = (w.json() or {}).get("current") or {}
        daily = (w.json() or {}).get("daily") or {}
        hi = (daily.get("temperature_2m_max") or ["?"])[0]
        lo = (daily.get("temperature_2m_min") or ["?"])[0]
        return [{
            "title": f"Live Weather: {loc.get('name')}, {loc.get('country', '')}",
            "url": "https://open-meteo.com/",
            "snippet": (
                f"Current: {cur.get('temperature_2m')}°C (Feels like {cur.get('apparent_temperature')}°C), "
                f"Humidity: {cur.get('relative_humidity_2m')}%, Wind: {cur.get('wind_speed_10m')} km/h, "
                f"Today High/Low: {hi}°C / {lo}°C"
            ),
            "source": "Open-Meteo Live",
        }]
    except Exception:
        return []


def _fetch_page_excerpt(url: str) -> str:
    if not url or "news.google.com/rss/articles" in url or "coingecko.com" in url or "frankfurter.app" in url or "open-meteo.com" in url:
        return ""
    try:
        r = _HTTP.get(url, headers=_HEADERS, timeout=2.8)
        if r.status_code == 200 and "html" in (r.headers.get("content-type", "").lower()):
            soup = BeautifulSoup(r.text[:80000], "html.parser")
            for tag in soup(["script", "style", "nav", "footer", "header", "aside"]):
                tag.decompose()
            txt = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))
            return txt[:650]
    except Exception:
        pass
    return ""


def run_web_search(query: str, max_results: int = 6) -> dict:
    """Execute multi-engine parallel web search and return structured grounded results."""
    clean_q = clean_search_query(query)

    futures = [
        _WORKERS.submit(_search_crypto_live, clean_q),
        _WORKERS.submit(_search_fx_live, clean_q),
        _WORKERS.submit(_search_weather_live, clean_q),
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

    # Ground top 2 web URLs automatically when live figures/rates/news are requested
    if hits and _DEEP_FETCH_HINT_RE.search(clean_q):
        candidates = [h for h in hits if h.get("source") in ("Bing Search", "Bing Web") and h.get("url")][:2]
        if candidates:
            page_futs = [(h, _WORKERS.submit(_fetch_page_excerpt, h["url"])) for h in candidates]
            for h, pf in page_futs:
                try:
                    ex = pf.result(timeout=3.2)
                    if ex and len(ex) > len(h.get("snippet", "")):
                        h["snippet"] = ex
                except Exception:
                    pass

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


_TG_MENTION_RE = re.compile(r"(?:https?://(?:t\.me|telegram\.me)/|@)([a-zA-Z][a-zA-Z0-9_]{3,31})\b", re.I)
_BOT_SELF_HANDLES = {"kizoraai", "kizorabot", "mira", "botfather"}


def extract_telegram_handles(query: str) -> list[str]:
    """Return non-bot Telegram @usernames or t.me/handles mentioned in a query."""
    found: list[str] = []
    for m in _TG_MENTION_RE.finditer(query or ""):
        uname = m.group(1).strip()
        if uname.lower() in _BOT_SELF_HANDLES:
            continue
        if uname not in found:
            found.append(uname)
    return found[:3]


def inspect_telegram_profile(username: str, bot_token: str = "") -> dict:
    """Inspect a public Telegram @username / channel / bot via t.me preview + Bot API getChat."""
    uname = (username or "").strip().lstrip("@")
    if "t.me/" in uname:
        uname = uname.split("t.me/", 1)[1].split("/", 1)[0].split("?", 1)[0]
    if not re.fullmatch(r"[a-zA-Z0-9_]{4,32}", uname):
        return {"error": f"Invalid Telegram username: {username}"}

    out: dict = {
        "username": f"@{uname}",
        "url": f"https://t.me/{uname}",
        "display_name": "",
        "bio": "",
        "extra": "",
        "has_photo": False,
        "bio_links": [],
        "bio_handles": [],
        "telegram_api": {},
    }

    try:
        r = _HTTP.get(f"https://t.me/{uname}", headers=_HEADERS, timeout=6.0)
        if r.status_code == 200:
            soup = BeautifulSoup(r.text, "html.parser")
            t_el = soup.select_one(".tgme_page_title")
            e_el = soup.select_one(".tgme_page_extra")
            d_el = soup.select_one(".tgme_page_description")
            p_el = soup.select_one(".tgme_page_photo_image")

            display_name = t_el.get_text(" ", strip=True) if t_el else ""
            extra = e_el.get_text(" ", strip=True) if e_el else ""
            bio = d_el.get_text(" ", strip=True) if d_el else ""

            generic_placeholder = f"if you have telegram, you can contact @{uname}".lower()
            if bio.lower().startswith(generic_placeholder) or "you can contact @" in bio.lower() and "right away" in bio.lower():
                out["public_preview_available"] = False
                bio = ""
            else:
                out["public_preview_available"] = bool(display_name or bio or extra)

            out["display_name"] = display_name
            out["extra"] = extra
            out["bio"] = bio
            out["has_photo"] = bool(p_el and p_el.get("src"))

            if bio:
                out["bio_handles"] = [f"@{h}" for h in re.findall(r"@([a-zA-Z0-9_]{4,32})", bio)]
                out["bio_links"] = re.findall(r"https?://[^\s<>'\"]+", bio)
    except Exception as e:
        out["preview_error"] = str(e)

    if bot_token:
        try:
            r2 = _HTTP.get(f"https://api.telegram.org/bot{bot_token}/getChat", params={"chat_id": f"@{uname}"}, timeout=4.5)
            j2 = r2.json()
            if j2.get("ok") and isinstance(j2.get("result"), dict):
                res = j2["result"]
                out["telegram_api"] = {
                    "id": res.get("id"),
                    "type": res.get("type"),
                    "title": res.get("title") or res.get("first_name") or "",
                    "bio": res.get("bio") or res.get("description") or "",
                }
                if not out["display_name"] and out["telegram_api"]["title"]:
                    out["display_name"] = out["telegram_api"]["title"]
                if not out["bio"] and out["telegram_api"]["bio"]:
                    out["bio"] = out["telegram_api"]["bio"]
        except Exception:
            pass

    return out
