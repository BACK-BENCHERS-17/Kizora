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
_FIRST_PERSON_REQUEST_RE = re.compile(
    r"^(?:i\s+(?:want|need)|i['’]d\s+like|please\s+give\s+me|give\s+me)\s+",
    re.I,
)


_INTERNAL_CHAT_CMD_RE = re.compile(
    r"(?:\bchat_id\s*=|\bread\s+recent\s+chat\b|\bsuggest\s+a\s+reply\b|\blist\s+my\s+pms\b|\bfind_dm_contacts\b)",
    re.I,
)

_REPLY_CONTEXT_RE = re.compile(
    r'^\[Replying to .*?:\s*"(.*?)"\]\s*\r?\n(.*)$',
    re.I | re.S,
)
_FOLLOWUP_IGNORE_RE = re.compile(
    r"^(?:hi|hello|hey|thanks|thank you|ok|okay|cool|nice|great)[!. ]*$",
    re.I,
)
_FOLLOWUP_PREFIX_RE = re.compile(r"^(?:and|what about|how about|in|for|at|there|same)\s+", re.I)
_AMBIGUOUS_SHORT_QUERY_RE = re.compile(
    r"^(?:rate|rates|price|quote|value|news|latest|update|updates|details)[?.! ]*$",
    re.I,
)
_PUBLIC_NAME_LOOKUP_RE = re.compile(
    r"^(?:check|look\s+up|search\s+for)\s+@?"
    r"([a-z0-9][a-z0-9_.-]*(?:\s+[a-z0-9][a-z0-9_.-]*){0,2})[?.! ]*$",
    re.I,
)
_NON_NAME_LOOKUPS = {"my profile", "my account", "the website", "this profile", "this site"}
_SEARCH_RELEVANCE_STOPWORDS = {
    "about", "after", "again", "also", "and", "are", "ask", "can", "check",
    "details", "for", "from", "him", "his", "how", "into", "latest", "me",
    "more", "my", "news", "of", "on", "or", "please", "pm", "politely",
    "rate", "rates", "service", "services", "the", "their", "them", "they",
    "this", "today", "updates", "what", "when", "where", "which", "who",
    "with", "would", "you",
}


def _current_turn_text(query: str) -> tuple[str, str]:
    text = (query or "").strip()
    match = _REPLY_CONTEXT_RE.match(text)
    if match:
        return match.group(2).strip(), match.group(1).strip()
    return text, ""


def _recent_research_seed(history: list | None) -> str:
    for turn in reversed((history or [])[-12:]):
        if not isinstance(turn, dict) or turn.get("role") != "user":
            continue
        content = turn.get("content")
        if isinstance(content, str) and _WEB_INTENT_RE.search(content):
            return content.strip()
    return ""


def _assistant_requested_detail(history: list | None) -> bool:
    for turn in reversed((history or [])[-6:]):
        if not isinstance(turn, dict) or turn.get("role") != "assistant":
            continue
        content = str(turn.get("content") or "")
        return bool(
            "?" in content
            and re.search(
                r"\b(?:which|what|where|specify|city|country|location|region|please\s+share)\b",
                content,
                re.I,
            )
        )
    return False


def _reply_requested_detail(reply_context: str) -> bool:
    return bool(
        reply_context
        and "?" in reply_context
        and re.search(
            r"\b(?:which|what|where|specify|city|country|location|region|please\s+share)\b",
            reply_context,
            re.I,
        )
    )


def _is_contextual_followup(text: str) -> bool:
    if _FOLLOWUP_PREFIX_RE.match(text):
        return True
    return len(text.split()) <= 2 and not _WEB_INTENT_RE.search(text)


