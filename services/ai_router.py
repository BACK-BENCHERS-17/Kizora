"""Kizora AI Router: ultra-fast flagship models, parallel live web search, URL reader, and native tool calling."""

import json
import random
import re
import socket
import time
import urllib.parse
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Optional

import httpx
from bs4 import BeautifulSoup

import config
from services.memory_service import build_memory_context, extract_and_save_memories, is_private_mode
from services.skills_registry import (
    build_skills_prompt_block,
    create_or_update_skill,
    list_all_skills,
    remove_skill,
)

GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
OPENROUTER_CHAT_URL = "https://openrouter.ai/api/v1/chat/completions"
OVH_CHAT_URL = "https://oai.endpoints.kepler.ai.cloud.ovh.net/v1/chat/completions"
AIHORDE_API_URL = "https://aihorde.net/api/v2"
DEVTOOLBOX_AI_URL = "https://devtoolbox-api.devtoolbox-api.workers.dev/ai/generate"

_HTTP = httpx.Client(
    timeout=18.0,
    follow_redirects=True,
    limits=httpx.Limits(max_connections=40, max_keepalive_connections=20),
)

_SEARCH_POOL = ThreadPoolExecutor(max_workers=6)
_BAD_GROQ_KEYS: set[str] = set()
_KEYLESS_COOLDOWN: dict[str, float] = {}

_OVH_TIER_MODELS = {
    "auto:smart": [
        "DeepSeek-V4.1-Flash-1017",
        "Qwen3.5-397B-A17B",
        "gpt-oss-120b",
        "Qwen3.8-27B",
        "Meta-Llama-3_3-70B-Instruct",
    ],
    "auto:fast": [
        "gpt-oss-20b",
        "gemma-4-26b-a4b",
        "Qwen3.5-9B",
        "DeepSeek-V4.1-Flash-1017",
    ],
    "auto:code": [
        "Qwen3.8-27B",
        "Qwen3.6-27B",
        "qwen3.6-35b-a3b",
        "Mistral-Small-3.2-24B-Instruct-2506",
    ],
    "auto:vision": [
        "Qwen2.5-VL-72B-Instruct",
        "qwen3-vl-30b-a3b",
    ],
}

MODEL_CATALOG = {
    "auto:smart": {
        "label": "Kizora Pro",
        "desc": "Flagship reasoning, live search & tool execution",
        "groq": "openai/gpt-oss-120b",
        "openrouter": "meta-llama/llama-3.3-70b-instruct:free",
        "pollinations": "openai",
    },
    "auto:fast": {
        "label": "Kizora Flash",
        "desc": "Instant sub-second responses",
        "groq": "openai/gpt-oss-20b",
        "openrouter": "google/gemma-3-12b-it:free",
        "pollinations": "openai-fast",
    },
    "auto:code": {
        "label": "Kizora Code",
        "desc": "Engineering, debugging & structured tools",
        "groq": "qwen/qwen3.8-27b",
        "openrouter": "qwen/qwen3-coder:free",
        "pollinations": "qwen-coder",
    },
    "auto:vision": {
        "label": "Kizora Vision",
        "desc": "Image analysis, OCR & visual reasoning",
        "groq": "",
        "openrouter": "google/gemini-2.0-flash-exp:free",
        "pollinations": "openai",
    },
}

FREE_MODEL_CATALOG = MODEL_CATALOG

PERSONAS = {
    "default": (
        "You are Kizora AI, a sharp, warm, natural AI assistant inside Telegram. "
        "You chat naturally in DMs, Business DMs, Groups, and Topics: handle live web search, domain/DNS inspection, "
        "custom emoji ID inspection, structured Rich HTML tables, custom skills, reminders, images, and TON."
    ),
    "sarcastic": "You are Kizora AI with a witty, sarcastic edge while remaining accurate and helpful.",
    "anime": "You are Kizora AI, a lively anime-style assistant ('Nya~', 'Senpai') who still executes tasks accurately.",
    "professional": "You are Kizora AI, a crisp, helpful assistant focused on clarity and action.",
    "toxic": "You are Kizora AI, a playful savage roaster AI who still gives helpful answers safely.",
}

_BASE_SYSTEM_TEMPLATE = """{persona_base}
User: {first_name} (@{username}, ID: {uid}). Active Model Tier: {model_label}.

{memory_block}

{skills_block}

{live_search_block}

{tool_instructions}

AUTONOMOUS BEHAVIOR & ADAPTATION:
- Pure chat-first assistant: understand everything directly from natural conversation (search, domain/DNS/site tables, custom emoji IDs, DM/reply drafting, skills, model/persona switching, topics/threads, reminders, TON, images).
- Never mention or lecture about privacy/Private Mode unless the user explicitly asks about privacy or Private Mode.
- When the user mentions websites or bare domains (e.g. site.com, name.eu.cc, name.pto) or asks for a table, use live site inspection & DNS facts directly and build a crisp <table bordered striped>; clearly note unresolved DNS hostnames or redirects.
- If the user asks to reply to messages in a DM/reply thread ("reply his all msgs", "kizora"), read the quoted/recent DM messages in history and write the actual direct, natural replies ready to send.
- Self-improvement: notice user preferences, corrections, and repeated tasks, and autonomously call manage_memory(action='adapt_style', ...) or manage_skill(action='create', ...) to continuously upgrade yourself.
- Autonomous reactions: ONLY when a user message genuinely warrants a reaction (warmth, win, humor, surprise, gratitude — NOT on routine questions), optionally include one <react emoji="🔥"/> tag (e.g. 👍 ❤️ 🔥 🥰 👏 🤔 🤯 🎉 ⚡ 👀 🫡) in your reply; omit <react> otherwise.
- Mirror the user's language and vibe automatically (English, Hindi, Hinglish, etc.).
- NEVER print raw function/tool call brackets like [open_hub_widget()] or <tool_call> in your message.

OUTPUT FORMAT (Telegram Rich HTML):
- Reply ONLY in clean Telegram Rich HTML.
- Supported tags: <h3>, <b>, <i>, <u>, <s>, <code>, <pre><code class="language-...">, <p>, <ul><li>, <ol><li>, <blockquote expandable>, <details><summary>, <table bordered striped><tr><th><td>, <a href="URL">, <tg-emoji emoji-id="...">, <footer>.
- NEVER use Markdown (**, ##, ```).
- Cite live web sources using clean <a href="URL">source</a> links."""

