"""Telegram Bot API 10.x Rich UI Engine: zero-overhead Rich Messages, Widgets, colored buttons & clean iOS icons."""

from concurrent.futures import ThreadPoolExecutor
import base64
import html
import os
import re
import threading
import time
from pathlib import Path
import httpx

import config
from models.db import sync_get_config, sync_save_action_token, sync_save_topic_meta, sync_set_config

_TG_HTTP = httpx.Client(
    timeout=10.0,
    limits=httpx.Limits(max_connections=30, max_keepalive_connections=15),
)
_BG_UI_POOL = ThreadPoolExecutor(max_workers=4)
_CUSTOM_EMOJI_SUPPORTED: bool | None = None

_STOPPED_DRAFTS: dict[tuple[int, int], float] = {}
_STOPPED_LOCK = threading.Lock()


def mark_draft_stopped(chat_id: int, draft_id: int):
    """Record a Bot API 10.x stopped_message_generation event."""
    now = time.time()
    with _STOPPED_LOCK:
        for k, ts in list(_STOPPED_DRAFTS.items()):
            if (now - ts) > 300:
                _STOPPED_DRAFTS.pop(k, None)
        if chat_id and draft_id:
            _STOPPED_DRAFTS[(int(chat_id), int(draft_id))] = now


def is_draft_stopped(chat_id: int, draft_id: int) -> bool:
    if not chat_id or not draft_id:
        return False
    with _STOPPED_LOCK:
        ts = _STOPPED_DRAFTS.get((int(chat_id), int(draft_id)), 0.0)
        return bool(ts and (time.time() - ts) < 300)


# Combined catalog: Kizora bespoke animated pack (kizora_ai_by_KizoraAi / AIActions) + official Telegram Topics animated custom emojis
AI_EMOJIS = {
    "ai_think":   ("5535034915403333642", "✨"),
    "ai_pulse":   ("", "🧠"),
    "poll":       ("5431577498364158238", "📊"),
    "checklist":  ("5237699328843200968", "✅"),
    "sparkle":    ("6125069714277278817", "✨"),
    "think":      ("6122879203646907643", "🧠"),
    "search":     ("6125333674377356258", "🔍"),
    "globe":      ("6125058354088781157", "🌐"),
    "code":       ("6125452408748254251", "💻"),
    "bolt":       ("", "💡"),
    "mascot":     ("6123007051938409030", "🤖"),
    "rocket":     ("5445284980978621387", "🚀"),
    "robot":      ("6123007051938409030", "🤖"),
    "art":        ("5537511986251694100", "🎨"),
    "lock":       ("5537230721728380949", "🔒"),
    "key":        ("5330115548900501467", "🔑"),
    "wallet":     ("5537207975581581325", "💎"),
    "star":       ("5537676191441354763", "⭐"),
    "bell":       ("5242628160297641831", "🔔"),
    "alarm":      ("5535457114983497745", "⏰"),
    "hourglass":  ("5451732530048802485", "⏳"),
    "check":      ("5237699328843200968", "✅"),
    "cross":      ("5465665476971471368", "❌"),
    "brain":      ("6122879203646907643", "🧠"),
    "apps":       ("5535007320238456850", "🔗"),
    "link":       ("5375129357373165375", "🔗"),
    "wave":       ("5472055112702629499", "👋"),
    "hands":      ("5469645992531862101", "🙌"),
    "pray":       ("5472189549473963781", "🙏"),
    "point":      ("5471978009449731768", "👉"),
    "chat":       ("5417915203100613993", "💬"),
    "chart":      ("5431577498364158238", "📊"),
    "target":     ("5350460637182993292", "🎯"),
    "thumbs_up":  ("5469770542288478598", "👍"),
    "thumbs_dn":  ("5472309400536358507", "👎"),
    "thinking":   ("5370724846936267183", "🤔"),
    "smile":      ("5370738629486319646", "😊"),
    "sweat":      ("5373015670822804395", "😅"),
    "joy":        ("5370953476635368811", "😂"),
    "partying":   ("5370870691140737817", "🥳"),
    "cool":       ("5373141891321699086", "😎"),
    "handshake":  ("5357080225463149588", "🤝"),
    "salute":     ("5372952487558912793", "🫡"),
    "write":      ("5238156910363950406", "✍️"),
    "user":       ("5373012449597335010", "👤"),
    "users":      ("5372926953978341366", "👥"),
    # Official Telegram Topics animated sticker pack
    "news":       ("5434144690511290129", "📰"),
    "idea":       ("5312536423851630001", "💡"),
    "zap":        ("", "💡"),
    "mic":        ("5377544228505134960", "🎙"),
    "top":        ("5418085807791545980", "🔝"),
    "alert":      ("5379748062124056162", "❗"),
    "note":       ("5373251851074415873", "📝"),
    "calendar":   ("5433614043006903194", "📆"),
    "folder":     ("5357315181649076022", "📁"),
    "magnify":    ("5309965701241379366", "🔎"),
    "announce":   ("5309984423003823246", "📣"),
    "fire":       ("5312241539987020022", "🔥"),
    "heart":      ("5312138559556164615", "❤️"),
    "question":   ("5377316857231450742", "❓"),
    "chart_up":   ("5350305691942788490", "📈"),
    "chart_down": ("5350713563512052787", "📉"),
    "gem":        ("5309958691854754293", "💎"),
    "money":      ("5350452584119279096", "💰"),
    "fly_money":  ("5309929258443874898", "💸"),
    "coin":       ("5377690785674175481", "🪙"),
    "fx":         ("5310107765874632305", "💱"),
    "game":       ("5309950797704865693", "🎮"),
    "laptop":     ("5350554349074391003", "💻"),
    "phone":      ("5409357944619802453", "📱"),
    "party":      ("5310228579009699834", "🎉"),
    "trophy":     ("5312315739842026755", "🏆"),
    "video":      ("5368653135101310687", "🎬"),
    "music":      ("5310045076531978942", "🎵"),
    "books":      ("5350481781306958339", "📚"),
    "crown":      ("5357107601584693888", "👑"),
    "eyes":       ("5357121491508928442", "👀"),
    "weather":    ("5350424168615649565", "⛅"),
    "shop":       ("5431492767249342908", "🛒"),
    "bot":        ("5309832892262654231", "🤖"),
    "lab":        ("5411138633765757782", "🧪"),
    "grad":       ("5357419403325481346", "🎓"),
    "briefcase":  ("5348227245599105972", "💼"),
    "math":       ("5355127101970194557", "🧮"),
    "plane":      ("5348436127038579546", "✈️"),
    "home":       ("5312486108309757006", "🏠"),
}

_UNICODE_TO_PREMIUM_KEY = {
    "✨": "sparkle",
    "🌟": "sparkle",
    "🧠": "think",
    "🔍": "search",
    "🔎": "magnify",
    "🌐": "globe",
    "💻": "laptop",
    "🚀": "rocket",
    "🤖": "mascot",
    "🎨": "art",
    "🔒": "lock",
    "🔐": "lock",
    "🛡️": "lock",
    "🛡": "lock",
    "🔑": "key",
    "💎": "gem",
    "💳": "wallet",
    "⭐": "star",
    "⭐️": "star",
    "⏰": "alarm",
    "🕒": "hourglass",
    "⏳": "hourglass",
    "⌛": "hourglass",
    "🔔": "bell",
    "✅": "check",
    "☑️": "check",
    "✔️": "check",
    "❌": "cross",
    "❎": "cross",
    "📰": "news",
    "💡": "idea",
    "📝": "note",
    "📋": "note",
    "📄": "note",
    "📆": "calendar",
    "📅": "calendar",
    "📁": "folder",
    "📂": "folder",
    "📣": "announce",
    "📢": "announce",
    "🔥": "fire",
    "❤️": "heart",
    "❤": "heart",
    "❓": "question",
    "❔": "question",
    "📈": "chart_up",
    "📉": "chart_down",
    "📊": "chart",
    "📌": "target",
    "📍": "target",
    "🎯": "target",
    "💰": "money",
    "💵": "money",
    "💸": "fly_money",
    "🪙": "coin",
    "💱": "fx",
    "🎮": "game",
    "📱": "phone",
    "🎉": "party",
    "🥳": "partying",
    "🏆": "trophy",
    "🎬": "video",
    "🎵": "music",
    "🎶": "music",
    "📚": "books",
    "📖": "books",
    "👑": "crown",
    "👀": "eyes",
    "⛅": "weather",
    "⛅️": "weather",
    "🌤️": "weather",
    "☀️": "weather",
    "🛒": "shop",
    "🧪": "lab",
    "🎓": "grad",
    "💼": "briefcase",
    "🧮": "math",
    "❗": "alert",
    "❗️": "alert",
    "⚠️": "alert",
    "⚠": "alert",
    "👋": "wave",
    "🙌": "hands",
    "🙏": "pray",
    "👉": "point",
    "💬": "chat",
    "💭": "chat",
    "👍": "thumbs_up",
    "👎": "thumbs_dn",
    "🤔": "thinking",
    "😊": "smile",
    "🙂": "smile",
    "😅": "sweat",
    "😂": "joy",
    "🤣": "joy",
    "😎": "cool",
    "🤝": "handshake",
    "🫡": "salute",
    "✍️": "write",
    "✍": "write",
    "👤": "user",
    "👥": "users",
    "🔗": "link",
    "⚙️": "apps",
    "⚙": "apps",
    "✈️": "plane",
    "✈": "plane",
    "🏠": "home",
    "🎙️": "mic",
    "🎙": "mic",
    "🔝": "top",
}
_UPGRADE_EMOJI_RE = re.compile(
    "|".join(re.escape(k) for k in sorted(_UNICODE_TO_PREMIUM_KEY.keys(), key=len, reverse=True))
)