def needs_web_search(query: str, history: list | None = None) -> bool:
    """Return True if the query asks for live facts, current prices, news, weather, or recent info."""
    q, reply_context = _current_turn_text(query)
    if len(q) < 3 or _INTERNAL_CHAT_CMD_RE.search(q):
        return False
    if _AMBIGUOUS_SHORT_QUERY_RE.fullmatch(q):
        return False
    name_lookup = _PUBLIC_NAME_LOOKUP_RE.fullmatch(q)
    if name_lookup and name_lookup.group(1).strip().lower() not in _NON_NAME_LOOKUPS:
        return True
    direct_intent = bool(_WEB_INTENT_RE.search(q))
    is_followup = _is_contextual_followup(q)
    if direct_intent and not is_followup:
        return True
    if _FOLLOWUP_IGNORE_RE.fullmatch(q):
        return False
    if not is_followup:
        return False
    has_context = _reply_requested_detail(reply_context) or _assistant_requested_detail(history)
    if not has_context:
        return False
    return bool(_recent_research_seed(history) or _WEB_INTENT_RE.search(reply_context))


def contextual_search_query(query: str, history: list | None = None) -> str:
    """Resolve brief replies such as a city name against the most recent user research request."""
    current, reply_context = _current_turn_text(query)
    if not current:
        return clean_search_query(query)
    is_followup = _is_contextual_followup(current)
    if _WEB_INTENT_RE.search(current) and not is_followup:
        return clean_search_query(current)[:180]

    seed = ""
    if is_followup and not _FOLLOWUP_IGNORE_RE.fullmatch(current):
        has_context = _reply_requested_detail(reply_context) or _assistant_requested_detail(history)
        if has_context:
            seed = _recent_research_seed(history)
            if not seed and reply_context and _WEB_INTENT_RE.search(reply_context):
                seed = reply_context
    if seed:
        followup = _FOLLOWUP_PREFIX_RE.sub("", current).strip()
        combined = f"{clean_search_query(seed)} {clean_search_query(followup)}".strip()
        return re.sub(r"\s+", " ", combined)[:180]
    return clean_search_query(current)[:180]


def public_telegram_username_candidate(query: str) -> str:
    """Treat a single username-shaped token in an explicit lookup as a public handle candidate."""
    current, _ = _current_turn_text(query)
    match = _PUBLIC_NAME_LOOKUP_RE.fullmatch(current)
    if not match:
        return ""
    candidate = match.group(1).strip()
    if (
        " " in candidate
        or candidate.lower() in _NON_NAME_LOOKUPS
        or not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{3,31}", candidate)
    ):
        return ""
    return candidate


def clean_search_query(raw_query: str) -> str:
    """Strip conversational filler to extract high-precision search keywords."""
    s = (raw_query or "").strip()
    s = _FIRST_PERSON_REQUEST_RE.sub("", s).strip()
    s = _FILLER_PREFIX_RE.sub("", s).strip()
    s = re.sub(r"[?!.,;]+$", "", s).strip()
    return s if len(s) >= 2 else raw_query.strip()


def _relevance_terms(text: str) -> set[str]:
    terms = set()
    for token in re.findall(r"[a-z0-9]+", (text or "").lower()):
        if len(token) < 4 or token in _SEARCH_RELEVANCE_STOPWORDS:
            continue
        if token.endswith("ies") and len(token) > 5:
            token = token[:-3] + "y"
        elif token.endswith("ing") and len(token) > 6:
            token = token[:-3]
        elif token.endswith("ed") and len(token) > 5:
            token = token[:-2]
        elif token.endswith("s") and len(token) > 4:
            token = token[:-1]
        terms.add(token)
    return terms


def _filter_irrelevant_results(query: str, results: list[dict]) -> list[dict]:
    query_terms = _relevance_terms(query)
    if not query_terms:
        return [] if _AMBIGUOUS_SHORT_QUERY_RE.fullmatch(query.strip()) else results

    relevant = []
    for result in results:
        searchable_text = " ".join(
            str(result.get(key) or "")
            for key in ("title", "snippet", "url")
        )
        if query_terms & _relevance_terms(searchable_text):
            relevant.append(result)
    return relevant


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

    merged = _filter_irrelevant_results(clean_q, merged)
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


_TG_MENTION_RE = re.compile(r"(?:(?:https?://)?(?:t\.me|telegram\.me)/(?:s/)?|@)([a-zA-Z][a-zA-Z0-9_]{3,31})\b", re.I)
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