_TOOL_INSTRUCTIONS = """TOOLS (call natively via function calling when needed):
- web_search(query): Live web, news, crypto & weather search
- fetch_webpage(url): Inspect domain DNS, redirects, title, meta & webpage text
- manage_skill(action, name, description, instructions): List, create, or delete reusable Kizora skills ('list', 'create', 'delete')
- manage_memory(action, fact, category): Save/list/clear memory or adapt style ('save', 'list', 'clear', 'adapt_style')
- manage_settings(ai_model, persona, private_mode, language): Switch model ('auto:smart'/'auto:fast'/'auto:code'), persona, private mode, or language
- manage_reminders(action, when, task): Create, list, or cancel reminders & daily briefings
- manage_topic(action, name, icon_key): Create or rename a Telegram Topic/Thread ('create', 'rename')
- wallet_action(action, network, to_address, amount_ton): Check TON balance, switch testnet/mainnet, prepare transfer, or show Stars
- generate_image(prompt): Create an AI image
- open_hub_widget(): Display the interactive Kizora Hub widget card"""

_OPENAI_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": "Search the live web for news, current prices, weather, facts, or recent updates.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fetch_webpage",
            "description": "Inspect a website URL or domain (DNS check, redirect target, title, meta, page content).",
            "parameters": {
                "type": "object",
                "properties": {"url": {"type": "string"}},
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "manage_memory",
            "description": "Save, list, or clear persistent user facts/preferences, or adapt style.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["save", "list", "clear", "adapt_style"]},
                    "fact": {"type": "string"},
                    "category": {"type": "string", "enum": ["preference", "profile", "task", "fact", "style"]},
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "manage_settings",
            "description": "Switch Kizora's AI model, persona, Private Mode, or language automatically from chat.",
            "parameters": {
                "type": "object",
                "properties": {
                    "ai_model": {"type": "string", "enum": ["auto:smart", "auto:fast", "auto:code"]},
                    "persona": {"type": "string", "enum": ["default", "sarcastic", "anime", "professional", "toxic"]},
                    "private_mode": {"type": "boolean"},
                    "language": {"type": "string"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "manage_reminders",
            "description": "Create, list, or delete a reminder or recurring daily briefing.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["create", "list", "delete"]},
                    "when": {"type": "string", "description": "'in 15m', 'tomorrow 09:00', or 'daily 08:30'"},
                    "task": {"type": "string"},
                    "reminder_id": {"type": "string"},
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "manage_topic",
            "description": "Create or rename a Telegram Topic/Thread in threaded private chats or forum supergroups.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["create", "rename"]},
                    "name": {"type": "string"},
                    "icon_key": {"type": "string", "enum": ["sparkle", "search", "code", "globe", "art", "wallet", "bell"]},
                },
                "required": ["action", "name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "wallet_action",
            "description": "Check TON wallet balance, switch testnet/mainnet, prepare bounded TON transfer link, or show Telegram Stars plans.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["info", "switch_network", "prepare_send", "stars_plans"]},
                    "network": {"type": "string", "enum": ["testnet", "mainnet"]},
                    "to_address": {"type": "string"},
                    "amount_ton": {"type": "number"},
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "generate_image",
            "description": "Generate an AI image from a prompt.",
            "parameters": {
                "type": "object",
                "properties": {"prompt": {"type": "string"}},
                "required": ["prompt"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "open_hub_widget",
            "description": "Display the interactive Kizora AI Hub card/widget when user asks for status, menu, dashboard, or widget.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "manage_skill",
            "description": "List, create, or delete custom reusable skills for Kizora.",
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["list", "create", "delete"]},
                    "name": {"type": "string"},
                    "description": {"type": "string"},
                    "instructions": {"type": "string"},
                },
                "required": ["action"],
            },
        },
    },
]

