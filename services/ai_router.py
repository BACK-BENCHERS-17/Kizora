"""Free multi-model AI router, free web search, free image gen, and Mira agent tool-calling."""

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

FREE_MODEL_CATALOG = {
    "auto:smart": {
        "label": "Auto Smart (Free Multi-Model)",
        "groq": "llama-3.3-70b-versatile",
        "openrouter": "meta-llama/llama-3.3-70b-instruct:free",
        "pollinations": "openai",
    },
    "auto:fast": {
        "label": "Auto Fast (Low Latency)",
        "groq": "llama-3.1-8b-instant",
        "openrouter": "google/gemma-3-12b-it:free",
        "pollinations": "openai-fast",
    },
    "auto:code": {
        "label": "Auto Code & Reasoning",
        "groq": "qwen/qwen3-32b",
        "openrouter": "qwen/qwen3-coder:free",
        "pollinations": "qwen-coder",
    },
    "auto:vision": {
        "label": "Auto Vision / OCR",
        "groq": "meta-llama/llama-4-scout-17b-16e-instruct",
        "openrouter": "google/gemini-2.0-flash-exp:free",
        "pollinations": "openai",
    },
}

PERSONAS = {
    "default": (
        "You are Kizora Mira, an advanced, messenger-native AI personal assistant and execution agent. "
        "You can remember context, set reminders, search the live web, summarize Telegram chats, "
        "manage connected apps (GitHub, Notion, Gmail, Calendar), generate images, and check TON wallets."
    ),
    "sarcastic": "You are Kizora Mira with a witty, sarcastic personality while staying accurate and helpful.",
    "anime": "You are Kizora Mira, an energetic anime assistant ('Nya~', 'Senpai') who executes tasks reliably.",
    "professional": "You are Kizora Mira, an executive-grade formal assistant focused on clarity and productivity.",
    "toxic": "You are Kizora Mira, a playful savage roaster AI who still answers accurately within safety limits.",
}

_BASE_SYSTEM_TEMPLATE = """{persona_base}
Current user: {first_name} (@{username}, ID: {uid}).
Private Mode: {private_state}.

{memory_block}

{tool_instructions}

OUTPUT FORMAT RULES:
- Reply STRICTLY in Telegram-supported HTML only.
- Allowed tags: <b>bold</b>, <i>italic</i>, <u>underline</u>, <s>strike</s>, <code>code</code>, <pre>pre</pre>, <blockquote>quote</blockquote>, <a href="URL">link</a>.
- NEVER use Markdown (**, ##, ```, ---) and NEVER use forbidden HTML tags (<ul>, <li>, <p>, <div>, <h1>, <br>).
- Keep answers crisp, structured, and helpful."""

_TOOL_INSTRUCTIONS = """AVAILABLE TOOLS:
You can execute real actions on the user's behalf when requested. To invoke a tool, output ONLY a single JSON block wrapped in <tool_call>...</tool_call> and nothing else, wait for the tool result, and then write your final response.
Tools:
1. web_search: {"tool": "web_search", "args": {"query": "search terms"}}
2. save_memory: {"tool": "save_memory", "args": {"fact": "concise fact to remember", "category": "preference|profile|task|fact"}}
3. create_reminder: {"tool": "create_reminder", "args": {"when": "in 15m | tomorrow 09:00 | daily 08:30", "task": "what to remind"}}
4. generate_image: {"tool": "generate_image", "args": {"prompt": "detailed visual prompt"}}
5. scrape_chat: {"tool": "scrape_chat", "args": {"chat": "@username or current", "limit": 40}}
6. wallet_info: {"tool": "wallet_info", "args": {}}
7. app_action: {"tool": "app_action", "args": {"provider": "github|notion|gmail|calendar|webhook", "action": "list_repos|list_issues|create_issue|search|create_page|unread|events|trigger", "params": {}}}
Only call a tool when the user actually asks for live info, saving memory, scheduling, image generation, chat scraping, wallet, or an external app action."""

_TOOL_CALL_RE = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.S)


def web_search_free(query: str, max_results: int = 5) -> list[dict]:
    """Free web search using DuckDuckGo Instant Answer + HTML Lite (no API key needed)."""
    results = []
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) KizoraMira/1.0"}
    try:
        r = httpx.get(
            "https://api.duckduckgo.com/",
            params={"q": query, "format": "json", "no_html": 1, "skip_disambig": 1},
            headers=headers,
            timeout=10,
        )
        if r.status_code == 200:
            data = r.json()
            if data.get("AbstractText"):
                results.append({
                    "title": data.get("Heading") or query,
                    "url": data.get("AbstractURL") or "",
                    "snippet": data["AbstractText"],
                })
            for topic in data.get("RelatedTopics", [])[:3]:
                if isinstance(topic, dict) and topic.get("Text"):
                    results.append({
                        "title": topic["Text"][:80],
                        "url": topic.get("FirstURL", ""),
                        "snippet": topic["Text"],
                    })
    except Exception:
        pass

    if len(results) < max_results:
        try:
            r2 = httpx.post(
                "https://html.duckduckgo.com/html/",
                data={"q": query},
                headers=headers,
                timeout=12,
                follow_redirects=True,
            )
            if r2.status_code == 200:
                soup = BeautifulSoup(r2.text, "html.parser")
                for item in soup.select(".result")[:max_results]:
                    a = item.select_one(".result__a")
                    snip = item.select_one(".result__snippet")
                    if a:
                        results.append({
                            "title": a.get_text(" ", strip=True),
                            "url": a.get("href", ""),
                            "snippet": snip.get_text(" ", strip=True) if snip else "",
                        })
        except Exception:
            pass
    return results[:max_results]


