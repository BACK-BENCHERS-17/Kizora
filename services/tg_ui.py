"""Telegram Bot API 10.x Rich UI Engine: sendRichMessage, sendRichMessageDraft, sendWidget, colored buttons & AI custom emojis."""

import os
import re
import time
import httpx

import config
from models.db import sync_get_config, sync_set_config

_TG_HTTP = httpx.Client(
    timeout=12.0,
    limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
)

# Official Telegram AIActions pack (https://t.me/addemoji/AIActions) + clean iOS-style Unicode fallbacks
AI_EMOJIS = {
    "sparkle": ("5535034915403333642", "✨"),
    "think":   ("5534958190107557910", "🧠"),
    "search":  ("5535088426400874513", "🔍"),
    "bolt":    ("5537353471893700616", "⚡"),
    "globe":   ("5535365052359507996", "🌐"),
    "code":    ("5537244684667060232", "⌘"),
    "art":     ("5537511986251694100", "🎨"),
    "rocket":  ("5535248817659576336", "🚀"),
    "lock":    ("5537230721728380949", "🔒"),
    "wallet":  ("5537207975581581325", "💎"),
    "star":    ("5537676191441354763", "⭐"),
    "bell":    ("5535457114983497745", "⏰"),
    "check":   ("5537346136089559052", "✅"),
    "robot":   ("5535151270362349597", "✦"),
    "brain":   ("5537651753077440526", "🧠"),
    "apps":    ("5535007320238456850", "📱"),
}

_TG_EMOJI_RE = re.compile(r"<tg-emoji[^>]*>(.*?)</tg-emoji>", re.S | re.I)
_TG_THINK_RE = re.compile(r"</?tg-thinking>", re.I)


def premium_emojis_enabled() -> bool:
    env_flag = os.getenv("PREMIUM_EMOJI_ENABLED", "").strip().lower()
    if env_flag in ("0", "false", "no"):
        return False
    if env_flag in ("1", "true", "yes"):
        return True
    val = sync_get_config("premium_emoji_enabled")
    return True if val is None else bool(val)


def set_premium_emojis_enabled(enabled: bool):
    sync_set_config("premium_emoji_enabled", bool(enabled))


def pe(name: str, fallback: str = "") -> str:
    """Return an official AIActions <tg-emoji> tag with iOS-clean fallback."""
    emoji_id, default_fb = AI_EMOJIS.get(name, ("", fallback or "✦"))
    fb = fallback or default_fb
    if emoji_id and premium_emojis_enabled():
        return f'<tg-emoji emoji-id="{emoji_id}">{fb}</tg-emoji>'
    return fb


def strip_tg_emoji(html_text: str) -> str:
    return _TG_EMOJI_RE.sub(r"\1", html_text or "")


def sanitize_rich_html(text: str) -> str:
    """Sanitize text for Bot API 10.x Rich HTML (supports headings, lists, tables, details, expandable quotes)."""
    if not text:
        return ""
    # Convert accidental Markdown bold/code into Rich HTML
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"`([^`\n]+)`", r"<code>\1</code>", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def to_classic_html(rich_html: str) -> str:
    """Downgrade Rich HTML (headings/tables/details/hr) cleanly into classic Telegram HTML fallback."""
    s = sanitize_rich_html(rich_html)
    s = _TG_THINK_RE.sub("", s)
    s = re.sub(r"<h[1-6][^>]*>(.*?)</h[1-6]>", r"\n<b>\1</b>\n", s, flags=re.S | re.I)
    s = re.sub(r"<footer[^>]*>(.*?)</footer>", r"\n<i>\1</i>", s, flags=re.S | re.I)
    s = re.sub(r"<summary[^>]*>(.*?)</summary>", r"<b>\1</b>\n", s, flags=re.S | re.I)
    s = re.sub(r"</?details[^>]*>", "", s, flags=re.I)
    s = re.sub(r"<hr\s*/?>", "\n━━━━━━━━━━━━\n", s, flags=re.I)
    s = re.sub(r"</?(p|div|ul|ol|table|thead|tbody|tr)[^>]*>", "\n", s, flags=re.I)
    s = re.sub(r"<t[hd][^>]*>(.*?)</t[hd]>", r"\1  ", s, flags=re.S | re.I)
    s = re.sub(r"<li[^>]*>", "• ", s, flags=re.I)
    s = re.sub(r"</li>", "\n", s, flags=re.I)
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