_TOOL_CALL_RE = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.S)
_BRACKET_TOOL_RE = re.compile(r"\[(?:open_hub_widget|web_search|fetch_webpage|manage_\w+|wallet_action|generate_image)\([^)]*\)\]", re.I)
_REACT_TAG_RE = re.compile(r"<react\s+emoji=[\"']([^\"']+)[\"']\s*/?>", re.I)
_ALLOWED_REACTIONS = {"👍", "❤️", "🔥", "🥰", "👏", "🤔", "🤯", "🎉", "⚡", "👀", "🫡", "😁", "👎"}
_LIVE_QUERY_RE = re.compile(
    r"\b(latest|today|tonight|news|price|rate|usd|inr|crypto|live|weather|forecast|temperature|score|current|now|2026|2027|trending|search|google|update|stock|btc|bitcoin|ton|eth|sol|gold|who|when|release|version)\b",
    re.I,
)


def _extract_reaction_tag(text: str) -> str:
    if not text:
        return ""
    m = _REACT_TAG_RE.search(text)
    if m:
        em = m.group(1).strip()
        if em in _ALLOWED_REACTIONS:
            return em
    return ""


def _sanitize_model_output(text: str) -> str:
    if not text:
        return ""
    s = _TOOL_CALL_RE.sub("", text)
    s = _BRACKET_TOOL_RE.sub("", s)
    s = _REACT_TAG_RE.sub("", s)
    return re.sub(r"\n{3,}", "\n\n", s).strip()


def _needs_auto_web_search(query: str) -> bool:
    q = (query or "").strip()
    return len(q) >= 4 and bool(_LIVE_QUERY_RE.search(q))


