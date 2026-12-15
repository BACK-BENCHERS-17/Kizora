"""Modular Built-In + User-Creatable Kizora Skills Registry (persisted in Neon Postgres)."""

import re

from models.db import sync_delete_skill, sync_list_skills, sync_save_skill

BUILTIN_SKILLS = {
    "antigravity_web_search": {
        "name": "antigravity_web_search",
        "description": "Multi-engine grounded live search with cited source links",
        "instructions": "Use web_search for live facts, current prices, news, weather, or updates, and cite clean <a href=\"URL\">[1]</a> source links.",
    },
    "pdf_generator": {
        "name": "pdf_generator",
        "description": "Create and deliver downloadable PDF documents, routines, timetables, and reports",
        "instructions": "Call generate_pdf when user requests a PDF, routine file, or timetable. Structure clean headers, content, and tables.",
    },
    "file_generator": {
        "name": "file_generator",
        "description": "Create and send downloadable code, markdown, CSV, JSON, HTML, and text files",
        "instructions": "Call generate_file when user asks to create a script, CSV, JSON, HTML, or markdown file.",
    },
    "telegram_profile_osint": {
        "name": "telegram_profile_osint",
        "description": "Inspect public Telegram @username profiles, bios, channels, links, and handle caveats",
        "instructions": "Use inspect_telegram_profile on @handles/t.me links; report display name, bio, photo availability, links/handles, and handle-reuse caveats clearly without fabricating private details.",
    },
    "media_creator": {
        "name": "media_creator",
        "description": "Create AI images and short videos through the configured media provider",
        "instructions": "For explicit image requests, call generate_image immediately instead of returning a prompt. Do not claim an image exists unless the tool returns image bytes or a URL; explain provider configuration errors plainly.",
    },
    "profile_avatar_creator": {
        "name": "profile_avatar_creator",
        "description": "Create a profile avatar without inventing personal appearance",
        "instructions": "For PFP/avatar requests, invoke image generation directly. Use only visual details the user explicitly supplied; without a reference image or details, make an abstract avatar and say it is not a likeness. Never claim to use the user's Telegram profile photo unless the image tool actually received it.",
    },
    "web_researcher": {
        "name": "web_researcher",
        "description": "Live web, news, crypto & weather research with source links",
        "instructions": "Use web_search for current news, prices, weather, or facts and cite clean <a href> links.",
    },
    "public_webpage_scraper": {
        "name": "public_webpage_scraper",
        "description": "Scrape readable text and page metadata from publicly accessible websites",
        "instructions": "Use web_search to discover sources and fetch_webpage for a supplied or clearly identified public URL. This uses Kizora's Vercel-compatible built-in tools and needs no Firecrawl API key; it is not full Firecrawl parity. Summarize only retrieved content, cite exact fetched URLs, and say when access is blocked or scraping is prevented; never bypass access controls or invent missing page data.",
    },
    "public_identity_research": {
        "name": "public_identity_research",
        "description": "Research public names and usernames across web sources and Telegram",
        "instructions": "Use web_search for public-web results about a name. Inspect Telegram for explicit @handles/t.me links, and for a single username-shaped token in a direct lookup such as 'check aryanispe' inspect that exact public preview as a candidate; never infer that it is the same real-world person. Do not guess handles for multiword names. Distinguish ambiguous matches, verify claims against independent sources when available, cite exact retrieved URLs, and never infer private information or claim exhaustive coverage.",
    },
    "vercel_web_research": {
        "name": "vercel_web_research",
        "description": "Search and inspect accessible public web pages with Kizora's serverless-compatible tools",
        "instructions": "Use Kizora's Vercel-compatible built-in web_search for discovery and fetch_webpage for page text/metadata. These use ordinary outbound HTTP and HTML parsing without a Firecrawl API key; they may not render every JavaScript site or access protected pages. Cite only returned URLs, respect access controls, and report blocked or unavailable content honestly.",
    },
    "contextual_live_research": {
        "name": "contextual_live_research",
        "description": "Resolve short research follow-ups from recent user intent and verify current claims",
        "instructions": "For a brief reply such as a city or date, combine it with the latest relevant user research request and search again. Use only retrieved facts, cite exact source links, never reuse unsourced figures, and return one clean Rich HTML answer without agent labels or repeated drafts.",
    },
    "domain_dns_analyst": {
        "name": "domain_dns_analyst",
        "description": "Inspect domain DNS resolution, redirects, titles & structured comparison tables",
        "instructions": "Inspect domains with fetch_webpage, report exact DNS status/redirects, and present comparisons in a <table bordered striped>.",
    },
    "emoji_inspector": {
        "name": "emoji_inspector",
        "description": "Extract Telegram custom emoji IDs, packs, and sticker metadata",
        "instructions": "Inspect custom_emoji_id values from message entities/replies/stickers and render copyable Rich HTML cards.",
    },
    "dm_copilot": {
        "name": "dm_copilot",
        "description": "Draft and manage replies in DMs and Telegram Business conversations using full chat logs",
        "instructions": "Read DM/reply history carefully and draft crisp, natural context-aware replies matching the user's tone.",
    },
    "topic_organizer": {
        "name": "topic_organizer",
        "description": "Create and rename Telegram Forum Topics and threaded workspaces",
        "instructions": "Use manage_topic to organize complex projects or ongoing research into clean Telegram Topics.",
    },
    "code_architect": {
        "name": "code_architect",
        "description": "Write, debug, and refactor code in clean <pre><code> blocks",
        "instructions": "Switch mentally or via Kizora Code tier for clean tested snippets with zero markdown fences.",
    },
    "reminder_planner": {
        "name": "reminder_planner",
        "description": "Schedule natural-language reminders and daily briefings",
        "instructions": "Use manage_reminders with exact parsed times and confirm clearly.",
    },
    "ton_market_analyst": {
        "name": "ton_market_analyst",
        "description": "TON wallet checks, bounded transfers, Stars plans & live crypto prices",
        "instructions": "Use wallet_action and live market search for accurate TON balances and transfer links.",
    },
    "market_technical_analysis": {
        "name": "market_technical_analysis",
        "description": "Full verified OHLCV technical & multi-source market analysis (crypto, stocks, indices, commodities, FX) plus candlestick chart PNG",
        "instructions": "Call market_analysis for any crypto/stock/index/commodity price, trend, ADX/RSI/MACD/Bollinger/Pivot levels, or analytic chart. Present exact verified figures, a <table bordered striped> trend breakdown, and honestly disclose any unconnected private account/perp data.",
    },
    "multi_task_orchestrator": {
        "name": "multi_task_orchestrator",
        "description": "Plan compound requests, parallelize independent read-only work, and track completion",
        "instructions": "Extract each requested deliverable, batch independent web/profile/market reads together, then perform dependent steps in order. Keep state-changing actions separate and never claim incomplete work succeeded.",
    },
    "research_synthesizer": {
        "name": "research_synthesizer",
        "description": "Combine live search, page inspection, and market analysis into sourced answers",
        "instructions": "Use live search or page inspection for current facts, reconcile conflicting sources, cite links, and clearly label anything that could not be verified.",
    },
    "writing_and_translation": {
        "name": "writing_and_translation",
        "description": "Draft, rewrite, summarize, and translate messages in the user's language and tone",
        "instructions": "Match the user's language and script, preserve their intent, and return a ready-to-send draft unless they explicitly ask to send it.",
    },
    "document_workbench": {
        "name": "document_workbench",
        "description": "Create structured PDFs and downloadable text, code, CSV, JSON, or HTML files",
        "instructions": "Use generate_pdf or generate_file for requested artifacts; validate the returned tool result before saying a file is ready.",
    },
    "code_assistant": {
        "name": "code_assistant",
        "description": "Explain, draft, debug, and package code using the file-generation tools",
        "instructions": "Provide tested claims only when an execution result exists. Use generate_file for deliverables; do not imply repository access, shell execution, or deployment unless a connected tool confirms it.",
    },
    "telegram_media_steward": {
        "name": "telegram_media_steward",
        "description": "Handle explicitly targeted public Telegram profile media and current/replied sticker files",
        "instructions": "Resolve the exact requested person or message before accessing media. Never substitute the owner's profile photos for another person's. Explain Bot API visibility limits and only report files the tool returned.",
    },
    "conversation_copilot": {
        "name": "conversation_copilot",
        "description": "Use authorized DM context to draft or send an explicitly requested reply",
        "instructions": "Read only the selected chat context, match the owner's tone, and distinguish a draft from a sent message. Never silently monitor personal or Business inboxes.",
    },
    "portfolio_builder": {
        "name": "portfolio_builder",
        "description": "Build a grounded portfolio package from verified public profile sources",
        "instructions": "Use retrieved source content only, omit unsupported credentials or projects, and never claim deployment without an authorized hosting result.",
    },
    "study_tutor": {
        "name": "study_tutor",
        "description": "Explain concepts, create quizzes, and guide multi-step learning tasks",
        "instructions": "Adapt the depth to the learner, show reasoning in clear steps, and use native poll or quiz tools when the user asks for an interactive exercise.",
    },
}


