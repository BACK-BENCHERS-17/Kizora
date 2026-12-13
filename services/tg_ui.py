"""Rich Telegram UI helpers: Premium <tg-emoji>, animated thinking cards, streaming edits, and reactions."""

import os
import re
import time
import requests

import config
from models.db import sync_get_config, sync_set_config

# Curated Telegram custom emoji IDs (Telegram official animated emoji packs) + clean Unicode fallbacks
DEFAULT_PREMIUM_EMOJIS = {
    "sparkle": ("5368324170671202286", "✨"),
    "brain":   ("5372981976804366741", "🧠"),
    "rocket":  ("5445284980978621387", "🚀"),
    "fire":    ("5424972470023104089", "🔥"),
    "lock":    ("5443038326535759644", "🔒"),
    "wallet":  ("5449683594425410231", "💎"),
    "star":    ("5438496463044752972", "⭐"),
    "bell":    ("5458603043203327669", "⏰"),
    "globe":   ("5397782960512444700", "🌐"),
    "check":   ("5206607081334906820", "✅"),
    "bolt":    ("5312016608254762256", "⚡"),
    "robot":   ("5373141891321699086", "🤖"),
}

_TG_EMOJI_RE = re.compile(r'<tg-emoji[^>]*>(.*?)</tg-emoji>', re.S | re.I)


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
    """Return a Telegram Premium <tg-emoji> tag if enabled, else fallback Unicode emoji."""
    emoji_id, default_fb = DEFAULT_PREMIUM_EMOJIS.get(name, ("", fallback or "✨"))
    fb = fallback or default_fb
    if emoji_id and premium_emojis_enabled():
        return f'<tg-emoji emoji-id="{emoji_id}">{fb}</tg-emoji>'
    return fb


def strip_tg_emoji(html_text: str) -> str:
    return _TG_EMOJI_RE.sub(r"\1", html_text or "")


def sanitize_telegram_html(text: str) -> str:
    """Ensure basic Telegram HTML safety while preserving supported tags."""
    if not text:
        return ""
    # Replace unsupported block tags with newlines
    text = re.sub(r"</?(p|div|ul|ol|h[1-6])[^>]*>", "\n", text, flags=re.I)
    text = re.sub(r"<li[^>]*>", "• ", text, flags=re.I)
    text = re.sub(r"</li>", "\n", text, flags=re.I)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def react_message(bot, chat_id: int, message_id: int, emoji: str = "⚡"):
    """Add a lightweight reaction to a message (ignored silently if chat disallows)."""
    try:
        from telebot.types import ReactionTypeEmoji
        bot.set_message_reaction(chat_id, message_id, [ReactionTypeEmoji(emoji)], is_big=False)
    except Exception:
        pass


def send_message_draft(chat_id: int, draft_id: int, text: str) -> bool:
    """Call Telegram Bot API 9.x sendMessageDraft if supported, returning True on success."""
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{config.BOT_TOKEN}/sendMessageDraft",
            json={"chat_id": chat_id, "draft_id": draft_id, "text": strip_tg_emoji(text)[:4096]},
            timeout=5,
        )
        return r.status_code == 200 and r.json().get("ok", False)
    except Exception:
        return False


def send_rich(bot, chat_id: int, text: str, reply_to: int = None, reply_markup=None, business_connection_id: str = None):
    """Send Telegram HTML with automatic fallback if custom <tg-emoji> is rejected."""
    clean = sanitize_telegram_html(text)
    kwargs = {"parse_mode": "HTML", "disable_web_page_preview": True}
    if reply_to:
        kwargs["reply_to_message_id"] = reply_to
    if reply_markup is not None:
        kwargs["reply_markup"] = reply_markup
    if business_connection_id:
        kwargs["business_connection_id"] = business_connection_id

    try:
        return bot.send_message(chat_id, clean[:4096], **kwargs)
    except Exception as e:
        err = str(e).lower()
        if "custom emoji" in err or "document_invalid" in err or "tg-emoji" in err:
            try:
                return bot.send_message(chat_id, strip_tg_emoji(clean)[:4096], **kwargs)
            except Exception:
                pass
        # Final plain-text fallback if HTML tags were malformed
        kwargs.pop("parse_mode", None)
        plain = re.sub(r"<[^>]+>", "", strip_tg_emoji(clean))
        return bot.send_message(chat_id, plain[:4096], **kwargs)


