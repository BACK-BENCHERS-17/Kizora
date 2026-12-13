"""Kizora AI Router: ultra-fast flagship models, parallel live web search, URL reader, and native tool calling."""

import json
import random
import re
import urllib.parse
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Optional

import httpx
from bs4 import BeautifulSoup

import config
from services.memory_service import build_memory_context, extract_and_save_memories, is_private_mode

GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
OPENROUTER_CHAT_URL = "https://openrouter.ai/api/v1/chat/completions"

_HTTP = httpx.Client(
    timeout=18.0,
    follow_redirects=True,
    limits=httpx.Limits(max_connections=40, max_keepalive_connections=20),
)

_SEARCH_POOL = ThreadPoolExecutor(max_workers=6)
_BAD_GROQ_KEYS: set[str] = set()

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
        "You are Kizora AI, a sharp, iOS-sleek personal AI assistant inside Telegram. "
        "You answer clearly, search the live web accurately, read links, manage memory, schedule reminders, "
        "connect apps via secure Auth Links, generate images, and check TON wallets."
    ),
    "sarcastic": "You are Kizora AI with a witty, sarcastic edge while remaining accurate and helpful.",
    "anime": "You are Kizora AI, a lively anime-style assistant ('Nya~', 'Senpai') who still executes tasks accurately.",
    "professional": "You are Kizora AI, an executive assistant focused on crisp clarity and action.",
    "toxic": "You are Kizora AI, a playful savage roaster AI who still gives helpful answers safely.",
}

_BASE_SYSTEM_TEMPLATE = """{persona_base}
User: {first_name} (@{username}, ID: {uid}).
Private Mode: {private_state}.

{memory_block}

{live_search_block}

{tool_instructions}

OUTPUT FORMAT (Telegram Rich HTML):
- Reply ONLY in clean Telegram Rich HTML.
- Supported tags: <h3>, <b>, <i>, <u>, <s>, <code>, <pre><code class="language-...">, <p>, <ul><li>, <ol><li>, <blockquote expandable>, <details><summary>, <table><tr><th><td>, <a href="URL">, <footer>.
- NEVER use Markdown (**, ##, ```).
- Cite live web sources using clean <a href="URL">source</a> links."""

_TOOL_INSTRUCTIONS = """TOOLS (call natively when needed):
- web_search(query): Live web & news search
- fetch_webpage(url): Read and summarize any webpage URL
- save_memory(fact, category): Save a persistent user preference or fact
- create_reminder(when, task): Schedule a reminder or daily briefing
- generate_image(prompt): Create an AI image
- wallet_info(): Check TON wallet address and balance
- app_action(provider, action, params): Run GitHub / Notion / Gmail / Calendar / Webhook actions"""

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
            "description": "Read the content of a specific webpage URL.",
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
            "name": "save_memory",
            "description": "Save a persistent preference or fact to memory.",
            "parameters": {
                "type": "object",
                "properties": {
                    "fact": {"type": "string"},
                    "category": {"type": "string", "enum": ["preference", "profile", "task", "fact"]},
                },
                "required": ["fact"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_reminder",
            "description": "Schedule a reminder or daily briefing.",
            "parameters": {
                "type": "object",
                "properties": {
                    "when": {"type": "string", "description": "'in 15m', 'tomorrow 09:00', or 'daily 08:30'"},
                    "task": {"type": "string"},
                },
                "required": ["when", "task"],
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
            "name": "wallet_info",
            "description": "Check the user's TON wallet address and live balance.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "app_action",
            "description": "Execute an action on a connected app (github, notion, gmail, calendar, webhook).",
            "parameters": {
                "type": "object",
                "properties": {
                    "provider": {"type": "string"},
                    "action": {"type": "string"},
                    "params": {"type": "object"},
                },
                "required": ["provider", "action"],
            },
        },
    },
]

_TOOL_CALL_RE = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.S)
_LIVE_QUERY_RE = re.compile(
    r"\b(latest|today|tonight|news|price|weather|forecast|score|current|now|2026|2027|trending|search|google|update|stock|btc|ton|eth|gold)\b",
    re.I,
)