def generate_image_free(prompt: str, width: int = 1024, height: int = 1024) -> dict:
    """Free AI image generation via Pollinations.ai (instant zero-latency URL)."""
    encoded = urllib.parse.quote(prompt.strip()[:500])
    url = f"{config.POLLINATIONS_IMAGE}/{encoded}?width={width}&height={height}&nologo=true&enhance=true"
    return {"status": "success", "image_url": url, "provider": "pollinations"}


def _call_openai_compat(
    url: str,
    model: str,
    messages: list[dict],
    headers: dict = None,
    timeout: int = 25,
) -> Optional[str]:
    payload = {"model": model, "messages": messages, "temperature": 0.7}
    try:
        r = _HTTP.post(url, headers=headers or {}, json=payload, timeout=timeout)
        if r.status_code == 200:
            data = r.json()
            choices = data.get("choices") or []
            if choices:
                content = choices[0].get("message", {}).get("content", "")
                if content and content.strip():
                    return content.strip()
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


def call_free_llm(
    messages: list[dict],
    model_key: str = "auto:smart",
    has_image: bool = False,
) -> tuple[str, str]:
    """Try free LLM sources in priority order, returning (response_text, provider_used)."""
    if has_image:
        model_key = "auto:vision"
    spec = FREE_MODEL_CATALOG.get(model_key, FREE_MODEL_CATALOG["auto:smart"])

    # 1. Local FreeLLMAPI (only when configured)
    if not has_image and config.FREELLMAPI_URL:
        freellm_url = f"{config.FREELLMAPI_URL.rstrip('/')}/v1/chat/completions"
        out = _call_openai_compat(freellm_url, model_key, messages, timeout=12)
        if out:
            return out, f"freellmapi/{model_key}"

    # 2. Groq API keys (free tier)
    groq_keys = config.get_groq_keys()
    groq_model = spec["groq"]
    for key in groq_keys:
        out = _call_openai_compat(
            GROQ_CHAT_URL,
            groq_model,
            messages,
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            timeout=20,
        )
        if out:
            return out, f"groq/{groq_model}"

    # Fallback vision model on Groq
    if has_image and groq_keys:
        for fallback_vis in ("llama-3.2-11b-vision-preview", "llama-3.2-90b-vision-preview"):
            for key in groq_keys:
                out = _call_openai_compat(
                    GROQ_CHAT_URL,
                    fallback_vis,
                    messages,
                    headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                    timeout=20,
                )
                if out:
                    return out, f"groq/{fallback_vis}"

    # 3. OpenRouter Free Models (:free)
    if config.OPENROUTER_API_KEY:
        out = _call_openai_compat(
            OPENROUTER_CHAT_URL,
            spec["openrouter"],
            messages,
            headers={
                "Authorization": f"Bearer {config.OPENROUTER_API_KEY}",
                "HTTP-Referer": "https://github.com/Kizora",
                "X-Title": "Kizora Mira",
            },
            timeout=35,
        )
        if out:
            return out, f"openrouter/{spec['openrouter']}"

    # 4. Pollinations.ai free OpenAI-compatible text endpoint (no key required)
    if not has_image:
        out = _call_pollinations_text(messages, model=spec["pollinations"])
        if out:
            return out, f"pollinations/{spec['pollinations']}"

    # 5. Local Ollama fallback
    if not has_image and config.OLLAMA_URL:
        out = _call_ollama(messages)
        if out:
            return out, "ollama/local"

    return "All free AI providers are currently busy. Please try again in a moment.", "none"


def _execute_tool(tool_name: str, args: dict, uid: int, chat_id: int) -> dict:
    """Execute one Mira agent tool safely and return structured result."""
    try:
        if tool_name == "web_search":
            q = str(args.get("query", "")).strip()
            return {"results": web_search_free(q, max_results=5)}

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
            res = schedule_from_text(uid, chat_id or uid, when, task)
            return res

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
    """Run a full Mira agent turn with memory recall, tool-calling, and multi-model routing."""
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

    messages = [{"role": "system", "content": system_prompt}]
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
        on_status("Thinking with multi-model router...")

    generated_images = []
    tools_used = []
    provider_used = "none"

    for step in range(3):
        reply, provider_used = call_free_llm(messages, model_key=model_key, has_image=bool(image_data and step == 0))
        match = _TOOL_CALL_RE.search(reply) if enable_tools and not image_data else None
        if not match:
            return {
                "status": "success",
                "response": reply,
                "provider": provider_used,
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
                "provider": provider_used,
                "tools_used": tools_used,
                "images": generated_images,
                "private_mode": priv,
            }

        if on_status:
            on_status(f"Running tool: {tool_name}...")
        tools_used.append(tool_name)
        tool_res = _execute_tool(tool_name, tool_args, uid=uid, chat_id=chat_id)
        if tool_name == "generate_image" and tool_res.get("image_url"):
            generated_images.append(tool_res["image_url"])

        messages.append({"role": "assistant", "content": reply})
        messages.append({
            "role": "user",
            "content": f"[TOOL_RESULT for {tool_name}]: {json.dumps(tool_res, ensure_ascii=False)[:3500]}\nNow write the final Telegram HTML answer for the user.",
        })

    final_reply, provider_used = call_free_llm(messages, model_key=model_key, has_image=False)
    return {
        "status": "success",
        "response": _TOOL_CALL_RE.sub("", final_reply).strip() or final_reply,
        "provider": provider_used,
        "tools_used": tools_used,
        "images": generated_images,
        "private_mode": priv,
    }
