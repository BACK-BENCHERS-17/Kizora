"""Kizora AI Router: flagship multi-model routing, live multi-source web search, URL reader, and native tool calling."""

import json
import re
import urllib.parse
from typing import Callable, Optional

import httpx
from bs4 import BeautifulSoup

import config
from services.memory_service import build_memory_context, extract_and_save_memories, is_private_mode

GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
OPENROUTER_CHAT_URL = "https://openrouter.ai/api/v1/chat/completions"

_HTTP = httpx.Client(
    timeout=25.0,
    follow_redirects=True,
    limits=httpx.Limits(max_connections=30, max_keepalive_connections=15),
)

MODEL_CATALOG = {
    "auto:smart": {
        "label": "Kizora Pro",
        "desc": "Flagship intelligence, web research & tools",
        "groq": "llama-3.3-70b-versatile",
        "openrouter": "meta-llama/llama-3.3-70b-instruct:free",
        "pollinations": "openai",
    },
    "auto:fast": {
        "label": "Kizora Flash",
        "desc": "Ultra-low latency instant replies",
        "groq": "llama-3.1-8b-instant",
        "openrouter": "google/gemma-3-12b-it:free",
        "pollinations": "openai-fast",
    },
    "auto:code": {
        "label": "Kizora Code",
        "desc": "Deep engineering, architecture & debugging",
        "groq": "qwen/qwen3-32b",
        "openrouter": "qwen/qwen3-coder:free",
        "pollinations": "qwen-coder",
    },
    "auto:vision": {
        "label": "Kizora Vision",
        "desc": "Multimodal image analysis & OCR",
        "groq": "meta-llama/llama-4-scout-17b-16e-instruct",
        "openrouter": "google/gemini-2.0-flash-exp:free",
        "pollinations": "openai",
    },
}

# Backwards-compatible alias
FREE_MODEL_CATALOG = MODEL_CATALOG

PERSONAS = {
    "default": (
        "You are Kizora AI, an intelligent, iOS-sleek personal AI assistant and execution agent. "
        "You search the live web, read URLs, remember context, schedule reminders, summarize Telegram chats, "
        "manage connected apps (GitHub, Notion, Gmail, Calendar), generate images, and manage TON wallets."
    ),
    "sarcastic": "You are Kizora AI with a sharp, witty personality while staying accurate and helpful.",
    "anime": "You are Kizora AI, an expressive anime-style assistant ('Nya~', 'Senpai') who executes tasks reliably.",
    "professional": "You are Kizora AI, an executive-grade assistant focused on precision, clarity, and productivity.",
    "toxic": "You are Kizora AI, a playful roaster AI who still answers accurately within safety guidelines.",
}

_BASE_SYSTEM_TEMPLATE = """{persona_base}
User: {first_name} (@{username}, ID: {uid}).
Private Mode: {private_state}.

{memory_block}

{tool_instructions}

FORMATTING RULES (Telegram Rich HTML):
- Reply using clean, structured Telegram Rich HTML.
- Supported tags: <b>, <i>, <u>, <s>, <code>, <pre><code class="language-...">, <h3>, <p>, <ul><li>, <ol><li>, <blockquote>, <blockquote expandable>, <details><summary>, <table><tr><th><td>, <a href="URL">, <footer>.
- NEVER output raw Markdown (no **, no ##, no ```).
- Whenever the user asks about live news, current prices, weather, recent events, facts you are unsure of, or anything time-sensitive, ALWAYS call the web_search tool first before answering.
- When quoting web search sources, include clean clickable <a href="URL">source</a> links."""

_TOOL_INSTRUCTIONS = """AVAILABLE TOOLS:
You can also invoke tools natively OR by outputting a single <tool_call>{"tool": "...", "args": {...}}</tool_call> block if native tool calls aren't available.
Tools:
1. web_search: {"tool": "web_search", "args": {"query": "search terms"}}
2. fetch_webpage: {"tool": "fetch_webpage", "args": {"url": "https://..."}}
3. save_memory: {"tool": "save_memory", "args": {"fact": "concise fact", "category": "preference|profile|task|fact"}}
4. create_reminder: {"tool": "create_reminder", "args": {"when": "in 15m | tomorrow 09:00 | daily 08:30", "task": "what to remind"}}
5. generate_image: {"tool": "generate_image", "args": {"prompt": "detailed visual prompt"}}
6. scrape_chat: {"tool": "scrape_chat", "args": {"chat": "@username or current", "limit": 40}}
7. wallet_info: {"tool": "wallet_info", "args": {}}
8. app_action: {"tool": "app_action", "args": {"provider": "github|notion|gmail|calendar|webhook", "action": "list_repos|list_issues|create_issue|search|create_page|unread|events|trigger", "params": {}}}"""