_TG_EMOJI_RE = re.compile(r"<tg-emoji[^>]*>(.*?)</tg-emoji>", re.S | re.I)
_BLOCKED_LIGHTNING_EMOJI_RE = re.compile(
    r"<tg-emoji\b(?=[^>]*emoji-id=[\"'](?:5535219096485888134|6124946122298368905|5312016608254762256)[\"'])[^>]*>(.*?)</tg-emoji>",
    re.S | re.I,
)
_TG_THINK_RE = re.compile(r"</?tg-thinking>", re.I)

# Official built-in Telegram Bot API animated screen effects
MESSAGE_EFFECTS = {
    "party":  "5046509860389126442",  # 🎉 Party Popper / Confetti
    "fire":   "5104841245755180586",  # 🔥 Fire
    "like":   "5107584321108051014",  # 👍 Thumbs Up
    "heart":  "5159385139981059251",  # ❤️ Heart
    "unlike": "5104858069142078462",  # 👎 Thumbs Down
    "poop":   "5046589136895476101",  # 💩 Poop
}


def resolve_effect_id(effect_key: str = "") -> str:
    k = (effect_key or "").strip().lower()
    if not k:
        return ""
    if k in MESSAGE_EFFECTS:
        return MESSAGE_EFFECTS[k]
    if k.isdigit():
        return k
    alias = {
        "congrats": "party", "confetti": "party", "celebrate": "party", "🎉": "party",
        "🔥": "fire", "lit": "fire", "love": "heart", "❤️": "heart",
        "👍": "like", "nice": "like", "👎": "unlike", "💩": "poop",
    }.get(k, "")
    return MESSAGE_EFFECTS.get(alias, "")


def premium_emojis_enabled() -> bool:
    if _CUSTOM_EMOJI_SUPPORTED is False:
        return False
    env_flag = os.getenv("PREMIUM_EMOJI_ENABLED", "").strip().lower()
    if env_flag in ("0", "false", "no"):
        return False
    if env_flag in ("1", "true", "yes"):
        return True
    val = sync_get_config("premium_emoji_enabled")
    return True if val is None else bool(val)


def set_premium_emojis_enabled(enabled: bool):
    global _CUSTOM_EMOJI_SUPPORTED
    _CUSTOM_EMOJI_SUPPORTED = True if enabled else False
    sync_set_config("premium_emoji_enabled", bool(enabled))


def pe(name: str, fallback: str = "") -> str:
    """Return an official AIActions <tg-emoji> tag if supported, else crisp iOS Unicode icon."""
    emoji_id, default_fb = AI_EMOJIS.get(name, ("", fallback or "✦"))
    fb = fallback or default_fb
    if emoji_id and premium_emojis_enabled():
        return f'<tg-emoji emoji-id="{emoji_id}">{fb}</tg-emoji>'
    return fb


def upgrade_emojis_to_premium(html_text: str) -> str:
    """Convert catalog emoji to verified Telegram tags outside code and existing markup."""
    if not html_text:
        return html_text
    html_text = _BLOCKED_LIGHTNING_EMOJI_RE.sub(r"\1", html_text)
    if not premium_emojis_enabled():
        return strip_tg_emoji(html_text)

    valid_ids = {emoji_id for emoji_id, _ in AI_EMOJIS.values() if emoji_id}

    def _validate_existing(m):
        emoji_id = re.search(r"""emoji-id\s*=\s*["'](\d+)["']""", m.group(1), re.I)
        if emoji_id and emoji_id.group(1) in valid_ids:
            return m.group(0)
        return m.group(2)

    html_text = re.sub(
        r"<tg-emoji\b([^>]*)>(.*?)</tg-emoji>",
        _validate_existing,
        html_text,
        flags=re.S | re.I,
    )
    protected: list[str] = []

    def _stash(m):
        protected.append(m.group(0))
        return f"@@KPE_{len(protected) - 1}@@"

    s = re.sub(
        r"<tg-emoji[^>]*>.*?</tg-emoji>|<pre[^>]*>.*?</pre>|<code[^>]*>.*?</code>|<[^>]+>",
        _stash,
        html_text,
        flags=re.S | re.I,
    )

    def _repl(m):
        key = _UNICODE_TO_PREMIUM_KEY.get(m.group(0))
        if not key:
            return ""
        emoji_id, fallback = AI_EMOJIS.get(key, ("", ""))
        if not emoji_id:
            return ""
        return f'<tg-emoji emoji-id="{emoji_id}">{fallback}</tg-emoji>'

    s = _UPGRADE_EMOJI_RE.sub(_repl, s)
    s = re.sub(
        r"<tg-emoji[^>]*>.*?</tg-emoji>",
        _stash,
        s,
        flags=re.S | re.I,
    )
    s = re.sub(r"[\u2600-\u27BF\U0001F1E6-\U0001FAFF\uFE0E\uFE0F\u20E3]", "", s)
    for idx, orig in enumerate(protected):
        s = s.replace(f"@@KPE_{idx}@@", orig)
    return s


def strip_tg_emoji(html_text: str) -> str:
    return _TG_EMOJI_RE.sub(r"\1", html_text or "")


_LEADING_EMOJI_RE = re.compile(
    r"^\s*(?:<tg-emoji[^>]*>.*?</tg-emoji>|[\u2600-\u27bf\U0001f300-\U0001faff\ufe0e\ufe0f]+)(?:\s+|$)",
    re.S | re.I,
)


def strip_leading_emojis(html_text: str) -> str:
    """Remove standalone leading emojis or <tg-emoji> prefixes from the very start of a message."""
    s = (html_text or "").strip()
    s = re.sub(r"^\s*<tg-emoji[^>]*>.*?</tg-emoji>\s*", "", s, flags=re.S | re.I)
    s = _LEADING_EMOJI_RE.sub("", s).strip()
    return s


def strip_all_emojis(text: str) -> str:
    without_tags = re.sub(r"<tg-emoji\b[^>]*>.*?</tg-emoji>", "", text or "", flags=re.I | re.S)
    return re.sub(r"[\u2600-\u27BF\U0001F1E6-\U0001FAFF\uFE0E\uFE0F\u20E3]", "", without_tags).strip()