# Backwards-compatible alias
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
    """Create a Bot API 10.x InlineKeyboardButton dict supporting style, copy_text, web_app, and icon_custom_emoji_id."""
    b: dict = {"text": text}
    if style in ("primary", "success", "danger"):
        b["style"] = style
    if emoji_key and emoji_key in AI_EMOJIS and premium_emojis_enabled():
        b["icon_custom_emoji_id"] = AI_EMOJIS[emoji_key][0]
    if callback_data is not None:
        b["callback_data"] = callback_data
    elif web_app_url is not None:
        b["web_app"] = {"url": web_app_url}
    elif copy_text is not None:
        b["copy_text"] = {"text": copy_text}
    elif url is not None:
        b["url"] = url
    return b


def rows_markup(rows: list[list[dict]]) -> dict:
    """Build a JSON-ready InlineKeyboardMarkup dict."""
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
                if strip_icons:
                    d.pop("icon_custom_emoji_id", None)
                clean_row.append(d)
            clean_rows.append(clean_row)
        return {"inline_keyboard": clean_rows}
    if hasattr(reply_markup, "to_dict"):
        return reply_markup.to_dict()
    if hasattr(reply_markup, "keyboard"):
        out = []
        for row in reply_markup.keyboard:
            out.append([b.to_dict() if hasattr(b, "to_dict") else dict(b) for b in row])
        return {"inline_keyboard": out}
    return None


def _api_call(method: str, payload: dict) -> dict:
    try:
        r = _TG_HTTP.post(
            f"https://api.telegram.org/bot{config.BOT_TOKEN}/{method}",
            json=payload,
            timeout=12.0,
        )
        return r.json()
    except Exception as e:
        return {"ok": False, "description": str(e)}


def react_message(bot, chat_id: int, message_id: int, emoji: str = "⚡"):
    try:
        _api_call("setMessageReaction", {
            "chat_id": chat_id,
            "message_id": message_id,
            "reaction": [{"type": "emoji", "emoji": emoji}],
            "is_big": False,
        })
    except Exception:
        pass


def send_rich_draft(chat_id: int, draft_id: int, html_text: str, can_stop: bool = True) -> bool:
    """Stream an animated Bot API 10.x Rich Message Draft (with <tg-thinking> or partial HTML)."""
    if not chat_id or int(chat_id) < 0:
        return False
    res = _api_call("sendRichMessageDraft", {
        "chat_id": chat_id,
        "draft_id": max(1, int(draft_id)),
        "rich_message": {"html": sanitize_rich_html(html_text)[:32000]},
        "can_stop": bool(can_stop),
        "keep_on_stop": True,
    })
    if not res.get("ok") and ("custom emoji" in res.get("description", "").lower() or "document_invalid" in res.get("description", "").lower()):
        res = _api_call("sendRichMessageDraft", {
            "chat_id": chat_id,
            "draft_id": max(1, int(draft_id)),
            "rich_message": {"html": strip_tg_emoji(sanitize_rich_html(html_text))[:32000]},
            "can_stop": bool(can_stop),
            "keep_on_stop": True,
        })
    return bool(res.get("ok"))


def send_message_draft(chat_id: int, draft_id: int, text: str) -> bool:
    return send_rich_draft(chat_id, draft_id, text, can_stop=True)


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
):
    """Send Bot API 10.x Rich Message first, gracefully falling back to classic HTML if needed."""
    rich_html = sanitize_rich_html(text)
    payload: dict = {
        "chat_id": chat_id,
        "rich_message": {"html": rich_html[:32000]},
    }
    if reply_to:
        payload["reply_parameters"] = {"message_id": int(reply_to), "allow_sending_without_reply": True}
    if business_connection_id:
        payload["business_connection_id"] = business_connection_id
    mk = _serialize_markup(reply_markup, strip_icons=False)
    if mk:
        payload["reply_markup"] = mk

    res = _api_call("sendRichMessage", payload)
    if res.get("ok"):
        return _DictMsg(res.get("result", {}))

    desc = (res.get("description") or "").lower()
    # Retry sendRichMessage without custom emojis / button icons if bot doesn't have Fragment/Premium icon rights
    if any(k in desc for k in ("custom emoji", "document_invalid", "icon_custom_emoji", "tg-emoji", "emoji")):
        payload["rich_message"] = {"html": strip_tg_emoji(rich_html)[:32000]}
        mk_clean = _serialize_markup(reply_markup, strip_icons=True)
        if mk_clean:
            payload["reply_markup"] = mk_clean
        res2 = _api_call("sendRichMessage", payload)
        if res2.get("ok"):
            return _DictMsg(res2.get("result", {}))

    # Retry without button style if client/API rejects style
    if "style" in desc or "button" in desc:
        if mk:
            for row in payload.get("reply_markup", {}).get("inline_keyboard", []):
                for b in row:
                    b.pop("style", None)
                    b.pop("icon_custom_emoji_id", None)
        res3 = _api_call("sendRichMessage", payload)
        if res3.get("ok"):
            return _DictMsg(res3.get("result", {}))

    # Classic HTML fallback (or mocked bot.send_message in tests)
    classic = strip_tg_emoji(to_classic_html(rich_html))[:4096]
    kwargs: dict = {"parse_mode": "HTML", "disable_web_page_preview": True}
    if reply_to:
        kwargs["reply_to_message_id"] = reply_to
    if reply_markup is not None and not isinstance(reply_markup, dict):
        kwargs["reply_markup"] = reply_markup
    elif mk:
        # Convert dict markup cleanly for classic fallback
        kwargs["reply_markup"] = _dict_to_telebot_markup(_serialize_markup(reply_markup, strip_icons=True))
    if business_connection_id:
        kwargs["business_connection_id"] = business_connection_id

    try:
        return bot.send_message(chat_id, classic, **kwargs)
    except Exception:
        kwargs.pop("parse_mode", None)
        plain = re.sub(r"<[^>]+>", "", classic)
        return bot.send_message(chat_id, plain[:4096], **kwargs)