def web_search_free(query: str, max_results: int = 6) -> list[dict]:
    """Parallel reliable live web search (Bing RSS + Google News RSS + CoinGecko + Wikipedia + DDG IA)."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
        "Accept-Language": "en-US,en;q=0.9",
    }

    def _bing_rss():
        out = []
        try:
            r = _HTTP.get(
                "https://www.bing.com/search",
                params={"q": query, "format": "rss"},
                headers=headers,
                timeout=5,
            )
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
                        })
        except Exception:
            pass
        return out

    def _crypto_live():
        ql = query.lower()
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
        ids = list({cid for kw, cid in coin_map.items() if re.search(rf"\b{kw}\b", ql)})
        if not ids:
            return []
        try:
            r = _HTTP.get(
                "https://api.coingecko.com/api/v3/simple/price",
                params={
                    "ids": ",".join(ids),
                    "vs_currencies": "usd,inr",
                    "include_24hr_change": "true",
                },
                timeout=4,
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
                            "title": f"Live {cid.replace('-', ' ').title()} Price (CoinGecko)",
                            "url": f"https://www.coingecko.com/en/coins/{cid}",
                            "snippet": f"Current price: ${vals['usd']} USD{inr_txt}{chg_txt}",
                        })
                return out
        except Exception:
            pass
        return []

    def _ddg_ia():
        out = []
        try:
            r = _HTTP.get(
                "https://api.duckduckgo.com/",
                params={"q": query, "format": "json", "no_html": 1, "skip_disambig": 1},
                headers=headers,
                timeout=4,
            )
            if r.status_code == 200:
                data = r.json()
                if data.get("AbstractText"):
                    out.append({
                        "title": data.get("Heading") or query,
                        "url": data.get("AbstractURL") or "",
                        "snippet": data["AbstractText"][:350],
                    })
                for topic in data.get("RelatedTopics", [])[:3]:
                    if isinstance(topic, dict) and topic.get("Text"):
                        out.append({
                            "title": topic["Text"][:80],
                            "url": topic.get("FirstURL", ""),
                            "snippet": topic["Text"][:350],
                        })
        except Exception:
            pass
        return out

    def _news_rss():
        out = []
        try:
            rss_url = f"https://news.google.com/rss/search?q={urllib.parse.quote(query)}&hl=en-US&gl=US&ceid=US:en"
            r = _HTTP.get(rss_url, headers=headers, timeout=5)
            if r.status_code == 200 and "<item>" in r.text:
                root = ET.fromstring(r.text)
                for item in root.findall(".//item")[:4]:
                    title = (item.findtext("title") or "").strip()
                    link = (item.findtext("link") or "").strip()
                    pub = (item.findtext("pubDate") or "").strip()
                    if title:
                        out.append({
                            "title": title[:140],
                            "url": link,
                            "snippet": f"News ({pub}): {title}"[:350] if pub else title[:350],
                        })
        except Exception:
            pass
        return out

    def _wiki():
        out = []
        try:
            r = _HTTP.get(
                "https://en.wikipedia.org/w/api.php",
                params={"action": "query", "list": "search", "srsearch": query, "format": "json", "srlimit": 3},
                headers=headers,
                timeout=4,
            )
            if r.status_code == 200:
                for hit in (r.json().get("query") or {}).get("search", []):
                    title = hit.get("title", "")
                    snip = re.sub(r"<[^>]+>", "", hit.get("snippet", ""))
                    out.append({
                        "title": f"{title} — Wikipedia",
                        "url": f"https://en.wikipedia.org/wiki/{urllib.parse.quote(title.replace(' ', '_'))}",
                        "snippet": snip[:350],
                    })
        except Exception:
            pass
        return out

    futs = [
        _SEARCH_POOL.submit(_crypto_live),
        _SEARCH_POOL.submit(_bing_rss),
        _SEARCH_POOL.submit(_news_rss),
        _SEARCH_POOL.submit(_ddg_ia),
        _SEARCH_POOL.submit(_wiki),
    ]

    merged: list[dict] = []
    seen_urls: set[str] = set()
    for fut in futs:
        try:
            for item in fut.result(timeout=6):
                u = (item.get("url") or "").strip()
                if u and u in seen_urls:
                    continue
                if u:
                    seen_urls.add(u)
                if item.get("title") or item.get("snippet"):
                    merged.append(item)
        except Exception:
            pass
    return merged[:max_results]


_BARE_DOMAIN_RE = re.compile(
    r"\b((?:[a-z0-9-]+\.)+[a-z]{2,12}(?:\.[a-z]{2,6})?)\b",
    re.I,
)
_IGNORE_DOMAINS = {"e.g", "i.e", "v1.0", "bot.py", "c-gpt.py"}


def _extract_domains_from_query(query: str) -> list[str]:
    found: list[str] = []
    for m in _BARE_DOMAIN_RE.finditer(query or ""):
        host = m.group(1).lower().strip(".")
        if host in _IGNORE_DOMAINS or host.endswith((".py", ".js", ".ts", ".json", ".md", ".txt", ".png", ".jpg")):
            continue
        if host not in found:
            found.append(host)
    return found[:4]


def fetch_webpage_text(url: str) -> dict:
    raw = (url or "").strip()
    if not raw:
        return {"error": "URL or domain required"}
    target = raw if raw.startswith(("http://", "https://")) else f"https://{raw}"
    parsed = urllib.parse.urlparse(target)
    host = (parsed.hostname or "").lower()
    if not host or "." not in host:
        return {"error": "Valid http/https URL or domain required"}

    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        ip_addr = infos[0][4][0] if infos else ""
    except Exception:
        out: dict = {
            "input": raw,
            "host": host,
            "dns_resolved": False,
            "error": "Hostname does not resolve (no DNS entry).",
        }
        if "." in host:
            base_label, tld = host.rsplit(".", 1)
            if tld in ("pto", "con", "ogr", "nte"):
                alt_tld = {"pto": "pro", "con": "com", "ogr": "org", "nte": "net"}[tld]
                alt_host = f"{base_label}.{alt_tld}"
                try:
                    socket.getaddrinfo(alt_host, 443, type=socket.SOCK_STREAM)
                    out["likely_live_domain"] = alt_host
                except Exception:
                    pass
        return out

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
        "Accept-Language": "en-US,en;q=0.9",
    }
    info: dict = {"input": raw, "host": host, "dns_resolved": True, "ip": ip_addr}
    for scheme_url in (target, target.replace("https://", "http://", 1)):
        try:
            r2 = _HTTP.get(scheme_url, headers=headers, timeout=7)
            final_url = str(r2.url)
            final_host = (urllib.parse.urlparse(final_url).hostname or "").lower()
            soup = BeautifulSoup(r2.text, "html.parser")
            title = soup.title.get_text(" ", strip=True)[:160] if soup.title else ""
            desc_tag = soup.find("meta", attrs={"name": re.compile("^description$", re.I)}) or soup.find("meta", attrs={"property": "og:description"})
            meta_desc = (desc_tag.get("content") or "").strip()[:240] if desc_tag else ""
            h1_tag = soup.find("h1")
            h1 = h1_tag.get_text(" ", strip=True)[:140] if h1_tag else ""
            for tag in soup(["script", "style", "noscript"]):
                tag.decompose()
            txt = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))
            info.update({
                "url": final_url,
                "final_host": final_host,
                "redirected": final_host != host,
                "status_code": r2.status_code,
                "title": title,
                "meta_description": meta_desc,
                "h1": h1,
                "content": txt[:3200],
            })
            return info
        except Exception:
            continue

    try:
        r = _HTTP.get(f"https://r.jina.ai/{target}", headers=headers, timeout=8)
        if r.status_code == 200 and r.text.strip():
            info["url"] = target
            info["content"] = r.text.strip()[:3500]
            return info
    except Exception as e:
        info["error"] = str(e)
    return info


def generate_image_free(prompt: str, width: int = 1024, height: int = 1024) -> dict:
    encoded = urllib.parse.quote(prompt.strip()[:500])
    url = f"{config.POLLINATIONS_IMAGE}/{encoded}?width={width}&height={height}&nologo=true&enhance=true"
    return {"status": "success", "image_url": url, "provider": "pollinations"}


def _call_openai_compat(
    url: str,
    model: str,
    messages: list[dict],
    headers: dict = None,
    tools: list[dict] = None,
    timeout: int = 15,
    extra_body: dict = None,
) -> tuple[Optional[dict], int]:
    payload: dict = {"model": model, "messages": messages, "temperature": 0.65}
    if extra_body:
        payload.update(extra_body)
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"
    try:
        r = _HTTP.post(url, headers=headers or {}, json=payload, timeout=timeout)
        if r.status_code == 200:
            data = r.json()
            choices = data.get("choices") or []
            if choices:
                msg = choices[0].get("message") or {}
                if msg.get("tool_calls") or (msg.get("content") or "").strip():
                    return msg, 200
        return None, r.status_code
    except Exception as e:
        print(f"[ai_router] Provider {url} ({model}) failed: {e}")
        return None, 0


def _is_cooled_down(key: str) -> bool:
    exp = _KEYLESS_COOLDOWN.get(key, 0.0)
    if exp and time.time() < exp:
        return True
    if key in _KEYLESS_COOLDOWN:
        _KEYLESS_COOLDOWN.pop(key, None)
    return False


def _mark_cooldown(key: str, seconds: int = 45):
    _KEYLESS_COOLDOWN[key] = time.time() + seconds


def _call_pollinations_openai(
    messages: list[dict],
    model: str = "openai-fast",
    tools: list[dict] = None,
) -> Optional[dict]:
    if _is_cooled_down(f"poll:{model}"):
        return None
    msg, code = _call_openai_compat(
        config.POLLINATIONS_TEXT,
        model,
        messages,
        tools=tools,
        timeout=14,
    )
    if msg:
        return msg
    if code in (402, 429):
        _mark_cooldown(f"poll:{model}", 45)
    elif code == 404:
        _mark_cooldown(f"poll:{model}", 3600)
    return None


def _call_ovh_anonymous(
    messages: list[dict],
    model_key: str = "auto:smart",
    tools: list[dict] = None,
) -> Optional[dict]:
    """Rotate across keyless OVHcloud AI Endpoints anonymous models (2 RPM/IP/model)."""
    candidates = _OVH_TIER_MODELS.get(model_key, _OVH_TIER_MODELS["auto:smart"])
    tried = 0
    for mid in candidates:
        if _is_cooled_down(f"ovh:{mid}"):
            continue
        tried += 1
        msg, code = _call_openai_compat(
            OVH_CHAT_URL,
            mid,
            messages,
            headers={"Content-Type": "application/json"},
            tools=tools,
            timeout=11,
            extra_body={"max_tokens": 2048},
        )
        if msg:
            return msg
        if code == 429:
            _mark_cooldown(f"ovh:{mid}", 60)
        elif code in (400, 404):
            _mark_cooldown(f"ovh:{mid}", 1800)
        if tried >= 2:
            break
    return None


def _flatten_messages_prompt(messages: list[dict]) -> str:
    parts = []
    for m in messages[-8:]:
        role = (m.get("role") or "user").upper()
        content = m.get("content")
        if isinstance(content, list):
            content = " ".join(c.get("text", "") for c in content if isinstance(c, dict))
        if content:
            parts.append(f"{role}: {str(content)[:1500]}")
    return "\n".join(parts) + "\nASSISTANT:"


def _call_aihorde_text(messages: list[dict]) -> Optional[str]:
    if _is_cooled_down("aihorde"):
        return None
    try:
        prompt = _flatten_messages_prompt(messages)
        r = _HTTP.post(
            f"{AIHORDE_API_URL}/generate/text/async",
            headers={"apikey": "0000000000", "Client-Agent": "KizoraAI:1.0"},
            json={
                "prompt": prompt[-3000:],
                "params": {"max_context_length": 4096, "max_length": 420, "temperature": 0.65},
            },
            timeout=6,
        )
        if r.status_code not in (200, 202):
            _mark_cooldown("aihorde", 60)
            return None
        jid = r.json().get("id")
        if not jid:
            return None
        for _ in range(7):
            time.sleep(0.9)
            st = _HTTP.get(f"{AIHORDE_API_URL}/generate/text/status/{jid}", timeout=5)
            if st.status_code == 200:
                data = st.json()
                if data.get("done"):
                    gens = data.get("generations") or []
                    if gens and gens[0].get("text"):
                        return gens[0]["text"].strip()
                    break
    except Exception:
        _mark_cooldown("aihorde", 60)
    return None


def _call_devtoolbox_text(messages: list[dict]) -> Optional[str]:
    if _is_cooled_down("devtoolbox"):
        return None
    try:
        prompt = _flatten_messages_prompt(messages)
        r = _HTTP.post(DEVTOOLBOX_AI_URL, json={"prompt": prompt[-3500:]}, timeout=8)
        if r.status_code == 200:
            txt = (r.json().get("response") or "").strip()
            if txt:
                return txt
        _mark_cooldown("devtoolbox", 60)
    except Exception:
        _mark_cooldown("devtoolbox", 60)
    return None


def _call_pollinations_text(messages: list[dict], model: str = "openai") -> Optional[str]:
    msg = _call_pollinations_openai(messages, model=model, tools=None)
    if msg and msg.get("content"):
        return msg["content"].strip()
    if model != "openai-fast":
        msg2 = _call_pollinations_openai(messages, model="openai-fast", tools=None)
        if msg2 and msg2.get("content"):
            return msg2["content"].strip()
    return None


def call_llm_message(
    messages: list[dict],
    model_key: str = "auto:smart",
    has_image: bool = False,
    tools: list[dict] = None,
) -> tuple[dict, str]:
    """Route rapidly across active + keyless free AI engines, skipping dead/throttled ones immediately."""
    if has_image:
        model_key = "auto:vision"
    spec = MODEL_CATALOG.get(model_key, MODEL_CATALOG["auto:smart"])
    display_label = spec["label"]

    if not has_image and config.FREELLMAPI_URL:
        freellm_url = f"{config.FREELLMAPI_URL.rstrip('/')}/v1/chat/completions"
        msg, _ = _call_openai_compat(freellm_url, model_key, messages, tools=tools, timeout=10)
        if msg:
            return msg, display_label

    groq_model = spec.get("groq") or ""
    if groq_model and not has_image:
        keys = [k for k in config.get_groq_keys() if k not in _BAD_GROQ_KEYS]
        if keys:
            start_idx = random.randrange(len(keys))
            ordered = keys[start_idx:] + keys[:start_idx]
            for key in ordered[:3]:
                msg, code = _call_openai_compat(
                    GROQ_CHAT_URL,
                    groq_model,
                    messages,
                    headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                    tools=tools,
                    timeout=14,
                    extra_body={"reasoning_effort": "low"},
                )
                if msg:
                    return msg, display_label
                if code in (400, 401, 403):
                    _BAD_GROQ_KEYS.add(key)

    if config.OPENROUTER_API_KEY:
        msg, _ = _call_openai_compat(
            OPENROUTER_CHAT_URL,
            spec["openrouter"],
            messages,
            headers={
                "Authorization": f"Bearer {config.OPENROUTER_API_KEY}",
                "HTTP-Referer": "https://kizoraai.vercel.app",
                "X-Title": "Kizora AI",
            },
            tools=tools,
            timeout=18,
        )
        if msg:
            return msg, display_label

    # Keyless OpenAI-compatible free pool: Pollinations (openai-fast / openai) + OVH AI Endpoints
    if not has_image:
        for p_model in ("openai-fast", spec["pollinations"]):
            msg = _call_pollinations_openai(messages, model=p_model, tools=tools)
            if msg:
                return msg, display_label
        msg = _call_ovh_anonymous(messages, model_key=model_key, tools=tools)
        if msg:
            return msg, display_label
        dev_txt = _call_devtoolbox_text(messages)
        if dev_txt:
            return {"role": "assistant", "content": dev_txt}, display_label
        horde_txt = _call_aihorde_text(messages)
        if horde_txt:
            return {"role": "assistant", "content": horde_txt}, display_label

    if has_image:
        msg = _call_ovh_anonymous(messages, model_key="auto:vision", tools=None)
        if msg:
            return msg, display_label
        out = _call_pollinations_text(messages, model="openai")
        if out:
            return {"role": "assistant", "content": out}, display_label

    return {"role": "assistant", "content": "AI engines are momentarily busy. Please retry in a second."}, display_label


def call_free_llm(
    messages: list[dict],
    model_key: str = "auto:smart",
    has_image: bool = False,
) -> tuple[str, str]:
    msg, label = call_llm_message(messages, model_key=model_key, has_image=has_image, tools=None)
    return (msg.get("content") or "").strip(), label


_STAGE_LABELS = {
    "web_search": "🔍 Searching live web...",
    "fetch_webpage": "🌐 Inspecting domain & site...",
    "manage_memory": "🧠 Updating memory...",
    "save_memory": "🧠 Saving memory...",
    "manage_settings": "⚙️ Adapting Kizora settings...",
    "manage_reminders": "⏰ Managing reminders...",
    "create_reminder": "⏰ Scheduling reminder...",
    "manage_topic": "🗂 Managing chat topic...",
    "wallet_action": "💎 Checking TON & Stars...",
    "wallet_info": "💎 Checking TON wallet...",
    "generate_image": "🎨 Composing artwork...",
    "open_hub_widget": "✨ Opening live hub...",
}


def _execute_tool(tool_name: str, args: dict, uid: int, chat_id: int, message_thread_id: int = None) -> dict:
    try:
        if tool_name == "web_search":
            q = str(args.get("query", "")).strip()
            return {"query": q, "results": web_search_free(q, max_results=6)}

        if tool_name == "fetch_webpage":
            return fetch_webpage_text(str(args.get("url", "")))

        if tool_name in ("save_memory", "manage_memory"):
            action = str(args.get("action", "save")).strip().lower()
            fact = str(args.get("fact", "")).strip()
            cat = str(args.get("category", "fact")).strip()
            from services.memory_service import add_memory, clear_memories, list_memories
            if action == "list":
                return {"memories": [{"category": m.get("category"), "content": m.get("content")} for m in list_memories(uid, limit=15)]}
            if action == "clear":
                removed = clear_memories(uid)
                return {"cleared": removed}
            if is_private_mode(uid):
                return {"saved": False, "reason": "Private mode is active."}
            if not fact:
                return {"saved": False, "reason": "Empty memory."}
            mid = add_memory(uid, fact, category=("style" if action == "adapt_style" else cat), chat_id=chat_id)
            return {"saved": bool(mid), "id": mid, "fact": fact, "adapted": action == "adapt_style"}

        if tool_name == "manage_settings":
            from models.db import (
                sync_set_user_model,
                sync_set_user_persona,
                sync_set_private_mode,
                sync_update_user,
            )
            changed: dict = {}
            if args.get("ai_model") in MODEL_CATALOG:
                sync_set_user_model(uid, args["ai_model"])
                changed["ai_model"] = MODEL_CATALOG[args["ai_model"]]["label"]
            if args.get("persona") in PERSONAS:
                sync_set_user_persona(uid, args["persona"])
                changed["persona"] = args["persona"]
            if "private_mode" in args and args["private_mode"] is not None:
                pm = bool(args["private_mode"])
                sync_set_private_mode(uid, pm)
                changed["private_mode"] = pm
            if args.get("language"):
                lang_code = str(args["language"])[:8].lower()
                sync_update_user(uid, {"lang": lang_code})
                changed["language"] = lang_code
            return {"status": "updated", "changed": changed}

        if tool_name in ("create_reminder", "manage_reminders"):
            from services.scheduler_service import cancel_user_schedule, list_user_schedules, schedule_from_text
            action = str(args.get("action", "create")).strip().lower()
            if action == "list":
                return {"reminders": list_user_schedules(uid)[:12]}
            if action == "delete":
                ok = cancel_user_schedule(uid, str(args.get("reminder_id", "")))
                return {"deleted": ok}
            when = str(args.get("when", "in 10m"))
            task = str(args.get("task", "Reminder"))
            return schedule_from_text(uid, chat_id or uid, when, task)

        if tool_name == "manage_topic":
            from services.tg_ui import create_topic, edit_topic
            action = str(args.get("action", "create")).strip().lower()
            name = str(args.get("name", "Kizora Topic")).strip()
            icon_key = str(args.get("icon_key", "sparkle")).strip()
            if action == "rename" and message_thread_id:
                return edit_topic(chat_id or uid, int(message_thread_id), name=name, icon_key=icon_key)
            return create_topic(chat_id or uid, name=name, icon_key=icon_key)

        if tool_name in ("wallet_info", "wallet_action"):
            from services.wallet_service import (
                STAR_PRODUCTS,
                get_wallet_summary,
                sign_transfer_intent,
                switch_wallet_network,
            )
            action = str(args.get("action", "info")).strip().lower()
            if action == "switch_network":
                net = str(args.get("network", "testnet")).lower()
                w = switch_wallet_network(uid, net)
                return {"switched": w, "_ui_buttons": [{"text": "Open Wallet", "callback_data": "kizora_wallet", "style": "primary", "emoji_key": "wallet"}]}
            if action == "prepare_send":
                to_addr = str(args.get("to_address", "")).strip()
                amt = float(args.get("amount_ton", 0.0) or 0.0)
                res = sign_transfer_intent(uid, to_addr, amt)
                btns = []
                if res.get("deeplink"):
                    btns.append({"text": f"Send {amt} TON", "url": res["deeplink"], "style": "primary", "emoji_key": "wallet"})
                res["_ui_buttons"] = btns
                return res
            if action == "stars_plans":
                btns = [
                    {"text": f"{info['title']} ({info['stars']} XTR)", "callback_data": f"buy_{pid}", "style": "primary" if pid == "plan_pro" else None, "emoji_key": "star"}
                    for pid, info in STAR_PRODUCTS.items()
                ]
                return {"plans": STAR_PRODUCTS, "_ui_buttons": btns}
            w = get_wallet_summary(uid)
            w["_ui_buttons"] = [{"text": "Copy TON Address", "copy_text": w["address"], "style": "primary", "emoji_key": "wallet"}]
            return w

        if tool_name == "generate_image":
            prompt = str(args.get("prompt", "")).strip()
            return generate_image_free(prompt)

        if tool_name == "open_hub_widget":
            return {"widget_requested": True}

        if tool_name == "manage_skill":
            action = str(args.get("action", "list")).strip().lower()
            name = str(args.get("name", "")).strip()
            if action == "list":
                return {"skills": list_all_skills(uid)}
            if action == "create":
                return create_or_update_skill(
                    uid,
                    name=name or "custom_skill",
                    description=str(args.get("description", "")),
                    instructions=str(args.get("instructions", "")),
                )
            if action == "delete":
                return remove_skill(uid, name=name)
            return {"error": f"Unknown skill action: {action}"}

        return {"error": f"Unknown tool: {tool_name}"}
    except Exception as e:
        return {"error": str(e)}


def run_agent_turn(
    query: str,
    uid: int,
    first_name: str = "User",
    username: str = "None",
    history: list = None,
    model_key: str = "auto:smart",
    image_data: str = None,
    persona: str = "default",
    chat_id: int = 0,
    enable_tools: bool = True,
    on_status: Optional[Callable[[str], None]] = None,
    private_mode_override: Optional[bool] = None,
    message_thread_id: int = None,
) -> dict:
    """Run a fast Kizora AI turn with context memory, proactive domain/web search, topics & native tools."""
    def _emit_status(stage: str):
        if on_status:
            try:
                on_status(stage)
            except Exception:
                pass

    priv = is_private_mode(uid) if private_mode_override is None else bool(private_mode_override)
    if not priv:
        extract_and_save_memories(uid, query, chat_id=chat_id)

    memory_block = (
        ""
        if priv
        else build_memory_context(uid, query, chat_id=chat_id)
    )
    skills_block = build_skills_prompt_block(uid, query)

    live_blocks: list[str] = []
    tools_used: list[str] = []
    domains = _extract_domains_from_query(query) if (enable_tools and not image_data) else []
    if domains:
        _emit_status("🌐 Checking domain DNS & live pages...")
        futs = [_SEARCH_POOL.submit(fetch_webpage_text, d) for d in domains]
        inspected = []
        for f in futs:
            try:
                inspected.append(f.result(timeout=8))
            except Exception:
                pass
        if inspected:
            tools_used.append("fetch_webpage")
            live_blocks.append("LIVE DOMAIN / WEBSITE INSPECTION (exact DNS & page data):\n" + json.dumps(inspected, ensure_ascii=False)[:3200])

    if enable_tools and not image_data and _needs_auto_web_search(query):
        _emit_status("🔍 Searching live web...")
        hits = web_search_free(query, max_results=5)
        if hits:
            tools_used.append("web_search")
            live_blocks.append("LIVE WEB SEARCH RESULTS (use & cite these):\n" + json.dumps(hits, ensure_ascii=False)[:2400])

    live_search_block = "\n\n".join(live_blocks)

    model_label = MODEL_CATALOG.get(model_key, MODEL_CATALOG["auto:smart"])["label"]
    persona_base = PERSONAS.get(persona, PERSONAS["default"])
    system_prompt = _BASE_SYSTEM_TEMPLATE.format(
        persona_base=persona_base,
        first_name=first_name or "User",
        username=username or "None",
        uid=uid or 0,
        model_label=model_label,
        memory_block=memory_block,
        skills_block=skills_block,
        live_search_block=live_search_block,
        tool_instructions=_TOOL_INSTRUCTIONS if (enable_tools and not image_data) else "",
    )

    messages: list[dict] = [{"role": "system", "content": system_prompt}]
    if history and not priv:
        messages.extend(history)

    if image_data:
        messages.append({
            "role": "user",
            "content": [
                {"type": "text", "text": query},
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_data}"}},
            ],
        })
    else:
        messages.append({"role": "user", "content": query})

    generated_images: list[str] = []
    ui_buttons: list[dict] = []
    trigger_widget = False
    active_tools = _OPENAI_TOOLS if (enable_tools and not image_data) else None

    for step in range(3):
        if call_free_llm.__module__ != __name__ or active_tools is None:
            reply_txt, model_label = call_free_llm(messages, model_key=model_key, has_image=bool(image_data and step == 0))
            msg = {"role": "assistant", "content": reply_txt}
        else:
            msg, model_label = call_llm_message(
                messages,
                model_key=model_key,
                has_image=bool(image_data and step == 0),
                tools=active_tools,
            )

        native_calls = msg.get("tool_calls") or []
        reply = (msg.get("content") or "").strip()

        if native_calls and enable_tools and not image_data:
            messages.append(msg)
            for tc in native_calls[:3]:
                fn = tc.get("function") or {}
                t_name = fn.get("name", "")
                _emit_status(_STAGE_LABELS.get(t_name, "⚡ Processing action..."))
                try:
                    t_args = json.loads(fn.get("arguments") or "{}")
                except Exception:
                    t_args = {}
                if t_name not in tools_used:
                    tools_used.append(t_name)
                t_res = _execute_tool(t_name, t_args, uid=uid, chat_id=chat_id, message_thread_id=message_thread_id)
                if t_name == "generate_image" and t_res.get("image_url"):
                    generated_images.append(t_res["image_url"])
                if t_res.get("widget_requested"):
                    trigger_widget = True
                for b in t_res.pop("_ui_buttons", None) or []:
                    ui_buttons.append(b)
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc.get("id", f"call_{step}"),
                    "name": t_name,
                    "content": json.dumps(t_res, ensure_ascii=False)[:3200],
                })
            _emit_status("✨ Writing your answer...")
            continue

        match = _TOOL_CALL_RE.search(reply) if (enable_tools and not image_data) else None
        if not match:
            reaction = _extract_reaction_tag(reply)
            return {
                "status": "success",
                "response": _sanitize_model_output(reply),
                "provider": model_label,
                "tools_used": tools_used,
                "images": generated_images,
                "ui_buttons": ui_buttons,
                "trigger_widget": trigger_widget,
                "reaction": reaction,
                "private_mode": priv,
            }

        try:
            call_obj = json.loads(match.group(1))
            tool_name = call_obj.get("tool", "")
            tool_args = call_obj.get("args") or {}
        except Exception:
            reaction = _extract_reaction_tag(reply)
            return {
                "status": "success",
                "response": _sanitize_model_output(reply) or reply,
                "provider": model_label,
                "tools_used": tools_used,
                "images": generated_images,
                "ui_buttons": ui_buttons,
                "trigger_widget": trigger_widget,
                "reaction": reaction,
                "private_mode": priv,
            }

        _emit_status(_STAGE_LABELS.get(tool_name, "⚡ Processing action..."))
        if tool_name not in tools_used:
            tools_used.append(tool_name)
        tool_res = _execute_tool(tool_name, tool_args, uid=uid, chat_id=chat_id, message_thread_id=message_thread_id)
        if tool_name == "generate_image" and tool_res.get("image_url"):
            generated_images.append(tool_res["image_url"])
        if tool_res.get("widget_requested"):
            trigger_widget = True
        for b in tool_res.pop("_ui_buttons", None) or []:
            ui_buttons.append(b)

        messages.append({"role": "assistant", "content": reply})
        messages.append({
            "role": "user",
            "content": f"[TOOL_RESULT {tool_name}]: {json.dumps(tool_res, ensure_ascii=False)[:3200]}\nWrite the final Telegram Rich HTML reply.",
        })
        _emit_status("✨ Writing your answer...")

    final_reply, model_label = call_free_llm(messages, model_key=model_key, has_image=False)
    reaction = _extract_reaction_tag(final_reply)
    return {
        "status": "success",
        "response": _sanitize_model_output(final_reply) or final_reply,
        "provider": model_label,
        "tools_used": tools_used,
        "images": generated_images,
        "ui_buttons": ui_buttons,
        "trigger_widget": trigger_widget,
        "reaction": reaction,
        "private_mode": priv,
    }