def sanitize_rich_html(text: str) -> str:
    if not text:
        return ""
    # Preserve fenced code blocks safely while converting stray Markdown tables/headings/bullets
    code_blocks: list[str] = []

    def _hold_code(m):
        code_blocks.append(m.group(0))
        return f"@@KCODE_{len(code_blocks) - 1}@@"

    s = re.sub(r"<pre[^>]*>.*?</pre>", _hold_code, text, flags=re.S | re.I)
    s = re.sub(r"<img[^>]*>", "", s, flags=re.I)
    s = re.sub(r"```([a-zA-Z0-9_+-]*)\n?(.*?)```", lambda m: _hold_code_raw(m, code_blocks), s, flags=re.S)
    s = re.sub(r"^#{1,3}\s+(.+)$", r"<h3>\1</h3>", s, flags=re.M)
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"`([^`\n]+)`", r"<code>\1</code>", s)

    # Convert Markdown pipe tables into <table bordered striped>
    lines = s.splitlines()
    out_lines: list[str] = []
    i = 0
    while i < len(lines):
        if lines[i].strip().startswith("|") and "|" in lines[i].strip()[1:] and i + 1 < len(lines) and re.match(r"^\s*\|[\s:\-|]+\|\s*$", lines[i + 1]):
            headers = [c.strip() for c in lines[i].strip().strip("|").split("|")]
            th_html = "".join(f"<th>{h}</th>" for h in headers)
            rows_html = [f"<tr>{th_html}</tr>"]
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|") and "|" in lines[i].strip()[1:]:
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                td_html = "".join(f"<td>{c}</td>" for c in cells)
                rows_html.append(f"<tr>{td_html}</tr>")
                i += 1
            out_lines.append(f'<table bordered striped>{"".join(rows_html)}</table>')
            continue
        if re.match(r"^\s*-\s+(.+)$", lines[i]):
            li_items = []
            while i < len(lines) and re.match(r"^\s*-\s+(.+)$", lines[i]):
                item_txt = re.sub(r"^\s*-\s+", "", lines[i]).strip()
                li_items.append(f"<li>{item_txt}</li>")
                i += 1
            out_lines.append(f"<ul>{''.join(li_items)}</ul>")
            continue
        out_lines.append(lines[i])
        i += 1

    s = "\n".join(out_lines)
    for idx, blk in enumerate(code_blocks):
        s = s.replace(f"@@KCODE_{idx}@@", blk)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def _prepare_rich_html(text: str, draft_mode: bool = False) -> str:
    clean = sanitize_rich_html(text or "").strip()
    if not draft_mode:
        clean = _TG_THINK_RE.sub("", clean)
    return upgrade_emojis_to_premium(clean)


def _hold_code_raw(m, store: list[str]) -> str:
    lang = (m.group(1) or "").strip()
    body = (m.group(2) or "").strip()
    html_blk = f'<pre><code class="language-{lang}">{body}</code></pre>' if lang else f"<pre><code>{body}</code></pre>"
    store.append(html_blk)
    return f"@@KCODE_{len(store) - 1}@@"


def to_classic_html(rich_html: str) -> str:
    s = sanitize_rich_html(rich_html)
    s = _TG_THINK_RE.sub("", s)
    s = re.sub(r"<h[1-6][^>]*>(.*?)</h[1-6]>", r"\n<b>\1</b>\n", s, flags=re.S | re.I)
    s = re.sub(r"<footer[^>]*>(.*?)</footer>", r"\n<i>\1</i>", s, flags=re.S | re.I)
    s = re.sub(r"<summary[^>]*>(.*?)</summary>", r"\n<b>\1</b>\n", s, flags=re.S | re.I)
    s = re.sub(r"</?details[^>]*>", "", s, flags=re.I)
    s = re.sub(r"<hr\s*/?>", "\n━━━━━━━━━━━━\n", s, flags=re.I)

    def _fmt_row(m):
        cells = re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", m.group(1), flags=re.S | re.I)
        cleaned = [re.sub(r"\s+", " ", c).strip() for c in cells if c.strip()]
        if not cleaned:
            return ""
        if len(cleaned) == 2:
            return f"• <b>{cleaned[0]}</b>: {cleaned[1]}\n"
        return "• " + " | ".join(cleaned) + "\n"

    s = re.sub(r"<tr[^>]*>(.*?)</tr>", _fmt_row, s, flags=re.S | re.I)
    s = re.sub(r"</?(p|div|ul|ol|table|thead|tbody)[^>]*>", "\n", s, flags=re.I)
    s = re.sub(r"<li[^>]*>", "• ", s, flags=re.I)
    s = re.sub(r"</li>", "\n", s, flags=re.I)
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def sanitize_telegram_html(text: str) -> str:
    return to_classic_html(text)


def btn(
    text: str,
    callback_data: str = None,
    url: str = None,
    web_app_url: str = None,
    copy_text: str = None,
    style: str = None,
    emoji_key: str = None,
) -> dict:
    """Create a Bot API button with a verified premium icon when supported."""
    label = strip_all_emojis(str(text or "").strip())
    b: dict = {"text": label}
    # Telegram spec: primary/success/danger work everywhere; "link" is valid for callback buttons
    if style in ("primary", "success", "danger") or (style == "link" and callback_data is not None):
        b["style"] = style
    if callback_data is not None:
        b["callback_data"] = callback_data
    elif web_app_url is not None:
        b["web_app"] = {"url": web_app_url}
    elif copy_text is not None:
        b["copy_text"] = {"text": copy_text}
    elif url is not None:
        b["url"] = url
    key = emoji_key or _infer_button_emoji_key(label)
    emoji_id = AI_EMOJIS.get(key, ("", ""))[0] if key else ""
    if emoji_id and premium_emojis_enabled():
        b["icon_custom_emoji_id"] = emoji_id
    return b


def rows_markup(rows: list[list[dict]]) -> dict:
    return {"inline_keyboard": rows}


def _serialize_markup(reply_markup, strip_icons: bool = False) -> dict | None:
    if reply_markup is None:
        return None
    if isinstance(reply_markup, dict):
        kb = reply_markup.get("inline_keyboard", [])
        clean_rows = []
        for row in kb:
            clean_row = []
            for item in row:
                d = dict(item)
                d.pop("_fallback_icon", None)
                icon_id = str(d.get("icon_custom_emoji_id") or "")
                valid_ids = {emoji_id for emoji_id, _ in AI_EMOJIS.values() if emoji_id}
                if strip_icons or not premium_emojis_enabled() or icon_id not in valid_ids:
                    d.pop("icon_custom_emoji_id", None)
                d["text"] = strip_all_emojis(str(d.get("text") or ""))
                clean_row.append(d)
            clean_rows.append(clean_row)
        return {"inline_keyboard": clean_rows}
    if hasattr(reply_markup, "to_dict"):
        return _serialize_markup(reply_markup.to_dict(), strip_icons=True)
    return None


def _api_call(method: str, payload: dict) -> dict:
    try:
        r = _TG_HTTP.post(
            f"https://api.telegram.org/bot{config.BOT_TOKEN}/{method}",
            json=payload,
            timeout=10.0,
        )
        return r.json()
    except Exception as e:
        return {"ok": False, "description": str(e)}


def react_message(bot, chat_id: int, message_id: int, emoji: str = "✨"):
    def _fire():
        _api_call("setMessageReaction", {
            "chat_id": chat_id,
            "message_id": message_id,
            "reaction": [{"type": "emoji", "emoji": emoji}],
            "is_big": False,
        })
    _BG_UI_POOL.submit(_fire)


def send_typing(chat_id: int, action: str = "typing", message_thread_id: int = None):
    payload: dict = {"chat_id": chat_id, "action": action}
    if message_thread_id:
        payload["message_thread_id"] = int(message_thread_id)
    _BG_UI_POOL.submit(_api_call, "sendChatAction", payload)


_TAG_ICON_MAP = {
    "search": "magnify",
    "research": "magnify",
    "code": "laptop",
    "dev": "laptop",
    "coding": "laptop",
    "web": "news",
    "domain": "news",
    "dns": "news",
    "art": "party",
    "design": "idea",
    "media": "video",
    "video": "video",
    "music": "music",
    "crypto": "coin",
    "ton": "gem",
    "finance": "chart_up",
    "chart": "chart_up",
    "market": "chart_up",
    "reminder": "calendar",
    "schedule": "calendar",
    "business": "briefcase",
    "dm": "briefcase",
    "study": "books",
    "notes": "note",
}


def create_topic(chat_id: int, name: str, icon_key: str = "", tag: str = "") -> dict:
    """Create an emoji-free Telegram Forum Topic with an optional text tag."""
    clean_tag = strip_all_emojis((tag or "").strip().strip("[]"))
    clean_name = strip_all_emojis(name or "New Topic")
    full_name = f"[{clean_tag}] {clean_name}" if (clean_tag and f"[{clean_tag.lower()}]" not in clean_name.lower()) else clean_name
    payload: dict = {"chat_id": chat_id, "name": full_name[:128]}
    res = _api_call("createForumTopic", payload)
    if res.get("ok") and isinstance(res.get("result"), dict):
        tid = res["result"].get("message_thread_id")
        final_name = res["result"].get("name", payload["name"])
        if tid:
            sync_save_topic_meta(chat_id, int(tid), final_name, tag=clean_tag, icon_key="")
        return {
            "ok": True,
            "message_thread_id": tid,
            "name": final_name,
            "tag": clean_tag,
            "icon_key": "",
        }
    return {"ok": False, "error": res.get("description", "Topics require threaded mode or forum supergroup.")}