def edit_rich(bot, chat_id: int, message_id: int, text: str, reply_markup=None):
    """Edit an existing Rich or HTML message using Bot API 10.x editMessageText(rich_message=...)."""
    rich_html = sanitize_rich_html(text)
    payload: dict = {
        "chat_id": chat_id,
        "message_id": int(message_id),
        "rich_message": {"html": rich_html[:32000]},
    }
    mk = _serialize_markup(reply_markup, strip_icons=False)
    if mk:
        payload["reply_markup"] = mk

    res = _api_call("editMessageText", payload)
    if res.get("ok"):
        return _DictMsg(res.get("result", {})) if isinstance(res.get("result"), dict) else True

    desc = (res.get("description") or "").lower()
    if "message is not modified" in desc:
        return None

    if any(k in desc for k in ("custom emoji", "document_invalid", "icon_custom_emoji", "tg-emoji", "emoji")):
        payload["rich_message"] = {"html": strip_tg_emoji(rich_html)[:32000]}
        mk_clean = _serialize_markup(reply_markup, strip_icons=True)
        if mk_clean:
            payload["reply_markup"] = mk_clean
        res2 = _api_call("editMessageText", payload)
        if res2.get("ok") or "message is not modified" in (res2.get("description") or "").lower():
            return _DictMsg(res2.get("result", {})) if isinstance(res2.get("result"), dict) else True

    # Fallback to classic edit_message_text
    classic = strip_tg_emoji(to_classic_html(rich_html))[:4096]
    kwargs: dict = {"parse_mode": "HTML", "disable_web_page_preview": True}
    if reply_markup is not None:
        kwargs["reply_markup"] = (
            _dict_to_telebot_markup(_serialize_markup(reply_markup, strip_icons=True))
            if isinstance(reply_markup, dict)
            else reply_markup
        )
    try:
        return bot.edit_message_text(classic, chat_id, message_id, **kwargs)
    except Exception:
        return None


def send_widget(
    bot,
    chat_id: int,
    widget_html: str,
    height: int = 230,
    caption: str = "",
    reply_markup=None,
    fallback_rich_html: str = "",
):
    """Send an interactive Bot API 10.4 HTML Widget in private chats, falling back to sendRichMessage."""
    if int(chat_id) > 0:
        payload: dict = {
            "chat_id": chat_id,
            "html": widget_html[:32768],
            "height": max(50, min(600, int(height))),
            "allow_queries": True,
        }
        if caption:
            payload["caption"] = strip_tg_emoji(caption)[:1024]
            payload["parse_mode"] = "HTML"
        mk = _serialize_markup(reply_markup, strip_icons=True)
        if mk:
            payload["reply_markup"] = mk
        res = _api_call("sendWidget", payload)
        if res.get("ok"):
            return _DictMsg(res.get("result", {}))

    return send_rich(bot, chat_id, fallback_rich_html or caption or "Kizora AI", reply_markup=reply_markup)


def _dict_to_telebot_markup(mk_dict: dict | None):
    if not mk_dict:
        return None
    from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo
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
                kw["web_app"] = WebAppInfo(url=item["web_app"]["url"])
            elif "copy_text" in item:
                kw["callback_data"] = "noop_copy"
            btns.append(InlineKeyboardButton(item["text"], **kw))
        if btns:
            kb.row(*btns)
    return kb