_DOMAIN_TOKEN_RE = re.compile(
    r"\b((?:[a-z0-9-]+\.)+(?:com|net|org|io|ai|pro|dev|cc|eu\.cc|xyz|co|in|app|me|tv|gg|info))\b",
    re.I,
)


def _extract_rich_blocks_text_and_media(blocks: list) -> tuple[list[str], list[dict]]:
    texts: list[str] = []
    media: list[dict] = []
    for blk in blocks or []:
        if not isinstance(blk, dict):
            continue
        if blk.get("text"):
            texts.append(str(blk["text"]).strip())
        for key in ("rich_texts",):
            if isinstance(blk.get(key), list):
                for rt in blk[key]:
                    if isinstance(rt, dict) and rt.get("text"):
                        texts.append(str(rt["text"]).strip())
        if blk.get("type") == "video" and isinstance(blk.get("video"), dict) and blk["video"].get("file_id"):
            media.append({"kind": "video", "file_id": blk["video"]["file_id"], "duration": blk["video"].get("duration", 0)})
        elif blk.get("type") == "photo" and isinstance(blk.get("photo"), list) and blk["photo"]:
            fid = blk["photo"][-1].get("file_id")
            if fid:
                media.append({"kind": "photo", "file_id": fid})
        elif blk.get("type") == "audio" and isinstance(blk.get("audio"), dict) and blk["audio"].get("file_id"):
            media.append({"kind": "audio", "file_id": blk["audio"]["file_id"]})
        if isinstance(blk.get("blocks"), list):
            sub_t, sub_m = _extract_rich_blocks_text_and_media(blk["blocks"])
            texts.extend(sub_t)
            media.extend(sub_m)
    return [t for t in texts if t], media