def list_all_skills(uid: int) -> list[dict]:
    custom = sync_list_skills(uid)
    by_name = dict(BUILTIN_SKILLS)
    for sk in custom:
        n = sk.get("name")
        if n:
            by_name[n] = {
                "name": n,
                "description": sk.get("description", ""),
                "instructions": sk.get("instructions", ""),
                "custom": True,
            }
    return list(by_name.values())


def create_or_update_skill(uid: int, name: str, description: str, instructions: str) -> dict:
    doc = sync_save_skill(uid, name=name, description=description, instructions=instructions)
    return {"status": "saved", "skill": doc}


def remove_skill(uid: int, name: str) -> dict:
    ok = sync_delete_skill(uid, name=name)
    return {"status": "deleted" if ok else "not_found", "name": name}


_SKILL_TRIGGER_PATTERNS = {
    "research_synthesizer": r"\b(search|research|news|latest|price|weather|web|site|domain|market|rate)\b",
    "contextual_live_research": r"\b(search|research|news|latest|price|weather|web|site|domain|market|rate|gold|silver|today|current)\b",
    "writing_and_translation": r"\b(write|rewrite|draft|translate|translation|caption|reply|message|email)\b",
    "document_workbench": r"\b(pdf|file|document|csv|json|html|export|download|report)\b",
    "code_assistant": r"\b(code|script|debug|bug|error|fix|python|javascript|api)\b",
    "telegram_media_steward": r"\b(telegram|profile|sticker|emoji|photo|picture|pic|video|media)\b",
    "media_creator": r"\b(generate|create|make|draw|image|picture|photo|art|artwork|illustration|portrait|wallpaper|logo|avatar|pfp|dp)\b",
    "profile_avatar_creator": r"\b(avatar|pfp|dp|profile\s+(pic|picture|photo))\b",
    "conversation_copilot": r"\b(dm|pm|business|reply|chat|message|send)\b",
    "portfolio_builder": r"\b(portfolio|website|resume|cv|profile)\b",
    "public_identity_research": r"\b(check|look\s+up|search\s+for|who\s+is)\b",
    "vercel_web_research": r"\b(web\s+search|research|scrape|crawl|website|webpage|site)\b",
    "study_tutor": r"\b(quiz|teach|learn|explain|study|practice|lesson)\b",
}


def build_skills_prompt_block(uid: int, query: str, history: list | None = None) -> str:
    custom = sync_list_skills(uid)
    lines = ["AVAILABLE KIZORA SKILLS: " + ", ".join(BUILTIN_SKILLS.keys())]
    active = ["multi_task_orchestrator"]
    context = [str(query or "")]
    if len(str(query or "").split()) <= 8:
        context.extend(
            str(turn.get("content") or "")
            for turn in (history or [])[-4:]
            if isinstance(turn, dict) and turn.get("role") == "user"
        )
    query_text = " ".join(context).lower()
    active.extend(
        name
        for name, pattern in _SKILL_TRIGGER_PATTERNS.items()
        if re.search(pattern, query_text, flags=re.I)
    )
    lines.append("ACTIVE SKILL GUIDANCE:")
    for name in dict.fromkeys(active):
        skill = BUILTIN_SKILLS.get(name)
        if skill:
            lines.append(f"- {name}: {skill['instructions']}")
    if custom:
        lines.append("USER CUSTOM SKILLS:")
        for sk in custom[:10]:
            lines.append(f"- {sk['name']}: {sk.get('description', '')} -> {sk.get('instructions', '')[:300]}")
    return "\n".join(lines)