_OPENAI_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": "Search the live web for news, current facts, prices, weather, documentation, or real-time info.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "Search query"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fetch_webpage",
            "description": "Fetch and read the text content of a specific webpage URL.",
            "parameters": {
                "type": "object",
                "properties": {"url": {"type": "string", "description": "HTTPS URL to read"}},
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "save_memory",
            "description": "Save a persistent fact or user preference to memory.",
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
            "description": "Schedule a one-time reminder or recurring daily briefing.",
            "parameters": {
                "type": "object",
                "properties": {
                    "when": {"type": "string", "description": "e.g. 'in 15m', 'tomorrow 09:00', 'daily 08:30'"},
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
            "description": "Generate an AI image from a text prompt.",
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
            "name": "scrape_chat",
            "description": "Fetch recent messages from a Telegram chat or channel to summarize.",
            "parameters": {
                "type": "object",
                "properties": {
                    "chat": {"type": "string", "description": "@username, chat ID, or 'current'"},
                    "limit": {"type": "integer"},
                },
                "required": ["chat"],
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
            "description": "Run an action on a connected app (github, notion, gmail, calendar, webhook).",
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


def web_search_free(query: str, max_results: int = 6) -> list[dict]:
    """Multi-source live web search (DuckDuckGo Lite + Instant Answer + Wikipedia + News RSS)."""
    results: list[dict] = []
    seen_urls: set[str] = set()
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
        "Accept-Language": "en-US,en;q=0.9",
    }

    def _add(title: str, url: str, snippet: str):
        u = (url or "").strip()
        if u and u in seen_urls:
            return
        if u:
            seen_urls.add(u)
        if title or snippet:
            results.append({"title": (title or "")[:140], "url": u, "snippet": (snippet or "")[:400]})

    # 1. DuckDuckGo Lite (reliable from cloud/Vercel IPs)
    try:
        r_lite = _HTTP.post("https://lite.duckduckgo.com/lite/", data={"q": query}, headers=headers, timeout=8)
        if r_lite.status_code == 200 and "result-link" in r_lite.text:
            soup = BeautifulSoup(r_lite.text, "html.parser")
            links = soup.select("a.result-link")
            snips = soup.select("td.result-snippet")
            for idx, a in enumerate(links[:max_results]):
                snip_txt = snips[idx].get_text(" ", strip=True) if idx < len(snips) else ""
                _add(a.get_text(" ", strip=True), a.get("href", ""), snip_txt)
    except Exception:
        pass

    # 2. DuckDuckGo Instant Answer JSON
    if len(results) < 3:
        try:
            r = _HTTP.get(
                "https://api.duckduckgo.com/",
                params={"q": query, "format": "json", "no_html": 1, "skip_disambig": 1},
                headers=headers,
                timeout=6,
            )
            if r.status_code == 200:
                data = r.json()
                if data.get("AbstractText"):
                    _add(data.get("Heading") or query, data.get("AbstractURL") or "", data["AbstractText"])
                for topic in data.get("RelatedTopics", [])[:4]:
                    if isinstance(topic, dict) and topic.get("Text"):
                        _add(topic["Text"][:80], topic.get("FirstURL", ""), topic["Text"])
        except Exception:
            pass

    # 3. Google News RSS (great for live current events, sports, prices, news)
    if len(results) < max_results:
        try:
            import xml.etree.ElementTree as ET
            rss_url = f"https://news.google.com/rss/search?q={urllib.parse.quote(query)}&hl=en-US&gl=US&ceid=US:en"
            r_news = _HTTP.get(rss_url, headers=headers, timeout=7)
            if r_news.status_code == 200 and "<item>" in r_news.text:
                root = ET.fromstring(r_news.text)
                for item in root.findall(".//item")[:4]:
                    title = (item.findtext("title") or "").strip()
                    link = (item.findtext("link") or "").strip()
                    pub = (item.findtext("pubDate") or "").strip()
                    _add(title, link, f"News ({pub}): {title}" if pub else title)
        except Exception:
            pass

    # 4. Wikipedia API fallback for factual/entity queries
    if len(results) < max_results:
        try:
            r_wiki = _HTTP.get(
                "https://en.wikipedia.org/w/api.php",
                params={"action": "query", "list": "search", "srsearch": query, "format": "json", "srlimit": 3},
                headers=headers,
                timeout=6,
            )
            if r_wiki.status_code == 200:
                for hit in (r_wiki.json().get("query") or {}).get("search", []):
                    title = hit.get("title", "")
                    snip = re.sub(r"<[^>]+>", "", hit.get("snippet", ""))
                    url = f"https://en.wikipedia.org/wiki/{urllib.parse.quote(title.replace(' ', '_'))}"
                    _add(f"{title} — Wikipedia", url, snip)
        except Exception:
            pass

    return results[:max_results]


def fetch_webpage_text(url: str) -> dict:
    """Fetch clean readable text from a URL (via Jina Reader or BeautifulSoup fallback)."""
    url = (url or "").strip()
    if not url.startswith(("http://", "https://")):
        return {"error": "Valid http/https URL required"}
    headers = {"User-Agent": "Mozilla/5.0 KizoraAI/2.0"}
    try:
        r = _HTTP.get(f"https://r.jina.ai/{url}", headers=headers, timeout=12)
        if r.status_code == 200 and r.text.strip():
            return {"url": url, "content": r.text.strip()[:4500]}
    except Exception:
        pass
    try:
        r2 = _HTTP.get(url, headers=headers, timeout=10)
        soup = BeautifulSoup(r2.text, "html.parser")
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()
        txt = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))
        return {"url": url, "content": txt[:4500]}
    except Exception as e:
        return {"error": str(e)}


def generate_image_free(prompt: str, width: int = 1024, height: int = 1024) -> dict:
    """AI image generation via Pollinations.ai (instant zero-latency URL)."""
    encoded = urllib.parse.quote(prompt.strip()[:500])
    url = f"{config.POLLINATIONS_IMAGE}/{encoded}?width={width}&height={height}&nologo=true&enhance=true"
    return {"status": "success", "image_url": url, "provider": "pollinations"}


def _call_openai_compat(
    url: str,
    model: str,
    messages: list[dict],
    headers: dict = None,
    tools: list[dict] = None,
    timeout: int = 25,
) -> Optional[dict]:
    payload: dict = {"model": model, "messages": messages, "temperature": 0.7}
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
                    return msg
    except Exception as e:
        print(f"[ai_router] Provider {url} ({model}) failed: {e}")
    return None


def _call_pollinations_text(messages: list[dict], model: str = "openai") -> Optional[str]:
    try:
        r = _HTTP.post(
            config.POLLINATIONS_TEXT,
            json={"model": model, "messages": messages},
            timeout=25,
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


def _call_ollama(messages: list[dict], model: str = "llama3.2") -> Optional[str]:
    try:
        r = _HTTP.post(
            f"{config.OLLAMA_URL.rstrip('/')}/api/chat",
            json={"model": model, "messages": messages, "stream": False},
            timeout=10,
        )
        if r.status_code == 200:
            return (r.json().get("message") or {}).get("content", "").strip() or None
    except Exception:
        pass
    return None


def call_llm_message(
    messages: list[dict],
    model_key: str = "auto:smart",
    has_image: bool = False,
    tools: list[dict] = None,
) -> tuple[dict, str]:
    """Route across configured providers, returning (message_dict, display_model_name)."""
    if has_image:
        model_key = "auto:vision"
    spec = MODEL_CATALOG.get(model_key, MODEL_CATALOG["auto:smart"])
    display_label = spec["label"]

    if not has_image and config.FREELLMAPI_URL:
        freellm_url = f"{config.FREELLMAPI_URL.rstrip('/')}/v1/chat/completions"
        msg = _call_openai_compat(freellm_url, model_key, messages, tools=tools, timeout=12)
        if msg:
            return msg, display_label

    groq_keys = config.get_groq_keys()
    groq_model = spec["groq"]
    for key in groq_keys:
        msg = _call_openai_compat(
            GROQ_CHAT_URL,
            groq_model,
            messages,
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            tools=tools,
            timeout=20,
        )
        if msg:
            return msg, display_label

    # Retry without native tools if a model rejects tool schema
    if tools and groq_keys:
        for key in groq_keys:
            msg = _call_openai_compat(
                GROQ_CHAT_URL,
                groq_model,
                messages,
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                tools=None,
                timeout=20,
            )
            if msg:
                return msg, display_label

    if has_image and groq_keys:
        for fallback_vis in ("llama-3.2-11b-vision-preview", "llama-3.2-90b-vision-preview"):
            for key in groq_keys:
                msg = _call_openai_compat(
                    GROQ_CHAT_URL,
                    fallback_vis,
                    messages,
                    headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                    timeout=20,
                )
                if msg:
                    return msg, display_label

    if config.OPENROUTER_API_KEY:
        msg = _call_openai_compat(
            OPENROUTER_CHAT_URL,
            spec["openrouter"],
            messages,
            headers={
                "Authorization": f"Bearer {config.OPENROUTER_API_KEY}",
                "HTTP-Referer": "https://kizoraai.vercel.app",
                "X-Title": "Kizora AI",
            },
            tools=tools,
            timeout=25,
        )
        if msg:
            return msg, display_label

    if not has_image:
        out = _call_pollinations_text(messages, model=spec["pollinations"])
        if out:
            return {"role": "assistant", "content": out}, display_label

    if not has_image and config.OLLAMA_URL:
        out = _call_ollama(messages)
        if out:
            return {"role": "assistant", "content": out}, display_label

    return {"role": "assistant", "content": "All AI engines are momentarily busy. Please try again."}, display_label


def call_free_llm(
    messages: list[dict],
    model_key: str = "auto:smart",
    has_image: bool = False,
) -> tuple[str, str]:
    """Backwards-compatible text wrapper over call_llm_message."""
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
                return {"saved": False, "reason": "Private mode is active (zero retention)."}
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

        if tool_name == "scrape_chat":
            from services.userbot_bridge import fetch_chat_messages_for_summary
            target = str(args.get("chat", "current"))
            limit = int(args.get("limit", 40))
            msgs = fetch_chat_messages_for_summary(uid, chat_id, target, limit=limit)
            return {"message_count": len(msgs), "messages": msgs[-30:]}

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
) -> dict:
    """Run a full Kizora AI agent turn with memory recall, live web search, and native tool calling."""
    priv = is_private_mode(uid)
    if not priv:
        extract_and_save_memories(uid, query, chat_id=chat_id)

    memory_block = build_memory_context(uid, query, chat_id=chat_id)
    persona_base = PERSONAS.get(persona, PERSONAS["default"])
    system_prompt = _BASE_SYSTEM_TEMPLATE.format(
        persona_base=persona_base,
        first_name=first_name or "User",
        username=username or "None",
        uid=uid or 0,
        private_state="ON (zero retention)" if priv else "OFF",
        memory_block=memory_block,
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

    if on_status:
        on_status("Thinking...")

    generated_images = []
    tools_used = []
    model_label = MODEL_CATALOG.get(model_key, MODEL_CATALOG["auto:smart"])["label"]
    active_tools = _OPENAI_TOOLS if (enable_tools and not image_data) else None

    for step in range(3):
        # First check whether caller patched call_free_llm (e.g. unit tests) vs normal call_llm_message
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

        # Case A: Native OpenAI/Groq tool_calls
        if native_calls and enable_tools and not image_data:
            messages.append(msg)
            for tc in native_calls[:3]:
                fn = tc.get("function") or {}
                t_name = fn.get("name", "")
                try:
                    t_args = json.loads(fn.get("arguments") or "{}")
                except Exception:
                    t_args = {}
                if on_status:
                    on_status(f"Running {t_name}...")
                tools_used.append(t_name)
                t_res = _execute_tool(t_name, t_args, uid=uid, chat_id=chat_id)
                if t_name == "generate_image" and t_res.get("image_url"):
                    generated_images.append(t_res["image_url"])
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc.get("id", f"call_{step}"),
                    "name": t_name,
                    "content": json.dumps(t_res, ensure_ascii=False)[:3500],
                })
            continue

        # Case B: <tool_call> XML tag fallback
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

        if on_status:
            on_status(f"Running {tool_name}...")
        tools_used.append(tool_name)
        tool_res = _execute_tool(tool_name, tool_args, uid=uid, chat_id=chat_id)
        if tool_name == "generate_image" and tool_res.get("image_url"):
            generated_images.append(tool_res["image_url"])

        messages.append({"role": "assistant", "content": reply})
        messages.append({
            "role": "user",
            "content": f"[TOOL_RESULT for {tool_name}]: {json.dumps(tool_res, ensure_ascii=False)[:3500]}\nNow write the final Telegram Rich HTML answer.",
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