def edit_topic(chat_id: int, message_thread_id: int, name: str = None, icon_key: str = None, tag: str = "") -> dict:
    clean_tag = strip_all_emojis((tag or "").strip().strip("[]"))
    payload: dict = {"chat_id": chat_id, "message_thread_id": int(message_thread_id)}
    if name:
        clean_name = strip_all_emojis(name)
        full_name = f"[{clean_tag}] {clean_name}" if (clean_tag and f"[{clean_tag.lower()}]" not in clean_name.lower()) else clean_name
        payload["name"] = full_name[:128]
    res = _api_call("editForumTopic", payload)
    if res.get("ok") and name:
        sync_save_topic_meta(chat_id, int(message_thread_id), payload["name"], tag=clean_tag, icon_key="")
    return {"ok": bool(res.get("ok")), "error": res.get("description", "")}


_QUESTION_THEMES = (
    (re.compile(r"(?:@[a-zA-Z0-9_]{4,}|t\.me/|\b(?:profile|derson|person|details|whois|pm|pms|dm|dms|acc|account)\b)", re.I),
     {"reaction": "🔎", "icon_key": "search", "stage": "Inspecting account & public profile data...", "done_reaction": "✨"}),
    (re.compile(r"\b(chart|analytic|technical|rsi|macd|adx|support|resistance|pivot|bollinger|candlestick|nifty|sensex|gram|toncoin|ton|btc|eth|sol|crypto|stock|market)\b", re.I),
     {"reaction": "📊", "icon_key": "search", "stage": "Analyzing live market data & technicals...", "done_reaction": "✨"}),
    (re.compile(r"(https?://|\b[a-z0-9-]+\.(?:com|net|org|io|ai|pro|dev|cc|eu\.cc|xyz|co|in|app|me|pto)\b|\b(?:domain|dns|website|site|webpage|url|link)\b)", re.I),
     {"reaction": "🌐", "icon_key": "globe", "stage": "Inspecting domain, DNS & live site...", "done_reaction": "✨"}),
    (re.compile(r"\b(table|compare|comparison|breakdown|matrix|rows|columns|summary|summarize|overview)\b", re.I),
     {"reaction": "📊", "icon_key": "search", "stage": "Analyzing data & building table...", "done_reaction": "✨"}),
    (re.compile(r"\b(code|python|js|typescript|html|css|sql|bug|error|fix|debug|script|function|api|fastapi|react)\b", re.I),
     {"reaction": "💻", "icon_key": "code", "stage": "Analyzing code & crafting solution...", "done_reaction": "🔥"}),
    (re.compile(r"\b(draw|image|photo|picture|art|logo|render|wallpaper|generate image|sketch)\b", re.I),
     {"reaction": "🎨", "icon_key": "art", "stage": "Composing high-res artwork...", "done_reaction": "🎉"}),
    (re.compile(r"\b(youtube|youtu\.be|instagram|tiktok|terabox|download|reel|shorts|video)\b", re.I),
     {"reaction": "🎬", "icon_key": "rocket", "stage": "Fetching media stream...", "done_reaction": "🔥"}),
    (re.compile(r"\b(remind|schedule|alarm|daily|tomorrow|briefing|timer)\b", re.I),
     {"reaction": "⏰", "icon_key": "bell", "stage": "Scheduling timeline...", "done_reaction": "👍"}),
    (re.compile(r"\b(wallet|stars|xtr|balance|price|rate|usd|inr|gold|silver|forex)\b", re.I),
     {"reaction": "💎", "icon_key": "wallet", "stage": "Checking live market & wallet...", "done_reaction": "🔥"}),
    (re.compile(r"\b(search|sea+rch|news|latest|today|weather|forecast|trending|update|current|2026|2027|research|find|check)\b", re.I),
     {"reaction": "🔍", "icon_key": "search", "stage": "Searching the live web...", "done_reaction": "✨"}),
)


def pick_question_theme(query: str) -> dict:
    """Dynamically pick reaction emoji, AIActions icon, and animated stage text per question."""
    q = (query or "").strip()
    for pattern, theme in _QUESTION_THEMES:
        if pattern.search(q):
            return dict(theme)
    return {"reaction": "✨", "icon_key": "think", "stage": "Thinking...", "done_reaction": "👍"}


def send_rich_draft(
    chat_id: int,
    draft_id: int,
    html_text: str,
    can_stop: bool = True,
    message_thread_id: int = None,
) -> bool:
    global _CUSTOM_EMOJI_SUPPORTED
    if not chat_id or int(chat_id) < 0:
        return False
    payload: dict = {
        "chat_id": chat_id,
        "draft_id": max(1, int(draft_id)),
        "rich_message": {"html": _prepare_rich_html(html_text, draft_mode=True)[:32000]},
        "can_stop": bool(can_stop),
        "keep_on_stop": True,
    }
    if message_thread_id:
        payload["message_thread_id"] = int(message_thread_id)
    res = _api_call("sendRichMessageDraft", payload)
    if not res.get("ok") and any(k in res.get("description", "").lower() for k in ("custom_emoji_invalid", "document_invalid", "tg-emoji")):
        _CUSTOM_EMOJI_SUPPORTED = False
        payload["rich_message"] = {
            "html": strip_tg_emoji(_prepare_rich_html(html_text, draft_mode=True))[:32000]
        }
        res = _api_call("sendRichMessageDraft", payload)
    return bool(res.get("ok"))


def send_message_draft(chat_id: int, draft_id: int, text: str, message_thread_id: int = None) -> bool:
    return send_rich_draft(chat_id, draft_id, text, can_stop=True, message_thread_id=message_thread_id)


class _DictMsg:
    def __init__(self, data: dict):
        self.message_id = data.get("message_id", 0)
        self.raw = data


def send_rich(
    bot,
    chat_id: int,
    text: str,
    reply_to: int = None,
    reply_markup=None,
    business_connection_id: str = None,
    message_thread_id: int = None,
    effect_key: str = None,
):
    """Send a sanitized Bot API 10.x Rich Message with verified premium emoji."""
    global _CUSTOM_EMOJI_SUPPORTED
    rich_html = _prepare_rich_html(text)

    payload: dict = {
        "chat_id": chat_id,
        "rich_message": {"html": rich_html[:32000]},
    }
    if message_thread_id:
        payload["message_thread_id"] = int(message_thread_id)
    if reply_to:
        payload["reply_parameters"] = {"message_id": int(reply_to), "allow_sending_without_reply": True}
    if business_connection_id:
        payload["business_connection_id"] = business_connection_id
    mk = _serialize_markup(reply_markup)
    if mk:
        payload["reply_markup"] = mk

    res = _api_call("sendRichMessage", payload)
    if res.get("ok"):
        return _DictMsg(res.get("result", {}))

    desc = (res.get("description") or "").lower()

    if ("reply" in desc or "replied" in desc) and "reply_parameters" in payload:
        payload.pop("reply_parameters", None)
        res_rep = _api_call("sendRichMessage", payload)
        if res_rep.get("ok"):
            return _DictMsg(res_rep.get("result", {}))
        desc = (res_rep.get("description") or "").lower()

    if any(k in desc for k in ("custom_emoji_invalid", "document_invalid", "icon_custom_emoji", "tg-emoji")):
        if not business_connection_id:
            _CUSTOM_EMOJI_SUPPORTED = False
        payload["rich_message"] = {"html": strip_tg_emoji(rich_html)[:32000]}
        mk_clean = _serialize_markup(reply_markup, strip_icons=True)
        if mk_clean:
            payload["reply_markup"] = mk_clean
        res2 = _api_call("sendRichMessage", payload)
        if res2.get("ok"):
            return _DictMsg(res2.get("result", {}))
        desc = (res2.get("description") or "").lower()

    if "style" in desc or "button" in desc:
        if mk:
            for row in payload.get("reply_markup", {}).get("inline_keyboard", []):
                for b in row:
                    b.pop("style", None)
                    b.pop("icon_custom_emoji_id", None)
        res3 = _api_call("sendRichMessage", payload)
        if res3.get("ok"):
            return _DictMsg(res3.get("result", {}))

    classic = strip_tg_emoji(to_classic_html(rich_html))[:4096]
    kwargs: dict = {"parse_mode": "HTML", "disable_web_page_preview": True}
    if message_thread_id and "message_thread_id" in payload:
        kwargs["message_thread_id"] = int(message_thread_id)
    if reply_to and "reply_parameters" in payload:
        kwargs["reply_to_message_id"] = reply_to
    if mk:
        kwargs["reply_markup"] = _dict_to_telebot_markup(mk)
    if business_connection_id:
        kwargs["business_connection_id"] = business_connection_id

    if bot is None:
        raw_p: dict = {"chat_id": chat_id, "text": classic, "parse_mode": "HTML", "disable_web_page_preview": True}
        if message_thread_id and "message_thread_id" in payload:
            raw_p["message_thread_id"] = int(message_thread_id)
        if reply_to and "reply_parameters" in payload:
            raw_p["reply_to_message_id"] = int(reply_to)
        if mk:
            raw_p["reply_markup"] = _serialize_markup(reply_markup, strip_icons=True)
        if business_connection_id:
            raw_p["business_connection_id"] = business_connection_id
        r_sm = _api_call("sendMessage", raw_p)
        if r_sm.get("ok"):
            return _DictMsg(r_sm.get("result", {}))
        return None

    try:
        return bot.send_message(chat_id, classic, **kwargs)
    except Exception as exc:
        err_s = str(exc).lower()
        if ("reply" in err_s or "replied" in err_s) and "reply_to_message_id" in kwargs:
            kwargs.pop("reply_to_message_id", None)
        try:
            return bot.send_message(chat_id, classic, **kwargs)
        except Exception:
            kwargs.pop("parse_mode", None)
            plain = re.sub(r"<[^>]+>", "", classic)
            return bot.send_message(chat_id, plain[:4096], **kwargs)