def _parse_bot_api_post(pm: dict, ch_uname: str = "") -> dict | None:
    if not isinstance(pm, dict):
        return None
    if pm.get("channel_chat_created") or pm.get("new_chat_title") or pm.get("pinned_message"):
        if not (pm.get("text") or pm.get("caption") or pm.get("rich_message")):
            return None
    mid = int(pm.get("message_id") or 0)
    txt_parts: list[str] = []
    if pm.get("text"):
        txt_parts.append(str(pm["text"]).strip())
    if pm.get("caption"):
        txt_parts.append(str(pm["caption"]).strip())
    media: list[dict] = []
    if isinstance(pm.get("rich_message"), dict):
        rt, rm = _extract_rich_blocks_text_and_media(pm["rich_message"].get("blocks") or [])
        txt_parts.extend(rt)
        media.extend(rm)
    if isinstance(pm.get("photo"), list) and pm["photo"]:
        fid = pm["photo"][-1].get("file_id")
        if fid:
            media.append({"kind": "photo", "file_id": fid})
    if isinstance(pm.get("video"), dict) and pm["video"].get("file_id"):
        media.append({"kind": "video", "file_id": pm["video"]["file_id"], "duration": pm["video"].get("duration", 0)})
    if isinstance(pm.get("animation"), dict) and pm["animation"].get("file_id"):
        media.append({"kind": "video", "file_id": pm["animation"]["file_id"]})
    if isinstance(pm.get("sticker"), dict) and pm["sticker"].get("file_id"):
        st = pm["sticker"]
        media.append({"kind": "sticker", "file_id": st["file_id"], "emoji": st.get("emoji", ""), "is_video": bool(st.get("is_video"))})
    if isinstance(pm.get("audio"), dict) and pm["audio"].get("file_id"):
        media.append({"kind": "audio", "file_id": pm["audio"]["file_id"]})
    if isinstance(pm.get("document"), dict) and pm["document"].get("file_id"):
        media.append({"kind": "document", "file_id": pm["document"]["file_id"], "filename": pm["document"].get("file_name", "")})

    clean_text = " ".join(p for p in txt_parts if p).strip()
    if not clean_text and not media:
        return None
    from datetime import datetime, timezone
    dt_str = ""
    if pm.get("date"):
        try:
            dt_str = datetime.fromtimestamp(int(pm["date"]), tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        except Exception:
            dt_str = str(pm["date"])
    return {
        "message_id": mid,
        "url": f"https://t.me/{ch_uname.lstrip('@')}/{mid}" if ch_uname and mid else "",
        "date": dt_str,
        "text": clean_text[:280],
        "media": media,
        "media_summary": ", ".join(f"{m['kind']}" for m in media) if media else "text",
    }


def _find_personal_channel_owner_uid(ch_uname: str, bot_token: str) -> int:
    target = (ch_uname or "").strip().lstrip("@").lower()
    if not target or not bot_token:
        return 0
    try:
        from models.db import get_sync_db, sync_get_config, sync_set_config
        cached = sync_get_config(f"pchat_owner:{target}")
        if cached:
            return int(cached)
        cand_uids: list[int] = []
        for acc in list(get_sync_db().tg_accounts.find({})):
            if acc.get("uid"):
                cand_uids.append(int(acc["uid"]))
        for u in list(get_sync_db().users.find({}))[:15]:
            if u.get("uid") and int(u["uid"]) not in cand_uids:
                cand_uids.append(int(u["uid"]))
        for cid_u in cand_uids[:12]:
            try:
                c = _HTTP.get(f"https://api.telegram.org/bot{bot_token}/getChat", params={"chat_id": cid_u}, timeout=3.5).json().get("result") or {}
                pc = c.get("personal_chat") or {}
                pc_un = str(pc.get("username") or "").strip().lstrip("@").lower()
                if pc_un:
                    sync_set_config(f"pchat_owner:{pc_un}", int(cid_u))
                if pc_un == target:
                    return int(cid_u)
            except Exception:
                continue
    except Exception:
        pass
    return 0


def fetch_channel_posts(channel_uname: str, bot_token: str = "", known_uid: int = 0, limit: int = 12) -> tuple[list[dict], list[dict]]:
    """Fetch real channel posts via t.me/s/<channel> or Bot API 10.0 getUserPersonalChatMessages."""
    uname = (channel_uname or "").strip().lstrip("@")
    posts: list[dict] = []
    media_out: list[dict] = []

    if uname:
        try:
            r = _HTTP.get(f"https://t.me/s/{uname}", headers=_HEADERS, timeout=6.0)
            if r.status_code == 200 and "/s/" in str(r.url):
                soup = BeautifulSoup(r.text, "html.parser")
                for wrap in soup.select(".tgme_widget_message_wrap")[-limit:]:
                    box = wrap.select_one(".tgme_widget_message")
                    dp = (box.get("data-post") or "") if box else ""
                    pid = dp.split("/")[-1] if "/" in dp else ""
                    txt_el = wrap.select_one(".tgme_widget_message_text")
                    dt_el = wrap.select_one("a.tgme_widget_message_date time")
                    ph_els = wrap.select(".tgme_widget_message_photo_wrap")
                    vd_els = wrap.select("video.tgme_widget_message_video")
                    p_media = []
                    for ph_el in ph_els[:6]:
                        if ph_el.get("style"):
                            m_bg = re.search(r"url\(['\"]?(https?://[^'\")]+)", ph_el["style"])
                            if m_bg:
                                p_media.append({"kind": "photo", "url": m_bg.group(1)})
                    for vd_el in vd_els[:2]:
                        vd_url = (vd_el.get("src") or "").strip()
                        if vd_url:
                            p_media.append({"kind": "video", "url": vd_url})
                    txt = txt_el.get_text(" ", strip=True)[:280] if txt_el else ""
                    if txt or p_media:
                        posts.append({
                            "message_id": pid,
                            "url": f"https://t.me/{uname}/{pid}" if pid else f"https://t.me/s/{uname}",
                            "date": dt_el.get("datetime", "") if dt_el else "",
                            "text": txt,
                            "media_summary": ", ".join(m["kind"] for m in p_media) if p_media else "text",
                        })
                        media_out.extend(p_media)
        except Exception:
            pass

    if not posts and bot_token:
        owner_u = int(known_uid or 0) or _find_personal_channel_owner_uid(uname, bot_token)
        if owner_u > 0:
            try:
                rp_msgs = _HTTP.get(
                    f"https://api.telegram.org/bot{bot_token}/getUserPersonalChatMessages",
                    params={"user_id": owner_u, "limit": min(20, max(5, limit))},
                    timeout=5.0,
                ).json()
                if rp_msgs.get("ok") and isinstance(rp_msgs.get("result"), list):
                    for pm in rp_msgs["result"]:
                        parsed = _parse_bot_api_post(pm, ch_uname=uname)
                        if parsed:
                            media_out.extend(parsed.get("media") or [])
                            posts.append({
                                "message_id": parsed["message_id"],
                                "url": parsed["url"],
                                "date": parsed["date"],
                                "text": parsed["text"],
                                "media_summary": parsed["media_summary"],
                            })
            except Exception:
                pass

    return posts[:limit], media_out[:12]


def _shallow_site_info(url_or_host: str) -> dict:
    raw = (url_or_host or "").strip()
    target = raw if raw.startswith(("http://", "https://")) else f"https://{raw}"
    host = (urllib.parse.urlparse(target).hostname or "").lower()
    if not host:
        return {}
    try:
        socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except Exception:
        return {"host": host, "dns_resolved": False}
    try:
        r = _HTTP.get(target, headers=_HEADERS, timeout=5.5)
        soup = BeautifulSoup(r.text[:60000], "html.parser")
        title = soup.title.get_text(" ", strip=True)[:120] if soup.title else ""
        desc = soup.find("meta", attrs={"name": re.compile("^description$", re.I)}) or soup.find("meta", attrs={"property": "og:description"})
        meta = (desc.get("content") or "").strip()[:200] if desc else ""
        h1 = soup.find("h1").get_text(" ", strip=True)[:100] if soup.find("h1") else ""
        return {
            "host": host,
            "final_url": str(r.url),
            "status_code": r.status_code,
            "title": title,
            "description": meta,
            "h1": h1,
        }
    except Exception as e:
        return {"host": host, "dns_resolved": True, "error": str(e)}


def inspect_telegram_profile(username: str = "", bot_token: str = "", deep: bool = True, known_uid: int = 0) -> dict:
    """Inspect a public Telegram @username / channel / bot via t.me preview, Bot API getChat, profile photos & linked bio entities."""
    uname = (username or "").strip().lstrip("@")
    if "t.me/" in uname:
        uname = uname.split("t.me/", 1)[1].split("/", 1)[0].split("?", 1)[0]
    if uname.lower() in ("", "none", "null"):
        uname = ""
    if uname and not re.fullmatch(r"[a-zA-Z0-9_]{4,32}", uname):
        return {"error": f"Invalid Telegram username: {username}"}
    if not uname and not known_uid:
        return {"error": "Telegram username or user ID required"}

    if not known_uid and uname and deep:
        try:
            from models.db import sync_lookup_uid_by_username
            known_uid = sync_lookup_uid_by_username(uname)
        except Exception:
            known_uid = 0

    out: dict = {
        "username": f"@{uname}" if uname else f"id:{known_uid}",
        "url": f"https://t.me/{uname}" if uname else "",
        "display_name": "",
        "bio": "",
        "extra": "",
        "has_photo": False,
        "photo_url": "",
        "video_url": "",
        "has_video": False,
        "bio_links": [],
        "bio_handles": [],
        "profile_photo_file_ids": [],
        "telegram_api": {},
    }

    if uname:
        try:
            r = _HTTP.get(f"https://t.me/{uname}", headers=_HEADERS, timeout=6.0)
            if r.status_code == 200:
                soup = BeautifulSoup(r.text, "html.parser")
                t_el = soup.select_one(".tgme_page_title")
                e_el = soup.select_one(".tgme_page_extra")
                d_el = soup.select_one(".tgme_page_description")
                p_el = soup.select_one(".tgme_page_photo_image")
                v_el = soup.select_one(".tgme_page_photo video source, .tgme_page_photo video, video source, video")

                display_name = t_el.get_text(" ", strip=True) if t_el else ""
                extra = e_el.get_text(" ", strip=True) if e_el else ""
                bio = d_el.get_text(" ", strip=True) if d_el else ""

                generic_placeholder = f"if you have telegram, you can contact @{uname}".lower()
                if bio.lower().startswith(generic_placeholder) or ("you can contact @" in bio.lower() and "right away" in bio.lower()):
                    out["public_preview_available"] = False
                    bio = ""
                else:
                    out["public_preview_available"] = bool(display_name or bio or extra)

                out["display_name"] = display_name
                out["extra"] = extra
                out["bio"] = bio
                photo_src = (p_el.get("src") or "").strip() if p_el else ""
                video_src = (v_el.get("src") or "").strip() if v_el else ""
                out["photo_url"] = photo_src
                out["video_url"] = video_src
                out["has_photo"] = bool(photo_src)
                out["has_video"] = bool(video_src)

                if bio:
                    out["bio_handles"] = list(dict.fromkeys(f"@{h}" for h in re.findall(r"@([a-zA-Z0-9_]{4,32})", bio)))
                    urls = re.findall(r"https?://[^\s<>'\"]+", bio)
                    domains = [d for d in _DOMAIN_TOKEN_RE.findall(bio) if not any(d.lower() in u.lower() for u in urls)]
                    out["bio_links"] = list(dict.fromkeys(urls + domains))
        except Exception as e:
            out["preview_error"] = str(e)

    if bot_token:
        chat_ref: str | int = int(known_uid) if known_uid else f"@{uname}"
        try:
            r2 = _HTTP.get(f"https://api.telegram.org/bot{bot_token}/getChat", params={"chat_id": chat_ref}, timeout=4.5)
            j2 = r2.json()
            if j2.get("ok") and isinstance(j2.get("result"), dict):
                res = j2["result"]
                if not uname and res.get("username"):
                    uname = str(res["username"])
                    out["username"] = f"@{uname}"
                    out["url"] = f"https://t.me/{uname}"
                api_info = {
                    "id": res.get("id"),
                    "type": res.get("type"),
                    "title": res.get("title") or res.get("first_name") or "",
                    "bio": res.get("bio") or res.get("description") or "",
                }
                if res.get("personal_chat"):
                    pc = res["personal_chat"]
                    api_info["personal_chat"] = {
                        "id": pc.get("id"),
                        "title": pc.get("title", ""),
                        "username": f"@{pc['username']}" if pc.get("username") else "",
                    }
                    if pc.get("username") and res.get("id") and res.get("type") == "private":
                        try:
                            from models.db import sync_set_config
                            sync_set_config(f"pchat_owner:{pc['username'].lstrip('@').lower()}", int(res["id"]))
                        except Exception:
                            pass
                    if pc.get("username") and f"@{pc['username']}" not in out["bio_handles"]:
                        out["bio_handles"].append(f"@{pc['username']}")
                if res.get("business_intro"):
                    bi = res["business_intro"]
                    api_info["business_intro"] = {"title": bi.get("title", ""), "message": bi.get("message", "")}
                if res.get("business_location"):
                    api_info["business_location"] = res["business_location"].get("address", "")
                if res.get("first_profile_audio"):
                    pa = res["first_profile_audio"]
                    api_info["profile_audio"] = {
                        "title": pa.get("title", ""),
                        "performer": pa.get("performer", ""),
                        "duration_sec": pa.get("duration", 0),
                    }
                if res.get("ton_wallet_card"):
                    api_info["ton_wallet_card"] = res["ton_wallet_card"].get("address", "")
                if res.get("rating") and isinstance(res["rating"], dict):
                    api_info["rating"] = res["rating"]
                out["telegram_api"] = api_info
                api_uid = int(known_uid or (res.get("id") if res.get("type") == "private" else 0) or 0)
                if res.get("personal_chat") or (deep and res.get("type") in ("channel", "supergroup")):
                    ch_target = (res.get("personal_chat") or {}).get("username") or uname
                    ch_posts, ch_media = fetch_channel_posts(ch_target, bot_token=bot_token, known_uid=api_uid, limit=12)
                    if ch_posts:
                        out["channel_posts"] = ch_posts
                        api_info["personal_chat_recent_posts"] = [p["text"] or f"[{p['media_summary']}]" for p in ch_posts[:5]]
                    if ch_media:
                        out["channel_media"] = ch_media
                if not out["display_name"] and api_info["title"]:
                    out["display_name"] = api_info["title"]
                if not out["bio"] and api_info["bio"]:
                    out["bio"] = api_info["bio"]
                if not out["bio_handles"] and out["bio"]:
                    out["bio_handles"] = list(dict.fromkeys(f"@{h}" for h in re.findall(r"@([a-zA-Z0-9_]{4,32})", out["bio"])))
                if not out["bio_links"] and out["bio"]:
                    urls = re.findall(r"https?://[^\s<>'\"]+", out["bio"])
                    domains = [d for d in _DOMAIN_TOKEN_RE.findall(out["bio"]) if not any(d.lower() in u.lower() for u in urls)]
                    out["bio_links"] = list(dict.fromkeys(urls + domains))
        except Exception:
            pass

        if known_uid:
            try:
                rp = _HTTP.get(
                    f"https://api.telegram.org/bot{bot_token}/getUserProfilePhotos",
                    params={"user_id": int(known_uid), "limit": 20},
                    timeout=4.5,
                ).json()
                if rp.get("ok") and isinstance(rp.get("result"), dict):
                    photos = rp["result"].get("photos") or []
                    out["total_profile_photos"] = rp["result"].get("total_count", len(photos))
                    out["has_photo"] = out["has_photo"] or bool(photos)
                    all_fids = [p_sizes[-1]["file_id"] for p_sizes in photos if p_sizes and p_sizes[-1].get("file_id")]
                    out["profile_photo_file_ids"] = all_fids
                    if all_fids:
                        out["profile_photo_file_id"] = all_fids[0]
            except Exception:
                pass

    # Deep follow-up inspection of bio @handles and websites in parallel
    if deep and (out["bio_handles"] or out["bio_links"]):
        handle_futs = [
            _WORKERS.submit(inspect_telegram_profile, h, bot_token, False, 0)
            for h in out["bio_handles"][:4]
            if h.lstrip("@").lower() != uname.lower()
        ]
        link_futs = [_WORKERS.submit(_shallow_site_info, u) for u in out["bio_links"][:2]]

        linked_handles = []
        linked_channel_cand = ""
        for hf in handle_futs:
            try:
                hr = hf.result(timeout=5.0)
                if hr and not hr.get("error"):
                    h_type = ((hr.get("telegram_api") or {}).get("type") or "").lower()
                    h_extra = (hr.get("extra") or "").lower()
                    is_ch = bool(h_type == "channel" or "subscriber" in h_extra)
                    if is_ch and not linked_channel_cand and hr.get("username"):
                        linked_channel_cand = str(hr["username"])
                    linked_handles.append({
                        "username": hr.get("username"),
                        "display_name": hr.get("display_name"),
                        "type": ("channel" if is_ch else h_type or "user"),
                        "extra": hr.get("extra"),
                        "bio": (hr.get("bio") or "")[:180],
                    })
            except Exception:
                pass
        if linked_handles:
            out["linked_entities"] = linked_handles
        if linked_channel_cand and not out.get("channel_posts") and not out.get("channel_media"):
            try:
                l_posts, l_media = fetch_channel_posts(linked_channel_cand, bot_token=bot_token, limit=10)
                if l_posts:
                    out["linked_channel"] = linked_channel_cand
                    out["linked_channel_posts"] = l_posts
                if l_media:
                    out["linked_channel"] = linked_channel_cand
                    out["linked_channel_media"] = l_media
            except Exception:
                pass

        linked_sites = []
        for lf in link_futs:
            try:
                sr = lf.result(timeout=5.0)
                if sr:
                    linked_sites.append(sr)
            except Exception:
                pass
        if linked_sites:
            out["linked_sites"] = linked_sites

    return out