def edit_rich(bot, chat_id: int, message_id: int, text: str, reply_markup=None):
    """Edit Telegram HTML with automatic fallback for custom emojis or malformed HTML."""
    clean = sanitize_telegram_html(text)
    kwargs = {"parse_mode": "HTML", "disable_web_page_preview": True}
    if reply_markup is not None:
        kwargs["reply_markup"] = reply_markup

    try:
        return bot.edit_message_text(clean[:4096], chat_id, message_id, **kwargs)
    except Exception as e:
        err = str(e).lower()
        if "message is not modified" in err:
            return None
        if "custom emoji" in err or "document_invalid" in err or "tg-emoji" in err:
            try:
                return bot.edit_message_text(strip_tg_emoji(clean)[:4096], chat_id, message_id, **kwargs)
            except Exception:
                pass
        kwargs.pop("parse_mode", None)
        plain = re.sub(r"<[^>]+>", "", strip_tg_emoji(clean))
        try:
            return bot.edit_message_text(plain[:4096], chat_id, message_id, **kwargs)
        except Exception:
            return None


class AnimatedThinkingCard:
    """Provides animated thinking status updates and smooth streaming response rendering."""

    FRAMES = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]

    def __init__(self, bot, chat_id: int, reply_to: int = None, business_connection_id: str = None):
        self.bot = bot
        self.chat_id = chat_id
        self.reply_to = reply_to
        self.business_connection_id = business_connection_id
        self.msg = None
        self.step_idx = 0

    def start(self, label: str = "Connecting to Mira Neural Router..."):
        if self.business_connection_id:
            # Business API messages don't support editing arbitrary placeholder easily in all clients
            return
        text = f"{pe('sparkle')} <b>Kizora Mira</b> {self.FRAMES[0]}\n<i>{label}</i>"
        try:
            self.msg = send_rich(self.bot, self.chat_id, text, reply_to=self.reply_to)
        except Exception:
            self.msg = None

    def update(self, label: str):
        if not self.msg:
            return
        self.step_idx = (self.step_idx + 1) % len(self.FRAMES)
        frame = self.FRAMES[self.step_idx]
        text = f"{pe('brain')} <b>Kizora Mira</b> {frame}\n<i>{label}</i>"
        edit_rich(self.bot, self.chat_id, self.msg.message_id, text)

    def stream_finish(self, final_html: str, footer_html: str = "", reply_markup=None):
        """Animate progressive output streaming on the thinking card, then finalize with markup."""
        clean = sanitize_telegram_html(final_html)
        full_text = f"{clean}\n\n{footer_html}".strip() if footer_html else clean

        if not self.msg:
            send_rich(
                self.bot,
                self.chat_id,
                full_text,
                reply_to=self.reply_to,
                reply_markup=reply_markup,
                business_connection_id=self.business_connection_id,
            )
            return

        if not config.IS_VERCEL and 120 < len(clean) <= 3400:
            # 3 progressive reveal keyframes for smooth live-typing visual effect in polling mode
            for frac in (0.35, 0.72):
                cut = int(len(clean) * frac)
                safe_cut = clean.rfind(" ", 0, cut)
                if safe_cut > 40:
                    preview = clean[:safe_cut]
                    if preview.count("<") == preview.count(">"):
                        edit_rich(self.bot, self.chat_id, self.msg.message_id, f"{preview} ▌")
                        time.sleep(0.22)

        if len(full_text) <= 4096:
            edit_rich(self.bot, self.chat_id, self.msg.message_id, full_text, reply_markup=reply_markup)
        else:
            # Split long output across chunks
            first = full_text[:3900]
            rest = full_text[3900:]
            edit_rich(self.bot, self.chat_id, self.msg.message_id, first)
            while rest:
                chunk, rest = rest[:3900], rest[3900:]
                kb = reply_markup if not rest else None
                send_rich(self.bot, self.chat_id, chunk, reply_markup=kb)