def _needs_auto_web_search(query: str) -> bool:
    q = (query or "").strip()
    return len(q) >= 4 and bool(_LIVE_QUERY_RE.search(q))


def web_search_free(query: str, max_results: int = 6) -> list[dict]:
    """Parallel multi-source live web search (Google News RSS + DuckDuckGo Lite + DDG IA + Wikipedia)."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
        "Accept-Language": "en-US,en;q=0.9",
    }

    def _ddg_lite():
        out = []
        try:
            r = _HTTP.post("https://lite.duckduckgo.com/lite/", data={"q": query}, headers=headers, timeout=5)
            if r.status_code == 200 and "result-link" in r.text:
                soup = BeautifulSoup(r.text, "html.parser")
                links = soup.select("a.result-link")
                snips = soup.select("td.result-snippet")
                for idx, a in enumerate(links[:max_results]):
                    out.append({
                        "title": a.get_text(" ", strip=True)[:140],
                        "url": (a.get("href") or "").strip(),
                        "snippet": snips[idx].get_text(" ", strip=True)[:350] if idx < len(snips) else "",
                    })
        except Exception:
            pass
        return out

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
        _SEARCH_POOL.submit(_ddg_lite),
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


def fetch_webpage_text(url: str) -> dict:
    url = (url or "").strip()
    if not url.startswith(("http://", "https://")):
        return {"error": "Valid http/https URL required"}
    headers = {"User-Agent": "Mozilla/5.0 KizoraAI/2.0"}
    try:
        r = _HTTP.get(f"https://r.jina.ai/{url}", headers=headers, timeout=10)
        if r.status_code == 200 and r.text.strip():
            return {"url": url, "content": r.text.strip()[:4000]}
    except Exception:
        pass
    try:
        r2 = _HTTP.get(url, headers=headers, timeout=8)
        soup = BeautifulSoup(r2.text, "html.parser")
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()
        txt = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))
        return {"url": url, "content": txt[:4000]}
    except Exception as e:
        return {"error": str(e)}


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


def _call_pollinations_text(messages: list[dict], model: str = "openai") -> Optional[str]:
    try:
        r = _HTTP.post(
            config.POLLINATIONS_TEXT,
            json={"model": model, "messages": messages},
            timeout=18,
        )
        if r.status_code == 200:
            ct = r.headers.get("content-type", "")
            if "application/json" in ct:
                data = r.json()
                choices = data.get("choices") or []
                if choices:
                    return (choices[0].get("message", {}).get("content") or "").strip() or None
            txt = r.text.strip()
            if txt:
                return txt
    except Exception as e:
        print(f"[ai_router] Pollinations text failed: {e}")
    return None


def call_llm_message(
    messages: list[dict],
    model_key: str = "auto:smart",
    has_image: bool = False,
    tools: list[dict] = None,
) -> tuple[dict, str]:
    """Route rapidly across active AI engines, skipping dead keys immediately."""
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

    if not has_image:
        out = _call_pollinations_text(messages, model=spec["pollinations"])
        if out:
            return {"role": "assistant", "content": out}, display_label

    # For vision when no OpenRouter key is configured, try Pollinations vision directly
    if has_image:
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


def _execute_tool(tool_name: str, args: dict, uid: int, chat_id: int) -> dict:
    try:
        if tool_name == "web_search":
            q = str(args.get("query", "")).strip()
            return {"query": q, "results": web_search_free(q, max_results=6)}

        if tool_name == "fetch_webpage":
            return fetch_webpage_text(str(args.get("url", "")))

        if tool_name == "save_memory":
            fact = str(args.get("fact", "")).strip()
            cat = str(args.get("category", "fact")).strip()
            if is_private_mode(uid):
                return {"saved": False, "reason": "Private mode is active."}
            from services.memory_service import add_memory
            mid = add_memory(uid, fact, category=cat, chat_id=chat_id)
            return {"saved": bool(mid), "id": mid, "fact": fact}

        if tool_name == "create_reminder":
            from services.scheduler_service import schedule_from_text
            when = str(args.get("when", "in 10m"))
            task = str(args.get("task", "Reminder"))
            return schedule_from_text(uid, chat_id or uid, when, task)

        if tool_name == "generate_image":
            prompt = str(args.get("prompt", "")).strip()
            return generate_image_free(prompt)

        if tool_name == "wallet_info":
            from services.wallet_service import get_wallet_summary
            return get_wallet_summary(uid)

        if tool_name == "app_action":
            from services.integrations import execute_app_action
            return execute_app_action(
                uid,
                str(args.get("provider", "")),
                str(args.get("action", "")),
                args.get("params") or {},
            )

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
) -> dict:
    """Run a fast Kizora AI turn with context memory, proactive live web search, and native tools."""
    priv = is_private_mode(uid) if private_mode_override is None else bool(private_mode_override)
    if not priv:
        extract_and_save_memories(uid, query, chat_id=chat_id)

    memory_block = (
        "[PRIVATE MODE ACTIVE: Zero retention]"
        if priv
        else build_memory_context(uid, query, chat_id=chat_id)
    )

    live_search_block = ""
    tools_used: list[str] = []
    if enable_tools and not image_data and _needs_auto_web_search(query):
        hits = web_search_free(query, max_results=5)
        if hits:
            tools_used.append("web_search")
            live_search_block = "LIVE WEB SEARCH RESULTS (use & cite these):\n" + json.dumps(hits, ensure_ascii=False)[:2800]

    persona_base = PERSONAS.get(persona, PERSONAS["default"])
    system_prompt = _BASE_SYSTEM_TEMPLATE.format(
        persona_base=persona_base,
        first_name=first_name or "User",
        username=username or "None",
        uid=uid or 0,
        private_state="ON" if priv else "OFF",
        memory_block=memory_block,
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

    generated_images = []
    model_label = MODEL_CATALOG.get(model_key, MODEL_CATALOG["auto:smart"])["label"]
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
                try:
                    t_args = json.loads(fn.get("arguments") or "{}")
                except Exception:
                    t_args = {}
                if t_name not in tools_used:
                    tools_used.append(t_name)
                t_res = _execute_tool(t_name, t_args, uid=uid, chat_id=chat_id)
                if t_name == "generate_image" and t_res.get("image_url"):
                    generated_images.append(t_res["image_url"])
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc.get("id", f"call_{step}"),
                    "name": t_name,
                    "content": json.dumps(t_res, ensure_ascii=False)[:3200],
                })
            continue

        match = _TOOL_CALL_RE.search(reply) if (enable_tools and not image_data) else None
        if not match:
            return {
                "status": "success",
                "response": reply,
                "provider": model_label,
                "tools_used": tools_used,
                "images": generated_images,
                "private_mode": priv,
            }

        try:
            call_obj = json.loads(match.group(1))
            tool_name = call_obj.get("tool", "")
            tool_args = call_obj.get("args") or {}
        except Exception:
            return {
                "status": "success",
                "response": _TOOL_CALL_RE.sub("", reply).strip() or reply,
                "provider": model_label,
                "tools_used": tools_used,
                "images": generated_images,
                "private_mode": priv,
            }

        if tool_name not in tools_used:
            tools_used.append(tool_name)
        tool_res = _execute_tool(tool_name, tool_args, uid=uid, chat_id=chat_id)
        if tool_name == "generate_image" and tool_res.get("image_url"):
            generated_images.append(tool_res["image_url"])

        messages.append({"role": "assistant", "content": reply})
        messages.append({
            "role": "user",
            "content": f"[TOOL_RESULT {tool_name}]: {json.dumps(tool_res, ensure_ascii=False)[:3200]}\nWrite the final Telegram Rich HTML reply.",
        })

    final_reply, model_label = call_free_llm(messages, model_key=model_key, has_image=False)
    return {
        "status": "success",
        "response": _TOOL_CALL_RE.sub("", final_reply).strip() or final_reply,
        "provider": model_label,
        "tools_used": tools_used,
        "images": generated_images,
        "private_mode": priv,
    }