def send_ephemeral_rich(
    bot,
    callback_query_id: str = "",
    text: str = "",
    chat_id: int = None,
    reply_markup=None,
    replace: bool = False,
    receiver_user_id: int = None,
    reply_to: int = None,
):
    """Send a Bot API 10.x Ephemeral Rich Message visible only to the target user or button clicker."""
    if not callback_query_id and not (chat_id and receiver_user_id):
        return send_rich(bot, chat_id, text, reply_to=reply_to, reply_markup=reply_markup) if chat_id else None
    rich_html = _prepare_rich_html(text)
    eph_params: dict = {}
    if callback_query_id:
        eph_params["callback_query_id"] = str(callback_query_id)
        eph_params["replace_callback_query_message"] = bool(replace)
    if receiver_user_id:
        eph_params["receiver_user_id"] = int(receiver_user_id)
    payload: dict = {
        "rich_message": {"html": rich_html[:32000]},
        "ephemeral_message_parameters": eph_params,
    }
    if chat_id:
        payload["chat_id"] = int(chat_id)
    if reply_to:
        payload["reply_parameters"] = {"message_id": int(reply_to), "allow_sending_without_reply": True}
    mk = _serialize_markup(reply_markup)
    if mk:
        payload["reply_markup"] = mk
    res = _api_call("sendRichMessage", payload)
    if res.get("ok"):
        return _DictMsg(res.get("result", {}))
    if chat_id:
        return send_rich(bot, chat_id, text, reply_to=reply_to, reply_markup=reply_markup)
    return None