def build_kizora_hub_widget(name: str, plan: str, model_label: str, credits: int, private_on: bool) -> str:
    """Compact iOS-styled HTML Widget card for Telegram Bot API 10.4 sendWidget."""
    priv_pill = "ON" if private_on else "OFF"
    priv_col = "#fb7185" if private_on else "#34d399"
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>
*{{box-sizing:border-box;margin:0;padding:0;font-family:-apple-system,SF Pro Display,Inter,sans-serif}}
body{{background:transparent;color:#f8fafc;padding:2px}}
.card{{background:linear-gradient(145deg,#0c1222,#131b31);border:1px solid rgba(148,163,184,.2);border-radius:18px;padding:14px}}
.top{{display:flex;justify-content:space-between;align-items:center;margin-bottom:10px}}
.logo{{display:flex;align-items:center;gap:8px}}
.orb{{width:28px;height:28px;border-radius:9px;background:linear-gradient(135deg,#38bdf8,#818cf8);display:grid;place-items:center;font-weight:800;font-size:14px}}
.ttl{{font-size:15px;font-weight:700;letter-spacing:-.2px}}
.sub{{font-size:11px;color:#94a3b8}}
.pill{{font-size:10px;font-weight:700;padding:4px 9px;border-radius:999px;background:rgba(255,255,255,.07);color:{priv_col};border:1px solid rgba(255,255,255,.1)}}
.grid{{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-bottom:10px}}
.stat{{background:rgba(255,255,255,.04);border:1px solid rgba(255,255,255,.08);border-radius:12px;padding:8px}}
.k{{font-size:10px;color:#94a3b8;margin-bottom:2px}}
.v{{font-size:12px;font-weight:700;color:#e2e8f0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.caps{{display:flex;flex-wrap:wrap;gap:5px}}
.tag{{font-size:10px;padding:4px 8px;border-radius:8px;background:rgba(56,189,248,.12);color:#bae6fd;border:1px solid rgba(56,189,248,.22)}}
</style></head><body><div class="card">
<div class="top"><div class="logo"><div class="orb">K</div><div><div class="ttl">Kizora AI</div><div class="sub">Hi, {name}</div></div></div><div class="pill">Private {priv_pill}</div></div>
<div class="grid">
<div class="stat"><div class="k">Engine</div><div class="v">{model_label}</div></div>
<div class="stat"><div class="k">Plan</div><div class="v">{plan.upper()}</div></div>
<div class="stat"><div class="k">Credits</div><div class="v">{credits}</div></div>
</div>
<div class="caps">
<span class="tag">🌐 Web Search</span><span class="tag">🧠 Memory</span><span class="tag">🎨 Image AI</span><span class="tag">💎 TON</span><span class="tag">🔌 Apps</span><span class="tag">⏰ Schedule</span>
</div></div></body></html>"""


class AnimatedThinkingCard:
    """Bot API 10.x thinking draft (<tg-thinking>) + rich message finalizer."""

    def __init__(self, bot, chat_id: int, reply_to: int = None, business_connection_id: str = None):
        self.bot = bot
        self.chat_id = chat_id
        self.reply_to = reply_to
        self.business_connection_id = business_connection_id
        self.draft_id = max(1, int((reply_to or time.time()) % 2147483647))
        self.used_draft = False
        self.msg = None

    def start(self, label: str = "Thinking..."):
        if self.business_connection_id:
            return
        if int(self.chat_id) > 0:
            ok = send_rich_draft(
                self.chat_id,
                self.draft_id,
                f"<tg-thinking>{pe('think')} <b>Kizora AI</b> — {label}</tg-thinking>",
                can_stop=True,
            )
            if ok:
                self.used_draft = True
                return
        self.msg = send_rich(
            self.bot,
            self.chat_id,
            f"{pe('think')} <b>Kizora AI</b>\n<i>{label}</i>",
            reply_to=self.reply_to,
        )

    def update(self, label: str):
        if self.used_draft and int(self.chat_id) > 0:
            send_rich_draft(
                self.chat_id,
                self.draft_id,
                f"<tg-thinking>{pe('search')} <b>Kizora AI</b> — {label}</tg-thinking>",
                can_stop=True,
            )
        elif self.msg:
            edit_rich(self.bot, self.chat_id, self.msg.message_id, f"{pe('search')} <b>Kizora AI</b>\n<i>{label}</i>")

    def stream_finish(self, final_html: str, footer_html: str = "", reply_markup=None):
        rich = sanitize_rich_html(final_html)
        full_text = f"{rich}\n\n<footer>{footer_html}</footer>".strip() if footer_html else rich

        if self.msg and not self.used_draft:
            edit_rich(self.bot, self.chat_id, self.msg.message_id, full_text, reply_markup=reply_markup)
            return

        send_rich(
            self.bot,
            self.chat_id,
            full_text,
            reply_to=self.reply_to,
            reply_markup=reply_markup,
            business_connection_id=self.business_connection_id,
        )
