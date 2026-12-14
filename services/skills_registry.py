"""Modular Built-In + User-Creatable Kizora Skills Registry (persisted in Neon Postgres)."""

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
        "description": "Generate high-res FLUX AI images and LTX-Video AI MP4 clips",
        "instructions": "Use generate_image for artwork/photos and generate_video for short AI video clips.",
    },
    "web_researcher": {
        "name": "web_researcher",
        "description": "Live web, news, crypto & weather research with source links",
        "instructions": "Use web_search for current news, prices, weather, or facts and cite clean <a href> links.",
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


def build_skills_prompt_block(uid: int, query: str) -> str:
    custom = sync_list_skills(uid)
    lines = ["ACTIVE KIZORA SKILLS: " + ", ".join(BUILTIN_SKILLS.keys())]
    if custom:
        lines.append("USER CUSTOM SKILLS:")
        for sk in custom[:10]:
            lines.append(f"- {sk['name']}: {sk.get('description', '')} -> {sk.get('instructions', '')[:300]}")
    return "\n".join(lines)