def edit_rich(
    bot,
    chat_id: int,
    message_id: int,
    text: str,
    reply_markup=None,
    business_connection_id: str = None,
    force_rich_only: bool = False,
):
    global _CUSTOM_EMOJI_SUPPORTED
    rich_html = _prepare_rich_html(text)

    payload: dict = {
        "chat_id": chat_id,
        "message_id": int(message_id),
        "rich_message": {"html": rich_html[:32000]},
    }
    if business_connection_id:
        payload["business_connection_id"] = business_connection_id
    mk = _serialize_markup(reply_markup)
    if mk:
        payload["reply_markup"] = mk

    res = _api_call("editMessageText", payload)
    if res.get("ok"):
        return _DictMsg(res.get("result", {})) if isinstance(res.get("result"), dict) else True

    desc = (res.get("description") or "").lower()
    if "message is not modified" in desc:
        return True

    if any(k in desc for k in ("custom_emoji_invalid", "document_invalid", "icon_custom_emoji", "tg-emoji")):
        if not business_connection_id:
            _CUSTOM_EMOJI_SUPPORTED = False
        payload["rich_message"] = {"html": strip_tg_emoji(rich_html)[:32000]}
        mk_clean = _serialize_markup(reply_markup, strip_icons=True)
        if mk_clean:
            payload["reply_markup"] = mk_clean
        res2 = _api_call("editMessageText", payload)
        if res2.get("ok") or "message is not modified" in (res2.get("description") or "").lower():
            return _DictMsg(res2.get("result", {})) if isinstance(res2.get("result"), dict) else True
        desc = (res2.get("description") or "").lower()

    if "style" in desc or "button" in desc:
        if mk:
            for row in payload.get("reply_markup", {}).get("inline_keyboard", []):
                for b in row:
                    b.pop("style", None)
                    b.pop("icon_custom_emoji_id", None)
        res3 = _api_call("editMessageText", payload)
        if res3.get("ok") or "message is not modified" in (res3.get("description") or "").lower():
            return _DictMsg(res3.get("result", {})) if isinstance(res3.get("result"), dict) else True

    if force_rich_only:
        return None

    classic = strip_tg_emoji(to_classic_html(rich_html))[:4096]
    classic_payload: dict = {
        "chat_id": chat_id,
        "message_id": int(message_id),
        "text": classic,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    if business_connection_id:
        classic_payload["business_connection_id"] = business_connection_id
    if mk:
        classic_payload["reply_markup"] = _serialize_markup(reply_markup, strip_icons=True)
    res_cls = _api_call("editMessageText", classic_payload)
    if res_cls.get("ok") or "message is not modified" in (res_cls.get("description") or "").lower():
        return _DictMsg(res_cls.get("result", {})) if isinstance(res_cls.get("result"), dict) else True

    if bot is None:
        return None
    kwargs: dict = {"parse_mode": "HTML", "disable_web_page_preview": True}
    if reply_markup is not None:
        kwargs["reply_markup"] = _dict_to_telebot_markup(_serialize_markup(reply_markup, strip_icons=True))
    try:
        return bot.edit_message_text(classic, chat_id, message_id, **kwargs)
    except Exception:
        return None


def send_widget(
    bot,
    chat_id: int,
    widget_html: str,
    height: int = 215,
    caption: str = "",
    reply_markup=None,
    fallback_rich_html: str = "",
    message_thread_id: int = None,
):
    if int(chat_id) > 0:
        payload: dict = {
            "chat_id": chat_id,
            "html": widget_html[:32768],
            "height": max(50, min(600, int(height))),
            "allow_queries": True,
        }
        if message_thread_id:
            payload["message_thread_id"] = int(message_thread_id)
        if caption:
            payload["caption"] = strip_tg_emoji(caption)[:1024]
            payload["parse_mode"] = "HTML"
        mk = _serialize_markup(reply_markup)
        if mk:
            payload["reply_markup"] = mk
        res = _api_call("sendWidget", payload)
        if res.get("ok"):
            return _DictMsg(res.get("result", {}))

    return send_rich(
        bot,
        chat_id,
        fallback_rich_html or caption or "Kizora AI",
        reply_markup=reply_markup,
        message_thread_id=message_thread_id,
    )


def _dict_to_telebot_markup(mk_dict: dict | None):
    if not mk_dict:
        return None
    from telebot.types import CopyTextButton, InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo
    kb = InlineKeyboardMarkup()
    for row in mk_dict.get("inline_keyboard", []):
        btns = []
        for item in row:
            kw = {}
            if "callback_data" in item:
                kw["callback_data"] = item["callback_data"]
            elif "url" in item:
                kw["url"] = item["url"]
            elif "web_app" in item:
                kw["web_app"] = WebAppInfo(**item["web_app"])
            elif "copy_text" in item:
                kw["copy_text"] = CopyTextButton(**item["copy_text"])
            if item.get("icon_custom_emoji_id"):
                kw["icon_custom_emoji_id"] = item["icon_custom_emoji_id"]
            if item.get("style") in ("primary", "success", "danger"):
                kw["style"] = item["style"]
            btns.append(InlineKeyboardButton(item["text"], **kw))
        if btns:
            kb.row(*btns)
    return kb


def build_kizora_hub_widget(name: str, plan: str, model_label: str, credits: int, private_on: bool) -> str:
    mascot_path = Path(__file__).resolve().parents[1] / "assets" / "kizora_mascot.png"
    mascot_data = base64.b64encode(mascot_path.read_bytes()).decode("ascii")
    name = html.escape(str(name or "there"), quote=True)
    plan = html.escape(str(plan or "free"), quote=True)
    model_label = html.escape(str(model_label or "Kizora Pro"), quote=True)
    priv_pill = "ON" if private_on else "OFF"
    priv_col = "#ff375f" if private_on else "#30d158"
    return f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>
*{{box-sizing:border-box;margin:0;padding:0;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}}
body{{background:transparent;color:#f5f7ff;padding:3px}}
.card{{background:#111522;border:1px solid rgba(170,190,255,.16);border-radius:20px;padding:16px;color:#f5f7ff}}
.top{{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:15px}}
.logo{{display:flex;align-items:center;gap:12px;min-width:0}}
.avatar{{width:48px;height:48px;flex:0 0 48px;display:grid;place-items:center;border-radius:16px;background:#1a2440;border:1px solid rgba(112,157,255,.28);box-shadow:0 5px 18px rgba(22,112,255,.14)}}
.avatar img{{width:38px;height:38px;object-fit:contain;animation:mascot-float 3.2s ease-in-out infinite}}
.ttl{{font-size:16px;font-weight:720;letter-spacing:-.35px}}
.sub{{font-size:12px;color:#9da8c1;margin-top:3px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:180px}}
.pill{{font-size:10px;font-weight:650;padding:6px 9px;border-radius:999px;background:rgba(255,255,255,.05);color:{priv_col};border:1px solid rgba(255,255,255,.09);white-space:nowrap}}
.grid{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;margin-bottom:13px}}
.stat{{background:#171d2c;border:1px solid rgba(255,255,255,.06);border-radius:13px;padding:10px;min-width:0}}
.k{{font-size:10px;color:#9da8c1;margin-bottom:4px}}
.v{{font-size:12px;font-weight:680;color:#fff;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.caps{{display:flex;flex-wrap:wrap;gap:6px}}
.tag{{font-size:10px;padding:6px 9px;border-radius:9px;background:#19233a;color:#c9d8fa;border:1px solid rgba(123,158,230,.12)}}
@keyframes mascot-float{{0%,100%{{transform:translateY(0)}}50%{{transform:translateY(-3px)}}}}
@media(prefers-reduced-motion:reduce){{.avatar img{{animation:none}}}}
</style></head><body><div class="card">
<div class="top"><div class="logo"><div class="avatar"><img src="data:image/png;base64,{mascot_data}" alt="Kizora mascot"></div><div><div class="ttl">Kizora AI</div><div class="sub">Hi, {name}</div></div></div><div class="pill">Private {priv_pill}</div></div>
<div class="grid">
<div class="stat"><div class="k">Model</div><div class="v">{model_label}</div></div>
<div class="stat"><div class="k">Plan</div><div class="v">{plan.upper()}</div></div>
<div class="stat"><div class="k">Credits</div><div class="v">{int(credits or 0)}</div></div>
</div>
<div class="caps">
<span class="tag">⌕ Live Search</span><span class="tag">◈ Memory</span><span class="tag">✦ Image AI</span><span class="tag">↗ Connected Apps</span><span class="tag">◇ TON</span><span class="tag">◷ Reminders</span>
</div></div></body></html>"""


def enrich_rich_with_emojis(html_text: str, icon_key: str = "sparkle") -> str:
    """Ensure Rich HTML starts cleanly with the question-matched animated AIActions emoji."""
    s = (html_text or "").strip()
    if not s or not premium_emojis_enabled():
        return s
    if "<tg-emoji" in s[:160]:
        return s
    badge = pe(icon_key or "sparkle")
    if s.startswith("<h3>"):
        return re.sub(r"^<h3>", f"<h3>{badge} ", s, count=1)
    return f"{badge} {s}"


def extract_custom_emoji_ids(msg) -> list[str]:
    """Collect unique custom_emoji_ids from message entities, stickers, and replied-to messages."""
    found: list[str] = []

    def _collect(m):
        if not m:
            return
        for ent in (getattr(m, "entities", None) or []) + (getattr(m, "caption_entities", None) or []):
            if getattr(ent, "type", "") == "custom_emoji" and getattr(ent, "custom_emoji_id", None):
                cid = str(ent.custom_emoji_id)
                if cid not in found:
                    found.append(cid)
        st = getattr(m, "sticker", None)
        if st and getattr(st, "custom_emoji_id", None):
            cid = str(st.custom_emoji_id)
            if cid not in found:
                found.append(cid)

    _collect(msg)
    _collect(getattr(msg, "reply_to_message", None))
    return found[:12]


def inspect_custom_emojis(emoji_ids: list[str]) -> list[dict]:
    """Resolve metadata for Telegram custom emoji IDs via getCustomEmojiStickers."""
    if not emoji_ids:
        return []
    res = _api_call("getCustomEmojiStickers", {"custom_emoji_ids": emoji_ids[:20]})
    stickers = res.get("result") if res.get("ok") else []
    by_id = {str(s.get("custom_emoji_id")): s for s in (stickers or []) if isinstance(s, dict)}
    out: list[dict] = []
    for cid in emoji_ids:
        st = by_id.get(str(cid), {})
        fmt = "Animated (.TGS)" if st.get("is_animated") else ("Video (.WEBM)" if st.get("is_video") else "Static")
        out.append({
            "id": str(cid),
            "emoji": st.get("emoji") or "✨",
            "set_name": st.get("set_name") or "Unknown Pack",
            "format": fmt,
        })
    return out


def extract_sticker_details(msg) -> list[dict]:
    """Return reusable Telegram sticker identifiers from a message and its reply."""
    found = []
    seen = set()
    for candidate in (msg, getattr(msg, "reply_to_message", None)):
        sticker = getattr(candidate, "sticker", None) if candidate else None
        if not sticker:
            continue
        file_id = str(getattr(sticker, "file_id", "") or "")
        unique_id = str(getattr(sticker, "file_unique_id", "") or "")
        key = unique_id or file_id
        if not file_id or key in seen:
            continue
        seen.add(key)
        found.append({
            "file_id": file_id,
            "file_unique_id": unique_id,
            "set_name": str(getattr(sticker, "set_name", "") or "")[:64],
            "emoji": str(getattr(sticker, "emoji", "") or "")[:8],
            "file_size": int(getattr(sticker, "file_size", 0) or 0),
            "is_animated": bool(getattr(sticker, "is_animated", False)),
            "is_video": bool(getattr(sticker, "is_video", False)),
            "file_name": str(getattr(sticker, "file_name", "") or "")[:96],
        })
    return found[:2]


def build_sticker_inspector_card(details: list[dict]) -> tuple[str, dict | None]:
    if not details:
        return "<p>Reply to a sticker and ask for its ID or download.</p>", None
    rows = []
    buttons = []
    for idx, item in enumerate(details[:2], start=1):
        file_id = str(item.get("file_id") or "")
        unique_id = str(item.get("file_unique_id") or "")
        pack = str(item.get("set_name") or "Not part of a public set")
        kind = "Video" if item.get("is_video") else ("Animated" if item.get("is_animated") else "Static")
        rows.append(
            "<tr>"
            f"<td>{idx}</td><td><code>{html.escape(file_id)}</code></td>"
            f"<td><code>{html.escape(unique_id)}</code></td>"
            f"<td>{html.escape(pack)}</td><td>{kind}</td>"
            "</tr>"
        )
        buttons.append({
            "text": f"Copy sticker ID {idx}",
            "copy_text": file_id,
            "style": "primary",
        })
    body = (
        "<h3>Sticker details</h3>"
        "<table bordered striped><tr><th>#</th><th>Reusable file ID</th>"
        "<th>Unique ID</th><th>Sticker set</th><th>Format</th></tr>"
        f"{''.join(rows)}</table>"
        "<footer>The reusable file ID works with this bot; the unique ID cannot be used to send the sticker.</footer>"
    )
    return body, buttons_from_tool_specs(buttons, include_feedback=False)


def build_emoji_inspector_card(details: list[dict]) -> tuple[str, dict | None]:
    """Render a plain-text custom emoji ID card without decorative emoji."""
    if not details:
        return "<p>Reply to a custom emoji and ask for its ID.</p>", feedback_markup()
    rows_html = "".join(
        f"<tr>"
        f"<td><code>{d['id']}</code></td>"
        f"<td>{d['set_name']}</td>"
        f"<td>{d['format']}</td>"
        f"</tr>"
        for d in details[:10]
    )
    html_msg = (
        "<h3>Custom Emoji Inspector</h3>\n"
        f"<table bordered striped compact>"
        f"<tr><th>Emoji ID</th><th>Pack</th><th>Type</th></tr>"
        f"{rows_html}</table>\n"
        f"<footer>Tap Copy ID below or copy directly from the table.</footer>"
    )
    copy_btns = [{"text": f"Copy ID {idx}", "copy_text": d["id"], "style": "primary"} for idx, d in enumerate(details[:4], start=1)]
    return html_msg, buttons_from_tool_specs(copy_btns, include_feedback=False)


def feedback_row() -> list[dict]:
    return [
        btn("👍", callback_data="kizora_fb_up"),
        btn("👎", callback_data="kizora_fb_down"),
    ]


def feedback_markup() -> dict:
    return rows_markup([feedback_row()])


_EXACT_VALID_CBS = {
    "menu_newchat", "menu_sub", "menu_status", "menu_lang", "menu_help",
    "menu_persona", "menu_back", "menu_admin", "menu_dl", "menu_game",
    "kizora_widget", "kizora_models", "kizora_wallet", "kizora_stars",
    "kizora_memory", "kizora_memory_clear", "kizora_schedules",
    "kizora_toggle_private", "kizora_fb_up", "kizora_fb_down",
    "mira_models", "mira_wallet", "mira_stars", "mira_memory",
    "mira_memory_clear", "mira_schedules", "mira_toggle_private",
    "game_start", "fsub_verify",
}

_VALID_PARAM_PREFIXES = (
    "set_model_auto:", "set_persona_", "ton_net_", "buy_", "star_buy_",
    "bizmode_", "kact_", "cb_lang_",
)


def _is_valid_callback(cb: str) -> bool:
    if not cb or len(cb.encode("utf-8", "ignore")) > 64:
        return False
    if cb in _EXACT_VALID_CBS:
        return True
    return cb.startswith(_VALID_PARAM_PREFIXES)


def _normalize_btn_url(raw_url: str | None) -> str | None:
    if not raw_url:
        return None
    u = str(raw_url).strip()
    if not u:
        return None
    if u.startswith(("https://", "http://", "tg://", "ton://")):
        return u
    if u.startswith("t.me/") or re.match(r"^[a-z0-9-]+(?:\.[a-z]{2,10})+(?:/.*)?$", u, re.I):
        return f"https://{u}"
    return None


def _infer_button_emoji_key(label: str) -> str | None:
    low = (label or "").lower()
    if any(k in low for k in ("star", "xtr", "pro", "ultra", "basic", "plan", "upgrade", "vip")):
        return "crown" if "ultra" in low else "star"
    if any(k in low for k in ("chart", "analytic", "technical", "weekly", "market", "rsi", "trend")):
        return "chart_up"
    if any(k in low for k in ("search", "web", "lookup", "inspect", "whois", "check")):
        return "search"
    if any(k in low for k in ("site", "open ", "url", "channel", "link", "domain")):
        return "globe"
    if any(k in low for k in ("code", "script", "debug", "api", "fix")):
        return "laptop"
    if any(k in low for k in ("ton", "wallet", "balance", "transfer")):
        return "gem"
    if any(k in low for k in ("remind", "schedule", "daily", "timer")):
        return "calendar"
    if any(k in low for k in ("pdf", "file", "export", "download")):
        return "note"
    if any(k in low for k in ("img", "image", "photo", "pic", "video")):
        return "video" if "video" in low else "art"
    if any(k in low for k in ("copy",)):
        return "sparkle"
    return "sparkle" if low else None


def answer_guest_query(
    guest_query_id: str,
    rich_html: str,
    title: str = "Kizora AI",
    reply_markup=None,
) -> dict:
    """Reply directly to a Telegram Bot API 10.x guest_message via answerGuestQuery."""
    clean_html = _prepare_rich_html(rich_html)
    article: dict = {
        "type": "article",
        "id": f"kizora_g_{int(time.time() * 1000) % 9999999}",
        "title": title[:64] or "Kizora AI",
        "input_message_content": {"rich_message": {"html": clean_html[:32000]}},
    }
    mk = _serialize_markup(reply_markup)
    if mk:
        article["reply_markup"] = mk
    res = _api_call("answerGuestQuery", {"guest_query_id": guest_query_id, "result": article})
    if not res.get("ok") and "rich_message" in str(res.get("description", "")).lower():
        classic = strip_tg_emoji(to_classic_html(clean_html))[:4096]
        article["input_message_content"] = {
            "message_text": classic,
            "parse_mode": "HTML",
            "link_preview_options": {"is_disabled": True},
        }
        res = _api_call("answerGuestQuery", {"guest_query_id": guest_query_id, "result": article})
    return res


def edit_inline_rich(inline_message_id: str, rich_html: str, reply_markup=None) -> bool:
    """Edit a Bot API 10.x guest/inline Rich message in place by inline_message_id."""
    if not inline_message_id:
        return False
    clean_html = _prepare_rich_html(rich_html)
    payload: dict = {
        "inline_message_id": inline_message_id,
        "rich_message": {"html": clean_html[:32000]},
    }
    mk = _serialize_markup(reply_markup)
    if mk:
        payload["reply_markup"] = mk
    res = _api_call("editMessageText", payload)
    if res.get("ok"):
        return True
    desc = (res.get("description") or "").lower()
    if "message is not modified" in desc:
        return True
    if any(k in desc for k in ("custom_emoji", "icon_custom_emoji", "tg-emoji", "style")):
        payload["rich_message"] = {"html": strip_tg_emoji(clean_html)[:32000]}
        mk2 = _serialize_markup(reply_markup, strip_icons=True)
        if mk2:
            for row in mk2.get("inline_keyboard", []):
                for b in row:
                    b.pop("style", None)
            payload["reply_markup"] = mk2
        res = _api_call("editMessageText", payload)
        if res.get("ok"):
            return True
    classic = strip_tg_emoji(to_classic_html(clean_html))[:4096]
    fb_payload: dict = {
        "inline_message_id": inline_message_id,
        "text": classic,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    if mk:
        fb_payload["reply_markup"] = _serialize_markup(reply_markup, strip_icons=True)
    res2 = _api_call("editMessageText", fb_payload)
    return bool(res2.get("ok"))


def buttons_from_tool_specs(specs: list[dict] | None, include_feedback: bool = False, uid: int = 0):
    """Build a compact 2-per-row Bot API 10.x Rich InlineKeyboardMarkup with guaranteed working callbacks."""
    clean: list[dict] = []
    seen: set[str] = set()
    for sp in (specs or [])[:6]:
        txt = str(sp.get("text") or "").strip()
        if not txt or txt in seen:
            continue
        seen.add(txt)
        cb = str(sp.get("callback_data") or "").strip() or None
        url = _normalize_btn_url(sp.get("url"))
        cp = str(sp.get("copy_text") or "").strip() or None
        if cp and len(cp) > 256:
            cp = cp[:256]
        prompt_action = sp.get("prompt")
        if prompt_action and not url and not cp:
            cb = sync_save_action_token(uid or 0, {"action": "run_prompt", "prompt": str(prompt_action)[:500]})
        elif cb and not _is_valid_callback(cb) and not url and not cp:
            cb = sync_save_action_token(uid or 0, {"action": "run_prompt", "prompt": str(prompt_action or txt)[:500]})
        elif not cb and not url and not cp:
            cb = sync_save_action_token(uid or 0, {"action": "run_prompt", "prompt": txt[:500]})
        clean.append(
            btn(
                txt,
                url=url,
                callback_data=cb,
                style=sp.get("style"),
                copy_text=cp,
                emoji_key=sp.get("emoji_key") or _infer_button_emoji_key(txt),
            )
        )
    rows = [clean[i : i + 2] for i in range(0, len(clean), 2)] if clean else []
    if include_feedback:
        rows.append(feedback_row())
    return rows_markup(rows) if rows else None


_THINKING_TRIGGER_RE = re.compile(
    r"(https?://|\b[a-z0-9-]+\.(?:com|net|org|io|ai|pro|dev|cc|eu\.cc|xyz|co|in|app|me|pto)\b|"
    r"\b(?:search|sea+rch|latest|news|weather|table|compare|pdf|script|debug|generate\s+image|"
    r"analyze|analysis|analytic|research|chart|technical|levels?|support|resistance|rsi|macd|adx|"
    r"bollinger|pivot|ton|toncoin|gram|btc|bitcoin|eth|sol|solana|crypto|stock|nifty|sensex|"
    r"price|rate|market|forecast|explain|audit|check)\b)",
    re.I,
)


def should_show_thinking(query: str) -> bool:
    """Keep routine chat quiet; show a compact progress card for longer or action-oriented requests."""
    q = (query or "").strip()
    if not q or q.startswith("/"):
        return False
    return len(q.split()) >= 6 or bool(re.search(
        r"\b(?:search|research|market|chart|technical|ohlcv|rsi|macd|price|analy[sz]e|check|find|show|send|create|generate|"
        r"download|schedule|remind|wallet|balance|transfer|profile|telegram|pms?|dms?|"
        r"photos?|pictures?|pics?|images?|videos?|poll|quiz|pdf|file|channel|posts?|bhej(?:o)?|karo|kro|bana(?:o)?|"
        r"dhundho|khojo|nikaalo|dikhao|bhejo)\b",
        q,
        re.I,
    ))


class AnimatedThinkingCard:
    """Native Bot API 10.x <tg-thinking> draft streaming in PM/Topics + Rich in-place edit in Groups/Business PMs."""

    def __init__(
        self,
        bot,
        chat_id: int,
        reply_to: int = None,
        business_connection_id: str = None,
        message_thread_id: int = None,
        icon_key: str = "think",
        enabled: bool = True,
        minimal_mode: bool = False,
    ):
        self.bot = bot
        self.chat_id = chat_id
        self.reply_to = reply_to
        self.business_connection_id = business_connection_id
        self.message_thread_id = message_thread_id
        self.icon_key = icon_key or "think"
        self.enabled = bool(enabled)
        self.minimal_mode = bool(minimal_mode)
        self.draft_id = max(1, int((reply_to or time.time()) % 2147483647))
        self._lock = threading.RLock()
        self._using_draft: bool = False
        self._msg_id: int = 0
        self._done: bool = False
        self._stages: list[str] = []
        self._last_edit: float = 0.0
        self._last_rendered: str = ""

    def _render_thinking_html(self, draft_mode: bool = False) -> str:
        if self.minimal_mode:
            body = "Working on it..."
        else:
            active = self._stages[-1].lstrip("✓› ").strip() if self._stages else "Working on it..."
            body = html.escape(active)
        if draft_mode:
            return f"<tg-thinking>{body}</tg-thinking>"
        return f"<i>{pe(self.icon_key or 'sparkle')} {body}</i>"

    @property
    def was_stopped(self) -> bool:
        return bool(self._using_draft and is_draft_stopped(self.chat_id, self.draft_id))

    def _edit_thinking_now(self, force: bool = False):
        with self._lock:
            if self._done or not self.enabled or self.was_stopped:
                return
            if not self._using_draft and not self._msg_id:
                return
            now = time.time()
            if not force and (now - self._last_edit) < (0.8 if self._using_draft else 1.1):
                return
            html_body = self._render_thinking_html(draft_mode=self._using_draft)
            if html_body == self._last_rendered:
                return
            self._last_edit = now
            self._last_rendered = html_body
            use_draft = self._using_draft
            msg_id = self._msg_id
        if use_draft:
            if is_draft_stopped(self.chat_id, self.draft_id):
                return
            send_rich_draft(
                self.chat_id,
                self.draft_id,
                html_body,
                can_stop=True,
                message_thread_id=self.message_thread_id,
            )
        elif msg_id:
            edit_rich(
                self.bot,
                self.chat_id,
                msg_id,
                html_body,
                business_connection_id=self.business_connection_id,
                force_rich_only=True,
            )

    def start(self, label: str = "Thinking...", icon_key: str = None):
        if not self.enabled:
            return
        with self._lock:
            if self._done:
                return
            if icon_key:
                self.icon_key = icon_key
            self._stages = [label.strip() or "Thinking..."]
            can_try_draft = bool(not self.business_connection_id and int(self.chat_id or 0) > 0)

        if can_try_draft:
            draft_html = self._render_thinking_html(draft_mode=True)
            ok = send_rich_draft(
                self.chat_id,
                self.draft_id,
                draft_html,
                can_stop=True,
                message_thread_id=self.message_thread_id,
            )
            if ok:
                with self._lock:
                    self._using_draft = True
                    self._last_rendered = draft_html
                    self._last_edit = time.time()
                return

        init_html = self._render_thinking_html(draft_mode=False)
        with self._lock:
            self._last_rendered = init_html
            self._last_edit = time.time()
        sent = send_rich(
            self.bot,
            self.chat_id,
            init_html,
            reply_to=self.reply_to,
            business_connection_id=self.business_connection_id,
            message_thread_id=self.message_thread_id,
        )
        msg_id = int(getattr(sent, "message_id", 0) or 0)
        with self._lock:
            self._msg_id = msg_id

    def update(self, stage_label: str, icon_key: str = None):
        if not self.enabled or self._done or self.minimal_mode:
            return
        stage = (stage_label or "").strip()
        if not stage:
            return
        is_new_stage = False
        with self._lock:
            if self._done:
                return
            if icon_key:
                self.icon_key = icon_key
            if not self._stages or self._stages[-1] != stage:
                self._stages.append(stage)
                is_new_stage = True
        self._edit_thinking_now(force=is_new_stage)

    def stream_finish(
        self,
        final_html: str,
        footer_html: str = "",
        reply_markup=None,
        effect_key: str = None,
        suppress_response: bool = False,
    ):
        stopped = self.was_stopped
        with self._lock:
            self._done = True
            msg_id = self._msg_id
            using_draft = self._using_draft
        if suppress_response:
            if msg_id:
                if self.business_connection_id:
                    _api_call("deleteBusinessMessages", {
                        "business_connection_id": self.business_connection_id,
                        "message_ids": [msg_id],
                    })
                else:
                    _api_call("deleteMessage", {"chat_id": self.chat_id, "message_id": msg_id})
            return
        if stopped and using_draft and not self.business_connection_id and int(self.chat_id or 0) > 0:
            # User tapped Stop while generating draft — keep partial notice clean without overriding Stop
            return
        rich = strip_leading_emojis(sanitize_rich_html(final_html))
        full_text = f"{rich}\n\n<footer>{footer_html}</footer>".strip() if footer_html else rich

        if using_draft and not self.business_connection_id and int(self.chat_id or 0) > 0:
            send_rich(
                self.bot,
                self.chat_id,
                full_text,
                reply_to=self.reply_to,
                reply_markup=reply_markup,
                message_thread_id=self.message_thread_id,
                effect_key=effect_key,
            )
            return

        # When a full-screen effect is chosen on a message-edited bubble, replace cleanly with a fresh sent message
        if msg_id and effect_key and not self.business_connection_id and int(self.chat_id or 0) > 0:
            _api_call("deleteMessage", {"chat_id": self.chat_id, "message_id": msg_id})
            send_rich(
                self.bot,
                self.chat_id,
                full_text,
                reply_to=self.reply_to,
                reply_markup=reply_markup,
                business_connection_id=self.business_connection_id,
                message_thread_id=self.message_thread_id,
                effect_key=effect_key,
            )
            return

        if msg_id:
            edited = edit_rich(
                self.bot,
                self.chat_id,
                msg_id,
                full_text,
                reply_markup=reply_markup,
                business_connection_id=self.business_connection_id,
                force_rich_only=False,
            )
            if edited:
                return
            if not self.business_connection_id and self.chat_id:
                _api_call("deleteMessage", {"chat_id": self.chat_id, "message_id": msg_id})

        send_rich(
            self.bot,
            self.chat_id,
            full_text,
            reply_to=self.reply_to,
            reply_markup=reply_markup,
            business_connection_id=self.business_connection_id,
            message_thread_id=self.message_thread_id,
            effect_key=effect_key,
        )
