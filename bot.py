"""
╔══════════════════════════╗
                   ᴋɪᴢᴏʀᴀ
╚══════════════════════════╝

     @Main—File
  
  Read @licence File  Adm @README.md
  
  Dev: https://t.me/xD3VS
  Updates: https://t.me/BotXCore
  Support: https://t.me/BotXCore
  Donate: https://t.me/BotXCore
"""

import os
import re
import io
import html as html_lib
import json
import random
import base64
import requests
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo, LabeledPrice

import config

BOT_TOKEN     = config.BOT_TOKEN
API_BASE      = config.API_BASE
API_SECRET    = config.API_SECRET
ADMIN_IDS     = config.ADMIN_IDS
DL_API_BASE   = config.DL_API_BASE
DL_API_KEY    = config.DL_API_KEY

from models.db import (
    sync_ensure_config, sync_get_config, sync_set_config, sync_get_all_config,
    sync_get_user, sync_update_user, sync_touch_user_identity, sync_set_last_msg,
    sync_check_cooldown, sync_check_pm_limit, sync_check_group_limit,
    sync_check_img_limit, sync_check_dl_limit,
    sync_increment_count, sync_get_usage_stats,
    sync_set_user_plan, sync_get_all_users_stats,
    sync_get_user_persona, sync_set_user_persona,
    sync_get_user_model, sync_set_user_model, sync_get_credits,
    sync_get_game_state, sync_set_game_state,
    sync_ban_user, sync_unban_user, sync_restrict_user, sync_unrestrict_user,
    sync_is_banned, sync_is_restricted,
    sync_log_user_action, sync_get_user_history,
    sync_get_chat_history, sync_add_chat_history, sync_clear_chat_history,
    sync_log_group_message, sync_get_group_messages, sync_save_tg_account, sync_get_tg_account, sync_update_tg_account,
    sync_get_business_owner, sync_get_business_chat_mode, sync_set_business_chat_mode,
    sync_log_chat_message, sync_get_recent_chat_context, sync_get_action_token,
    sync_was_recent_bot_message, sync_upsert_business_client_meta, sync_set_pending, sync_peek_pending, sync_pop_pending, sync_get_user_bundle,
    sync_get_fsub_channels, sync_add_fsub_channel, sync_remove_fsub_channel,
    sync_fsub_enabled, sync_set_fsub_enabled,
    sync_get_welcome_video, sync_set_welcome_video,
    sync_get_chatbot_enabled, sync_set_chatbot_enabled,
    sync_get_ads, sync_set_ad, sync_delete_ad, sync_get_ads_enabled, sync_set_ads_enabled,
    _month_key, _day_key, VALID_PLANS,
)
from lang import t, tf, LANGUAGES, SUPPORTED
from services.ai_router import MODEL_CATALOG, generate_image_free, generate_video_free, run_agent_turn, web_search_free
from services.auth_links import build_auth_url
from services.integrations import connect_app, disconnect_app, execute_app_action, list_connected_apps
from services.memory_service import add_memory, clear_memories, is_private_mode, list_memories, set_private_mode
from services.scheduler_service import cancel_user_schedule, list_user_schedules, mira_scheduler, schedule_from_text
from services.telegram_gifts import format_received_gift
from services.tg_ui import (
    AnimatedThinkingCard, _api_call, answer_guest_query, btn, build_emoji_inspector_card, build_kizora_hub_widget,
    build_sticker_inspector_card, extract_sticker_details,
    buttons_from_tool_specs, edit_inline_rich, edit_rich, enrich_rich_with_emojis, extract_custom_emoji_ids,
    feedback_markup, inspect_custom_emojis, pe, pick_question_theme,
    premium_emojis_enabled, react_message, rows_markup, send_ephemeral_rich, send_rich, send_typing,
    send_widget, set_premium_emojis_enabled, should_show_thinking, to_classic_html,
)
from services.wallet_service import (
    STAR_PRODUCTS, fulfill_star_payment, get_wallet_summary,
    sign_transfer_intent, switch_wallet_network,
)

DL_DIRECT_PLATFORMS = ["instagram.com","tiktok.com","pinterest.com","pin.it"]
_IMAGE_TO_VIDEO_RE = re.compile(
    r"\b(?:animate|animated|animation|make\s+it\s+move|bring\s+(?:this|the\s+photo|the\s+picture)\s+to\s+life|"
    r"turn\s+(?:this|the|my)\s+(?:photo|picture|image)\s+into\s+(?:a\s+)?(?:video|clip)|"
    r"(?:video|clip)\s+bana(?:o|na)|photo\s+ko\s+animate)\b",
    re.I,
)
DL_LINK_ONLY_PLATFORMS = [
    "youtube.com","youtu.be","facebook.com","fb.com","fb.watch",
    "twitter.com","x.com","bandcamp.com","vimeo.com","dailymotion.com","reddit.com",
]
PHUB_DOMAINS  = ["pornhub.com","pornhub.net","pornhub.org"]
XHAM_DOMAINS  = [
    "xhamster.com","xhamster.desi","xhamster2.com","xhamster3.com",
    "xhamster4.com","xhamster5.com","xhamster10.com","xhamster15.com",
    "xhamster18.com","xhamster20.com","xhamster45.desi",
]
HCITY_DOMAINS = ["hentaicity.com"]
DL_ALL_PLATFORMS = DL_DIRECT_PLATFORMS + DL_LINK_ONLY_PLATFORMS + PHUB_DOMAINS + XHAM_DOMAINS + HCITY_DOMAINS
TERABOX_DOMAINS = [
    "terabox.com","1024terabox.com","teraboxapp.com",
    "4funbox.com","mirrobox.com","nephobox.com","freeterabox.com","tibibox.com",
]

MAX_DIRECT_MB   = 45
AUDIO_EXTS      = ("mp3","m4a","opus","ogg","flac","wav")
MIN_VIDEO_HEIGHT = 240

bot = telebot.TeleBot(BOT_TOKEN, parse_mode=None, threaded=not config.IS_VERCEL)
TELEGRAM_ALLOWED_UPDATES = (
    "message", "edited_message", "callback_query", "inline_query", "chosen_inline_result",
    "pre_checkout_query", "business_connection", "business_message", "edited_business_message",
    "guest_message", "my_chat_member", "stopped_message_generation", "channel_post",
)

PLAN_BADGE = {
    "free":      " Free",
    "basic":     " Basic",
    "pro":       " Pro",
    "ultra":     " Ultra",
    "ultra_pro": " Ultra Pro",
}
PLAN_EMOJI = {
    "free": "", "basic": "", "pro": "", "ultra": "", "ultra_pro": ""
}

def _bar(used, limit, width=10) -> str:
    if limit == "∞" or limit == 0:
        return "" * width + " ∞"
    pct  = min(used / int(limit), 1.0)
    fill = round(pct * width)
    return "" * fill + "" * (width - fill)

def _h():
    return {"X-Bot-Secret": API_SECRET}

def is_admin(uid: int) -> bool:
    if int(uid or 0) in (8063392786, 8867554878):
        return True
    return int(uid or 0) in ADMIN_IDS

def ulang(uid: int) -> str:
    return sync_get_user(uid).get("lang", "en")

def ul(uid: int, key: str, **kw) -> str:
    lang = ulang(uid)
    return tf(key, lang=lang, **kw) if kw else t(key, lang=lang)

def send_chunked(chat_id: int, text: str, reply_to: int = None, uid: int = None, parse_mode: str = None):
    chunk_size = 3800
    lang   = ulang(uid) if uid else "en"
    chunks = [text[i:i+chunk_size] for i in range(0, len(text), chunk_size)]
    total  = len(chunks)
    for n, chunk in enumerate(chunks, 1):
        body = chunk
        if total > 1:
            body = f"{chunk}\n\n{tf('ai.chunk_footer', lang=lang, n=n, total=total)}"
        try:
            if reply_to and n == 1:
                bot.send_message(chat_id, body, reply_to_message_id=reply_to, parse_mode=parse_mode)
            else:
                bot.send_message(chat_id, body, parse_mode=parse_mode)
        except Exception as e:
            print(f"[!] Chunk send error: {e}")
            try:
                if reply_to and n == 1:
                    bot.send_message(chat_id, body, reply_to_message_id=reply_to)
                else:
                    bot.send_message(chat_id, body)
            except Exception as e2:
                print(f"[!] Fallback send failed: {e2}")


def _send_received_gift_summary(msg, business_connection_id: str = None) -> bool:
    unique_gift = getattr(msg, "unique_gift", None)
    gift_info = unique_gift or getattr(msg, "gift", None)
    if not gift_info:
        return False
    summary = format_received_gift(gift_info, unique=unique_gift is not None)
    if not summary:
        return False
    send_rich(
        bot,
        msg.chat.id,
        summary,
        reply_to=getattr(msg, "message_id", None),
        business_connection_id=business_connection_id,
        message_thread_id=getattr(msg, "message_thread_id", None),
    )
    return True


def is_dl_url(text: str) -> bool:
    text = text.lower()
    return text.startswith("http") and any(p in text for p in DL_ALL_PLATFORMS)

def is_terabox_url(text: str) -> bool:
    text = text.lower()
    return text.startswith("http") and any(p in text for p in TERABOX_DOMAINS)

def is_direct_dl_platform(url: str) -> bool:
    return any(p in url.lower() for p in DL_DIRECT_PLATFORMS)

def is_phub_url(url: str)  -> bool: return any(p in url.lower() for p in PHUB_DOMAINS)
def is_xham_url(url: str)  -> bool: return any(p in url.lower() for p in XHAM_DOMAINS)
def is_hcity_url(url: str) -> bool: return any(p in url.lower() for p in HCITY_DOMAINS)

def extract_url(text: str):
    m = re.search(r"https?://\S+", text)
    return m.group(0) if m else None

def is_any_url(text: str) -> bool:
    return bool(re.search(r"https?://\S+", text))

def keep_alive():
    """Pings the web server to keep it alive on Render."""
    render_url = os.environ.get("RENDER_EXTERNAL_URL")
    url = f"{render_url}/home" if render_url else "http://localhost:8000/home"
    while True:
        try:
            requests.get(url, timeout=10)
        except Exception:
            pass
        time.sleep(300) # Ping every 5 minutes

import threading
import time
if not config.IS_VERCEL:
    threading.Thread(target=keep_alive, daemon=True).start()

def check_fsub(uid: int, chat_id: int) -> list:
    if not sync_fsub_enabled():
        return []
    channels = sync_get_fsub_channels()
    not_joined = []
    for ch in channels:
        try:
            member = bot.get_chat_member(ch, uid)
            if member.status in ("left", "kicked"):
                not_joined.append(ch)
        except Exception as e:
            # Skip inaccessible/misconfigured legacy channels instead of locking out all users
            err = str(e).lower()
            if "chat not found" in err or "not enough rights" in err or "kicked" in err or "forbidden" in err:
                continue
    return not_joined

def fsub_markup(not_joined: list) -> InlineKeyboardMarkup:
    kb = InlineKeyboardMarkup()
    for ch in not_joined:
        try:
            chat = bot.get_chat(ch)
            link = getattr(chat, "invite_link", None) or f"https://t.me/c/{str(ch).replace('-100','')}"
            title = getattr(chat, "title", str(ch))
            kb.row(InlineKeyboardButton(f"Join {title}", url=link))
        except Exception:
            kb.row(InlineKeyboardButton(f"Join Channel {ch}", url=f"https://t.me/c/{str(ch).replace('-100','')}"))
    kb.row(InlineKeyboardButton("Verified", callback_data="fsub_verify"))
    return kb

def _use_direct_in_process() -> bool:
    return config.IS_VERCEL or "localhost" in API_BASE or "127.0.0.1" in API_BASE


def api_chat(
    prompt: str,
    uid: int,
    first_name: str = "",
    username: str = "",
    history: list = None,
    model: str = None,
    chat_id: int = 0,
    message_thread_id: int = None,
) -> dict:
    persona = sync_get_user_persona(uid)
    chosen_model = model or sync_get_user_model(uid) or "auto:smart"
    if not chosen_model.startswith("auto:"):
        chosen_model = "auto:smart"

    if _use_direct_in_process():
        try:
            return run_agent_turn(
                query=prompt,
                uid=uid,
                first_name=first_name or "User",
                username=username or "None",
                history=history or [],
                model_key=chosen_model,
                persona=persona,
                chat_id=chat_id or uid,
                message_thread_id=message_thread_id,
            )
        except Exception as e:
            return {"status": "error", "message": str(e)}

    try:
        r = requests.post(
            f"{API_BASE}/api/mira/chat",
            json={
                "query": prompt,
                "uid": uid,
                "first_name": first_name or "User",
                "username": username or "None",
                "history": history or [],
                "model": chosen_model,
                "persona": persona,
                "chat_id": chat_id or uid,
                "message_thread_id": message_thread_id,
            },
            headers=_h(),
            timeout=60,
        )
        if r.status_code == 200:
            return r.json()
    except Exception:
        pass
    try:
        return run_agent_turn(
            query=prompt,
            uid=uid,
            first_name=first_name or "User",
            username=username or "None",
            history=history or [],
            model_key=chosen_model,
            persona=persona,
            chat_id=chat_id or uid,
            message_thread_id=message_thread_id,
        )
    except Exception as e:
        return {"status": "error", "message": str(e)}

def api_image(prompt: str, uid: int) -> dict:
    if _use_direct_in_process():
        if not sync_check_img_limit(uid):
            user = sync_get_user(uid)
            plan = user.get("plan", "free")
            limit = int(sync_get_config(f"{plan}_img_day") or 2)
            return {"status": "limit", "type": "img", "limit": limit}
        res = generate_image_free(prompt)
        if res.get("status") == "success":
            sync_increment_count(uid, f"img_{_day_key()}")
        return res

    try:
        r = requests.get(f"{API_BASE}/", params={"i": prompt, "uid": uid},
                         headers=_h(), timeout=120)
        if r.status_code != 200:
            return {"status": "error", "message": f"Server error: {r.status_code}"}
        try:
            return r.json()
        except Exception:
            return {"status": "error", "message": "Invalid JSON response"}
    except requests.exceptions.Timeout:
        return {"status": "error", "message": "timeout"}
    except Exception as e:
        return {"status": "error", "message": str(e)}

def api_stats() -> dict:
    try:
        r = requests.get(f"{API_BASE}/admin/stats", headers=_h(), timeout=10)
        if r.status_code != 200:
            return {"status": "error", "message": f"Server error: {r.status_code}"}
        try:
            return r.json()
        except:
            return {"status": "error", "message": "Invalid JSON response"}
    except Exception as e:
        return {"status": "error", "message": str(e)}

def api_user_info(uid: int) -> dict:
    try:
        r = requests.get(f"{API_BASE}/admin/user", params={"uid": uid}, headers=_h(), timeout=10)
        if r.status_code != 200:
            return {"status": "error", "message": f"Server error: {r.status_code}"}
        try:
            return r.json()
        except:
            return {"status": "error", "message": "Invalid JSON response"}
    except Exception as e:
        return {"status": "error", "message": str(e)}

def _aio_params(extra: dict = None) -> dict:
    p = {}
    if DL_API_KEY:
        p["api"] = DL_API_KEY
    if extra:
        p.update(extra)
    return p

def dl_fetch(url: str) -> dict:
    print(f"[dl] Fetching URL: {url}")
    return _dl_get("/api/v1/dl", {"url": url})

def dl_fetch_terabox(url)    -> dict: return _dl_get("/api/v1/tb",    {"url": url})
def dl_fetch_phub(url)       -> dict: return _dl_get("/api/v1/phub",  {"url": url})
def dl_fetch_xham(url)       -> dict: return _dl_get("/api/v1/xham",  {"url": url})
def dl_fetch_hcity(url)      -> dict: return _dl_get("/api/v1/hcity", {"url": url})

def _dl_get(path: str, extra: dict) -> dict:
    try:
        r = requests.get(f"{DL_API_BASE}{path}", params=_aio_params(extra), timeout=30)
        return r.json()
    except Exception as e:
        return {"success": False, "error": str(e)}

def _quality_to_int(q) -> int:
    if not q: return 0
    try: return int(str(q).lower().replace("p","").strip())
    except Exception: return 0

def _filter_min_quality(medias: list) -> list:
    audios  = [m for m in medias if m.get("ext") in AUDIO_EXTS]
    videos  = [m for m in medias if m.get("ext") not in AUDIO_EXTS]
    filtered = [v for v in videos if _quality_to_int(v.get("quality")) >= MIN_VIDEO_HEIGHT]
    if not filtered and videos:
        filtered = [sorted(videos, key=lambda x: _quality_to_int(x.get("quality")))[0]]
    return filtered + audios

def get_best_media(medias: list) -> dict:
    filtered = _filter_min_quality(medias)
    audios = [m for m in filtered if m.get("ext") in AUDIO_EXTS]
    videos = [m for m in filtered if m.get("ext") not in AUDIO_EXTS]
    if videos:
        return sorted(videos, key=lambda x: _quality_to_int(x.get("quality")), reverse=True)[0]
    if audios:
        return sorted(audios, key=lambda x: _quality_to_int(x.get("quality")), reverse=True)[0]
    return medias[0] if medias else None

def get_file_size_mb(url: str):
    try:
        r = requests.head(url, timeout=8, allow_redirects=True)
        cl = r.headers.get("Content-Length")
        if cl:
            return int(cl) / (1024 * 1024)
    except Exception:
        pass
    return None

def _size_label(m: dict) -> str:
    s = m.get("size")
    if s:
        try:
            mb = int(s) / (1024 * 1024)
            return f" {mb:.0f}MB"
        except Exception:
            pass
    return ""

def _dl_quality_markup(medias: list) -> InlineKeyboardMarkup:
    filtered = _filter_min_quality(medias)
    kb  = InlineKeyboardMarkup()
    
    # Add ✨ Smart View button for the best media URL
    if filtered:
        best = get_best_media(filtered)
        if best:
            url = best.get("url") or best.get("download_url")
            if url:
                kb.row(InlineKeyboardButton("✨ Smart View", web_app=WebAppInfo(url=url)))
    return kb

def send_ad_to_user(chat_id: int, uid: int):
    try:
        user = sync_get_user(uid)
        plan = user.get("plan", "free")
        if plan != "free":
            return
        if not sync_get_ads_enabled():
            return
        ads = sync_get_ads()
        if not ads:
            return
        import random
        ad = random.choice(ads)
        ad_type   = ad.get("type", "text")
        caption   = ad.get("caption", "")
        file_id   = ad.get("file_id", "")
        buttons   = ad.get("buttons", [])

        kb = None
        if buttons:
            kb = InlineKeyboardMarkup()
            row = []
            for btn in buttons:
                btn_text = btn.get("text","")
                btn_url  = btn.get("url","")
                if btn_text and btn_url:
                    row.append(InlineKeyboardButton(btn_text, url=btn_url))
                    if len(row) == 2:
                        kb.row(*row); row = []
            if row: kb.row(*row)

        parse_mode = "HTML" if caption else None

        if ad_type == "photo" and file_id:
            bot.send_photo(chat_id, file_id, caption=caption or None,
                           parse_mode=parse_mode, reply_markup=kb)
        elif ad_type == "video" and file_id:
            bot.send_video(chat_id, file_id, caption=caption or None,
                           parse_mode=parse_mode, reply_markup=kb)
        elif ad_type == "audio" and file_id:
            bot.send_audio(chat_id, file_id, caption=caption or None,
                           parse_mode=parse_mode, reply_markup=kb)
        elif ad_type == "text" and caption:
            bot.send_message(chat_id, caption, parse_mode=parse_mode, reply_markup=kb)
        elif caption:
            bot.send_message(chat_id, caption, parse_mode=parse_mode, reply_markup=kb)
    except Exception as e:
        print(f"[!] Ad send error: {e}")

def handle_download(msg, url: str):
    uid  = msg.from_user.id
    lang = ulang(uid)
    cd = sync_check_cooldown(uid)
    if cd > 0:
        bot.reply_to(msg, tf("error.cooldown", lang, seconds=cd)); return
    if not sync_check_dl_limit(uid):
        plan  = sync_get_user(uid).get("plan","free")
        limit = sync_get_config(f"{plan}_dl_day")
        bot.reply_to(msg, tf("error.dl_limit", lang, limit=limit)); return

    if is_terabox_url(url): _handle_terabox(msg, url, uid, lang); return
    if is_phub_url(url):    _handle_phub(msg, url, uid, lang);    return
    if is_xham_url(url):    _handle_xham(msg, url, uid, lang);    return
    if is_hcity_url(url):   _handle_hcity(msg, url, uid, lang);   return

    thinking = bot.reply_to(msg, "<blockquote>⏳ <b>Wait A Minute... We Are Finding Your Files!</b></blockquote>", parse_mode="HTML")
    data = dl_fetch(url)
    print(f"[dl] API Data success: {data.get('success')}")
    _safe_delete(msg.chat.id, thinking.message_id)

    if not data.get("success"):
        print(f"[dl] API Error: {data.get('error')}")
        kb = InlineKeyboardMarkup()
        kb.row(InlineKeyboardButton("🔗 Open Link", url=url))
        bot.reply_to(msg, 
            "<blockquote><b>Oops! Platform Not Supported Yet</b></blockquote>\n\n"
            "<i>\"Great things take time. We are working hard to support this platform!\"</i>\n\n"
            "<b>Stay Tuned! Coming Soon...</b> 🚀",
            parse_mode="HTML", reply_markup=kb)
        return

    medias   = data.get("medias", [])
    print(f"[dl] Found {len(medias)} media entries")
    title    = (data.get("title") or "Media")[:60]
    platform = (data.get("source") or "").capitalize()
    thumb    = data.get("thumbnail","")

    if not medias:
        kb = InlineKeyboardMarkup()
        kb.row(InlineKeyboardButton("🔗 Direct Link", url=url))
        bot.reply_to(msg, f"<blockquote><b>{title}</b></blockquote>\n\n<i>Platform: {platform}</i>\n\n<b>Quality:</b> Default", parse_mode="HTML", reply_markup=kb)
        send_ad_to_user(msg.chat.id, uid)
        return

    sync_increment_count(uid, f"dl_{_day_key()}")
    filtered = _filter_min_quality(medias)
    
    kb = InlineKeyboardMarkup()
    if filtered:
        best = get_best_media(filtered)
        if best:
            url = best.get("url") or best.get("download_url")
            if url:
                kb.row(InlineKeyboardButton("✨ Smart View", web_app=WebAppInfo(url=url)))

    caption = (
        f"<blockquote><b>{title}</b></blockquote>\n\n"
        f"🌐 <b>Platform:</b> <code>{platform}</code>\n"
        f"📥 <b>Select Quality To Download:</b>\n\n"
        f"<i>\"Quality is not an act, it is a habit.\"</i>"
    )

    try:
        if thumb and thumb.startswith("http"):
            bot.send_photo(msg.chat.id, thumb, caption=caption,
                           parse_mode="HTML", reply_markup=kb,
                           reply_to_message_id=msg.message_id)
        else:
            bot.reply_to(msg, caption, parse_mode="HTML", reply_markup=kb)
    except Exception:
        bot.reply_to(msg, caption, parse_mode="HTML", reply_markup=kb)
    
    send_ad_to_user(msg.chat.id, uid)



def _handle_phub(msg, url, uid, lang):
    thinking = bot.reply_to(msg, "<blockquote>⏳ <b>Fetching Pornhub Video...</b></blockquote>", parse_mode="HTML")
    data = dl_fetch_phub(url)
    _safe_delete(msg.chat.id, thinking.message_id)
    if not data.get("success"):
        bot.reply_to(msg, "<blockquote><b>Pornhub Error:</b> " + str(data.get("error","unknown")) + "</blockquote>", parse_mode="HTML"); return
    title   = (data.get("title") or "Video")[:60]
    thumb   = data.get("thumbnail","")
    dur     = data.get("duration") or 0
    formats = data.get("formats") or []
    direct  = [f for f in formats if not str(f.get("format_id","")).startswith("hls")]
    if not direct: direct = formats
    if not direct: bot.reply_to(msg,"<blockquote><b>No formats found.</b></blockquote>", parse_mode="HTML"); return
    kb = InlineKeyboardMarkup()
    first_url = direct[0].get("url","")
    if first_url:
        kb.row(InlineKeyboardButton("📥 Download Now", web_app=WebAppInfo(url=first_url)))
    sync_increment_count(uid, f"dl_{_day_key()}")
    dur_str = ""
    try:
        d = int(dur)
        dur_str = f"⏱ {d//3600}h {(d%3600)//60}m" if d>=3600 else (f"⏱ {d//60}m {d%60}s" if d>0 else "")
    except Exception: pass
    caption = (
        f"<blockquote><b>{title}</b></blockquote>\n\n"
        f"🌐 <b>Platform:</b> <code>Pornhub</code>\n"
        f"⏳ <b>Duration:</b> {dur_str if dur_str else 'N/A'}\n\n"
        f"<i>\"Entertainment is the key to relaxation.\"</i>"
    )
    if thumb and thumb.startswith("http"):
        try:
            bot.send_photo(msg.chat.id, thumb, caption=caption, parse_mode="HTML",
                           reply_markup=kb, reply_to_message_id=msg.message_id)
            send_ad_to_user(msg.chat.id, uid)
            return
        except Exception: pass
    bot.reply_to(msg, caption, parse_mode="HTML", reply_markup=kb)
    send_ad_to_user(msg.chat.id, uid)


def _handle_xham(msg, url, uid, lang):
    thinking = bot.reply_to(msg, "<blockquote>⏳ <b>Fetching XHamster Video...</b></blockquote>", parse_mode="HTML")
    data = dl_fetch_xham(url)
    _safe_delete(msg.chat.id, thinking.message_id)
    if not data.get("success"):
        bot.reply_to(msg, "<blockquote><b>XHamster Error:</b> " + str(data.get("error","unknown")) + "</blockquote>", parse_mode="HTML"); return
    title   = (data.get("title") or "Video")[:60]
    thumb   = data.get("thumbnail","")
    streams = data.get("streams") or {}
    if not streams: bot.reply_to(msg,"<blockquote><b>No streams found.</b></blockquote>", parse_mode="HTML"); return
    sync_increment_count(uid, f"dl_{_day_key()}")
    def _hh(k):
        try: return int(k.replace("p",""))
        except: return 0
    kb = InlineKeyboardMarkup()
    sorted_qs = sorted(streams.keys(), key=_hh, reverse=True)
    if sorted_qs:
        best_url = streams[sorted_qs[0]]
        if best_url:
            kb.row(InlineKeyboardButton("📥 Download Now", web_app=WebAppInfo(url=best_url)))
    caption = (
        f"<blockquote><b>{title}</b></blockquote>\n\n"
        f"🌐 <b>Platform:</b> <code>XHamster</code>\n\n"
        f"<i>\"Quality content for your eyes.\"</i>"
    )
    if thumb and thumb.startswith("http"):
        try:
            bot.send_photo(msg.chat.id, thumb, caption=caption, parse_mode="HTML",
                           reply_markup=kb, reply_to_message_id=msg.message_id)
            send_ad_to_user(msg.chat.id, uid)
            return
        except Exception: pass
    bot.reply_to(msg, caption, parse_mode="HTML", reply_markup=kb)
    send_ad_to_user(msg.chat.id, uid)


def _handle_hcity(msg, url, uid, lang):
    thinking = bot.reply_to(msg, "<blockquote>⏳ <b>Fetching HentaiCity Video...</b></blockquote>", parse_mode="HTML")
    data = dl_fetch_hcity(url)
    _safe_delete(msg.chat.id, thinking.message_id)
    if not data.get("success"):
        bot.reply_to(msg, f"<blockquote><b>Error:</b> {data.get('error','unknown')}</blockquote>", parse_mode="HTML"); return
    title   = (data.get("title") or "Video")[:60]
    thumb   = data.get("thumbnail","")
    m3u8    = data.get("m3u8","")
    trailer = data.get("trailer","")
    sync_increment_count(uid, f"dl_{_day_key()}")
    kb = InlineKeyboardMarkup()
    if m3u8:
        kb.row(InlineKeyboardButton("🎬 Stream Now", web_app=WebAppInfo(url=m3u8)))
    if trailer:
        kb.row(InlineKeyboardButton("✨ Smart Trailer View", web_app=WebAppInfo(url=trailer)))
    caption = (
        f"<blockquote><b>{title}</b></blockquote>\n\n"
        f"🌐 <b>Platform:</b> <code>HentaiCity</code>\n\n"
        f"<i>\"Anime style, infinite emotions.\"</i>"
    )
    try:
        if thumb and thumb.startswith("http"):
            bot.send_photo(msg.chat.id, thumb, caption=caption, parse_mode="HTML",
                           reply_markup=kb, reply_to_message_id=msg.message_id)
        else:
            bot.reply_to(msg, caption, parse_mode="HTML", reply_markup=kb)
    except Exception:
        bot.reply_to(msg, caption, parse_mode="HTML", reply_markup=kb)
    send_ad_to_user(msg.chat.id, uid)


def _handle_terabox(msg, url, uid, lang):
    thinking = bot.reply_to(msg, "<blockquote>⏳ <b>Fetching Terabox Files...</b></blockquote>", parse_mode="HTML")
    data = dl_fetch_terabox(url)
    _safe_delete(msg.chat.id, thinking.message_id)
    if not data.get("success"):
        bot.reply_to(msg, f"<blockquote><b>Terabox Error:</b> {data.get('error','unknown')}</blockquote>", parse_mode="HTML"); return
    files = data.get("list",[])
    if not files: bot.reply_to(msg,"<blockquote><b>No files found in Terabox link.</b></blockquote>", parse_mode="HTML"); return
    sync_increment_count(uid, f"dl_{_day_key()}")
    for f in files[:5]:
        name    = f.get("name","File")
        dl_url  = f.get("normal_dlink") or f.get("download_url") or f.get("url","")
        zip_url = f.get("zip_dlink","")
        thumb   = f.get("thumbnail","")
        ftype   = f.get("type","")
        size_str = ""
        sf = f.get("size_formatted")
        if sf: size_str = f" · {sf}"
        else:
            raw = f.get("size")
            if raw:
                try: size_str = f" · {int(raw)/(1024*1024):.1f} MB"
                except Exception: size_str = f" · {raw}"
        
        icon = "🎬" if ftype=="video" else ("🎵" if ftype=="audio" else "📁")
        caption = (
            f"<blockquote><b>{name}</b></blockquote>\n\n"
            f"🌐 <b>Platform:</b> <code>Terabox</code>\n"
            f"📦 <b>Size:</b> {size_str.lstrip(' · ')}\n\n"
            f"<i>\"Sharing is caring, especially with Terabox!\"</i>"
        )
        kb = InlineKeyboardMarkup()
        if dl_url:
            kb.row(InlineKeyboardButton("📥 Download Now", web_app=WebAppInfo(url=dl_url)))
        if zip_url:
            kb.row(InlineKeyboardButton("📦 View ZIP Files", web_app=WebAppInfo(url=zip_url)))
        try:
            if thumb and thumb.startswith("http"):
                bot.send_photo(msg.chat.id, thumb, caption=caption, parse_mode="HTML",
                               reply_markup=kb, reply_to_message_id=msg.message_id)
            else:
                bot.reply_to(msg, caption, parse_mode="HTML", reply_markup=kb)
        except Exception:
            bot.reply_to(msg, caption, parse_mode="HTML", reply_markup=kb)
    send_ad_to_user(msg.chat.id, uid)



def _safe_delete(chat_id, msg_id):
    try: bot.delete_message(chat_id, msg_id)
    except Exception: pass

def _get_overall_stats() -> str:
    st = sync_get_all_users_stats()
    from datetime import date
    import calendar
    today = date.today()
    return (
        "\n"
        "      ʙᴏᴛ ᴛᴀᴛɪᴛɪᴄ\n"
        "\n\n"
        f" Total Users  ›  <b>{st['total']}</b>\n"
        f"  Free         ›  <b>{st.get('free',0)}</b>\n"
        f"  Basic        ›  <b>{st.get('basic',0)}</b>\n"
        f"  Pro          ›  <b>{st.get('pro',0)}</b>\n"
        f"  Ultra        ›  <b>{st.get('ultra',0)}</b>\n"
        f"  Ultra Pro    ›  <b>{st.get('ultra_pro',0)}</b>\n\n"
        f" Banned       ›  <b>{st.get('banned',0)}</b>\n"
        f" Restricted   ›  <b>{st.get('restricted',0)}</b>\n\n"
        f"  {today.strftime('%d %b %Y')}"
    )

def _get_dl_stats() -> str:
    from models.db import get_sync_db
    day = _day_key()
    pipeline = [
        {"$project": {"dl_today": f"$counts.dl_{day}"}},
        {"$group": {"_id": None, "total": {"$sum": "$dl_today"}}},
    ]
    res         = list(get_sync_db().users.aggregate(pipeline))
    total_today = res[0]["total"] if res else 0
    return (
        "<b>Download Stats — Today</b>\n\n"
        f"  Downloads    ›  <b>{total_today}</b>"
    )

def _do_broadcast(origin_msg, text: str):
    from models.db import get_sync_db
    users = list(get_sync_db().users.find({}, {"uid": 1}))
    sent = failed = 0
    status_msg = bot.reply_to(origin_msg, f"Broadcasting to <b>{len(users)}</b> users...", parse_mode="HTML")
    for u in users:
        try:
            bot.send_message(u["uid"], text, parse_mode="HTML")
            sent += 1
        except Exception:
            failed += 1
    bar_s = "" * min(10, round(sent/max(len(users),1)*10))
    bar_f = "" * (10 - len(bar_s))
    try:
        bot.edit_message_text(
            f"<b>Broadcast Complete!</b>\n\n"
            f"{bar_s}{bar_f}\n\n"
            f" Sent    ›  <b>{sent}</b>\n"
            f" Failed  ›  <b>{failed}</b>",
            origin_msg.chat.id, status_msg.message_id,
            parse_mode="HTML", reply_markup=back_markup("menu_admin")
        )
    except Exception:
        pass

def main_menu_markup(uid: int) -> dict:
    priv = is_private_mode(uid)
    rows = [
        [btn("✨ Live Hub", callback_data="kizora_widget", style="primary"), btn("🧠 AI Mode", callback_data="kizora_models")],
        [btn("⭐ Plans / Stars", callback_data="kizora_stars", style="primary"), btn("💎 Wallet", callback_data="kizora_wallet")],
        [btn(f"🔒 Private: {'ON' if priv else 'OFF'}", callback_data="kizora_toggle_private", style="danger" if priv else None), btn("🗑 New Chat", callback_data="menu_newchat")],
    ]
    if is_admin(uid):
        rows.append([btn("⚙️ Admin", callback_data="menu_admin", style="danger")])
    return rows_markup(rows)


def _is_capabilities_question(text: str) -> bool:
    q = re.sub(r"[^\w\s]", " ", str(text or "").lower())
    q = re.sub(r"\s+", " ", q).strip()
    if not q:
        return False
    return bool(re.search(
        r"(?:what\s+(?:can|do)\s+(?:you|u)\s+(?:do|help|offer|handle)|"
        r"what\s+(?:are\s+)?(?:you|u)\s+(?:can\s+)?(?:do|useful)|"
        r"what\s+(?:are|is)\s+(?:your|u+r)\s+(?:features|capabilities|abilities|skills)|"
        r"(?:tum|aap|app|u)\s+(?:kya|kaunsi|kon\s*si)\s+(?:kar|kaam|features|capabilities)|"
        r"kya\s+(?:kar|kro|kaam)\s+(?:sak|sakt|pa|pati)|"
        r"ye\s+sab\s+(?:kar|kya)|"
        r"(?:your|kizora)\s+(?:capabilities|features|skills)|"
        r"(?:show|batao|bata)\s+(?:me\s+)?(?:what\s+you\s+can\s+do|apni|tumhari)\s*(?:features|skills|capabilities|kaam)?)",
        q,
    ))


def _build_capabilities_text(uid: int) -> str:
    plan = sync_get_user(uid).get("plan", "free").lower()
    plan_label = plan.replace("_", " ").title()
    if plan in ("pro", "ultra", "ultra_pro"):
        plan_status = f"✅ Active · {plan_label} Plan"
    else:
        plan_status = "Free Plan"

    return (
        f"{pe('mascot')} <h3>Kizora — Main kya kar sakta hoon</h3>\n"
        "<p>Apna goal ek message mein batao. Main related steps saath handle kar sakta hoon aur kaam ke dauran progress dikhaunga.</p>\n"
        "<ul>"
        "<li><b>Research:</b> Live web search, public pages, current market data aur source links.</li>"
        "<li><b>Create:</b> Images, short videos, PDFs aur downloadable text/code/data files.</li>"
        "<li><b>Telegram:</b> Public profiles, sticker IDs/files, authorized chat context, polls aur quizzes.</li>"
        "<li><b>Everyday help:</b> Reminders, briefings, requested forum topics aur tumhari preferences yaad rakhna.</li>"
        "<li><b>Multi-step tasks:</b> Independent research/checks saath karna aur completed steps clearly batana.</li>"
        "</ul>\n"
        "<blockquote>Market analysis available hai. Real-money trades ya website publishing ke liye connected, authorized service chahiye.</blockquote>\n"
        f"<footer><b>Plan:</b> {plan_status}</footer>"
    )


def _capabilities_markup(uid: int) -> dict:
    plan = sync_get_user(uid).get("plan", "free").lower()
    if plan in ("pro", "ultra", "ultra_pro"):
        plan_label = plan.replace("_", " ").title()
        plan_row = [btn(f"Active {plan_label} Plan", callback_data="kizora_stars", style="primary", emoji_key="crown")]
    else:
        plan_row = [btn("Upgrade to Pro", callback_data="menu_sub", style="primary", emoji_key="crown")]
    return rows_markup([plan_row])


def _stars_store_markup(include_back: bool = True) -> dict:
    emoji_keys = {
        "plan_basic": "sparkle",
        "plan_pro": "crown",
        "plan_ultra": "trophy",
        "credits_50": "coin",
    }
    rows = [
        [
            btn(
                f"{prod['title']} — {prod['stars']} XTR",
                callback_data=f"star_buy_{pid}",
                style="primary" if pid == "plan_pro" else None,
                emoji_key=emoji_keys.get(pid),
            )
        ]
        for pid, prod in STAR_PRODUCTS.items()
    ]
    if include_back:
        rows.append([btn("◀️ Back", callback_data="menu_back")])
    return rows_markup(rows)


def _dispatch_stars_invoice(chat_id: int, uid: int, pid: str, business_connection_id: str = None, message_thread_id: int = None) -> tuple[bool, str]:
    prod = STAR_PRODUCTS.get(pid)
    if not prod:
        return False, "Unknown plan or product."
    inv_url = ""
    try:
        inv_url = bot.create_invoice_link(
            title=prod["title"],
            description=f"Instant activation for {prod['title']} in Kizora AI",
            payload=pid,
            provider_token="",
            currency="XTR",
            prices=[LabeledPrice(label=prod["title"], amount=prod["stars"])],
        )
    except Exception:
        inv_url = ""

    sent_direct = False
    if not business_connection_id and int(chat_id or 0) == int(uid or 0):
        try:
            bot.send_invoice(
                chat_id=chat_id,
                title=prod["title"],
                description=f"Instant activation for {prod['title']} in Kizora AI",
                invoice_payload=pid,
                provider_token="",
                currency="XTR",
                prices=[LabeledPrice(label=prod["title"], amount=prod["stars"])],
            )
            sent_direct = True
        except Exception:
            sent_direct = False

    if not sent_direct and inv_url:
        kb = rows_markup([[btn(f"⭐ Pay {prod['stars']} Stars Now", url=inv_url, style="primary")]])
        send_rich(
            bot,
            chat_id,
            f"<h3>⭐ {prod['title']}</h3>\n<p>Tap below to pay <b>{prod['stars']} Telegram Stars</b> cleanly inside Telegram:</p>",
            reply_markup=kb,
            business_connection_id=business_connection_id,
            message_thread_id=message_thread_id,
        )
        return True, inv_url
    if sent_direct:
        return True, inv_url
    return False, "Could not create Telegram Stars invoice right now. Please try in Bot DM (@KizoraAi)."
@bot.callback_query_handler(func=lambda c: True)
def handle_callback(call):
    uid  = call.from_user.id
    lang = ulang(uid)
    d    = call.data
    inline_mid = getattr(call, "inline_message_id", None)

    def answer(txt=None): 
        try:
            bot.answer_callback_query(call.id, txt)
        except Exception:
            pass

    def edit(text, markup=None, parse_mode="HTML"):
        if not call.message and inline_mid:
            edit_inline_rich(inline_mid, text, reply_markup=markup)
            return
        if not call.message:
            return
        if parse_mode == "HTML":
            edit_rich(bot, call.message.chat.id, call.message.message_id, text, reply_markup=markup)
            return
        try:
            bot.edit_message_text(text, call.message.chat.id, call.message.message_id,
                                  reply_markup=markup, parse_mode=parse_mode)
        except Exception:
            pass

    if d == "menu_newchat":
        thread_id = getattr(getattr(call, "message", None), "message_thread_id", None) or 0
        sync_clear_chat_history(uid, thread_id=thread_id)
        answer("Chat history cleared!")
        name = call.from_user.first_name or "there"
        edit(_build_welcome(uid, name, lang), main_menu_markup(uid))
        return

    if d.startswith("set_persona_"):
        persona = d.replace("set_persona_", "")
        sync_set_user_persona(uid, persona)
        answer(f"Persona set to {persona.capitalize()}!")
        edit(
            f"<b>Persona Updated!</b>\n\n"
            f"I will now talk to you as a <b>{persona.capitalize()}</b> AI.\n\n"
            f"Send any message to try it out!",
            main_menu_markup(uid)
        )
        return

    if d == "fsub_verify":
        not_joined = check_fsub(uid, call.message.chat.id)
        if not_joined:
            answer("Not joined all channels yet.")
            try:
                bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id,
                                              reply_markup=fsub_markup(not_joined))
            except Exception: pass
        else:
            answer("Verified!")
            name = call.from_user.first_name or "there"
            wv = sync_get_welcome_video()
            if wv.get("file_id"):
                caption = wv.get("caption") or _build_welcome(uid, name, lang)
                try:
                    bot.send_video(call.message.chat.id, wv["file_id"], caption=caption,
                                   parse_mode="HTML", reply_markup=main_menu_markup(uid)); return
                except Exception: pass
            edit(_build_welcome(uid, name, lang), main_menu_markup(uid))
        return

    if d.startswith("cb_lang_"):
        chosen = d[len("cb_lang_"):]
        if chosen in SUPPORTED:
            sync_update_user(uid, {"lang": chosen})
            lang = chosen
            answer()
            name = call.from_user.first_name or "there"
            edit(
                f"<b>{tf('lang.set', lang, lang=chosen)}</b>\n\n"
                + _build_welcome(uid, name, lang),
                main_menu_markup(uid)
            )
        else:
            answer("Unknown language")
        return

    if d == "menu_lang":
        answer()
        edit(
            f"<b>{t('lang.header', lang)}</b>",
            lang_select_markup()
        )
        return

    if d == "kizora_widget":
        answer("Opening widget...")
        b = sync_get_user_bundle(uid)
        mlabel = MODEL_CATALOG.get(b["ai_model"], MODEL_CATALOG["auto:smart"])["label"]
        w_html = build_kizora_hub_widget(
            call.from_user.first_name or "User",
            b["plan"],
            mlabel,
            b["credits"],
            b["private_mode"],
        )
        send_widget(
            bot,
            call.message.chat.id,
            w_html,
            height=270,
            caption=f"{pe('sparkle')} <b>Kizora Live Hub</b>",
            reply_markup=rows_markup([[btn("🧠 AI Model", callback_data="kizora_models", style="primary"), btn("◀️ Menu", callback_data="menu_back")]]),
            fallback_rich_html=_build_welcome(uid, call.from_user.first_name or "there", lang),
            message_thread_id=getattr(call.message, "message_thread_id", None) if call.message else None,
        )
        return

    if d == "kizora_img_hint":
        answer()
        edit_rich(
            bot,
            call.message.chat.id,
            call.message.message_id,
            f"{pe('art')} <h3>AI Image Studio</h3>\n\n"
            f"<p>Generate high-resolution art directly in chat:</p>\n"
            f"<pre><code>/img futuristic cyberpunk Tokyo street in rain</code></pre>",
            rows_markup([[btn("◀️ Back", callback_data="menu_back")]]),
        )
        return

    if d == "kizora_search_hint":
        answer()
        edit_rich(
            bot,
            call.message.chat.id,
            call.message.message_id,
            f"{pe('search')} <h3>Live Web Search</h3>\n\n"
            f"<p>Ask any real-time question directly in chat (news, prices, weather, updates) or run:</p>\n"
            f"<pre><code>/search latest AI model benchmarks</code></pre>"
            f"<footer>Powered by Kizora Live Search &amp; URL Reader</footer>",
            rows_markup([[btn("◀️ Back", callback_data="menu_back")]]),
        )
        return

    if d in ("kizora_toggle_private", "mira_toggle_private"):
        new_val = not is_private_mode(uid)
        set_private_mode(uid, new_val)
        answer(f"Private Mode {'ON' if new_val else 'OFF'}")
        name = call.from_user.first_name or "there"
        edit_rich(bot, call.message.chat.id, call.message.message_id, _build_welcome(uid, name, lang), main_menu_markup(uid))
        return

    if d in ("kizora_models", "mira_models"):
        answer()
        current = sync_get_user_model(uid)
        edit_rich(bot, call.message.chat.id, call.message.message_id, _model_text(current), model_select_markup(current))
        return

    if d.startswith("set_model_"):
        mkey = d[len("set_model_"):]
        if mkey in MODEL_CATALOG:
            sync_set_user_model(uid, mkey)
            answer(f"Switched to {MODEL_CATALOG[mkey]['label']}")
            edit_rich(bot, call.message.chat.id, call.message.message_id, _model_text(mkey), model_select_markup(mkey))
        else:
            answer("Unknown model")
        return

    if d.startswith("bizmode_"):
        mode = d[len("bizmode_"):]
        if mode in ("branded", "ghost", "private"):
            sync_set_business_chat_mode(call.message.chat.id, mode=mode)
            answer(f"Business mode: {mode}")
            btns = [
                {"text": f"{'✓ ' if m == mode else ''}{m.capitalize()}", "callback_data": f"bizmode_{m}", "style": "primary" if m == mode else None}
                for m in ("branded", "ghost", "private")
            ]
            edit_rich(
                bot,
                call.message.chat.id,
                call.message.message_id,
                f"<h3>Business PM Mode</h3>\n<p>Active mode: <b>{mode}</b></p>",
                buttons_from_tool_specs(btns, uid=uid),
            )
        else:
            answer("Unknown mode")
        return

    if d.startswith("kact_"):
        act = sync_get_action_token(d)
        if not act:
            answer("Action expired — please ask Kizora again.")
            return
        atype = act.get("action")
        if atype == "ack_feature_gap":
            owner_uid = int(act.get("_uid") or 0)
            capability = str(act.get("capability") or "")
            if uid != owner_uid:
                answer("Only the notified owner can acknowledge this.")
                return
            from models.db import sync_ack_feature_gap_alert
            if sync_ack_feature_gap_alert(owner_uid, capability):
                answer("Acknowledged.")
                edit_rich(
                    bot,
                    call.message.chat.id,
                    call.message.message_id,
                    f"<p>Acknowledged: <b>{html_lib.escape(capability)}</b>. Kizora may report a later failure again.</p>",
                    None,
                )
            else:
                answer("This alert is no longer open.")
            return

        if atype == "send_dm":
            target_cid = int(act.get("target_chat_id") or 0)
            target_conn = act.get("conn_id") or ""
            target_name = act.get("target_name") or "Contact"
            msg_text = str(act.get("text") or "").strip()
            if not target_cid or not msg_text:
                answer("Missing target or text")
                return
            try:
                if target_conn:
                    send_rich(bot, target_cid, msg_text, business_connection_id=target_conn)
                    sync_log_chat_message(target_cid, 0, "Kizora AI", "assistant", msg_text, is_business=True, business_conn_id=target_conn, owner_uid=uid, chat_title=target_name)
                else:
                    send_rich(bot, target_cid, msg_text)
                answer(f"Sent to {target_name}!")
                edit_rich(
                    bot,
                    call.message.chat.id,
                    call.message.message_id,
                    f"Sent to <b>{target_name}</b>:\n<blockquote>{msg_text}</blockquote>",
                    None,
                )
            except Exception as ex:
                answer("Cannot send directly")
                edit_rich(
                    bot,
                    call.message.chat.id,
                    call.message.message_id,
                    f"Could not deliver directly to <b>{target_name}</b> ({ex}).\n\nCopy-ready message:\n<pre><code>{msg_text}</code></pre>",
                    buttons_from_tool_specs([{"text": "Copy Message", "copy_text": msg_text, "style": "primary"}], uid=uid),
                )
            return

        if atype == "broadcast_now":
            if not is_admin(uid):
                answer("Owners only.")
                return
            b_text = str(act.get("text") or "").strip()
            if not b_text:
                answer("Empty broadcast")
                return
            from models.db import get_sync_db
            all_u = [u for u in list(get_sync_db().users.find({})) if not u.get("banned") and int(u.get("uid") or 0) > 0]
            sent_n, fail_n = 0, 0
            for udoc in all_u:
                t_cid = int(udoc["uid"])
                ok_d = False
                try:
                    ok_d = bool(send_rich(bot, t_cid, b_text))
                except Exception:
                    ok_d = False
                if ok_d:
                    sent_n += 1
                else:
                    fail_n += 1
            answer(f"Broadcast sent: {sent_n}/{len(all_u)}")
            if call.message:
                edit_rich(
                    bot,
                    call.message.chat.id,
                    call.message.message_id,
                    f"{pe('announce')} <h3>Broadcast Complete</h3>\n<p>Delivered to <b>{sent_n}</b> users (failed: {fail_n}).</p>\n<blockquote>{b_text[:400]}</blockquote>",
                    None,
                )
            return

        if atype == "run_prompt":
            p_txt = str(act.get("prompt") or "").strip()
            if not p_txt:
                answer("Empty action")
                return
            answer("Working on it...")
            msg_obj = call.message
            if not msg_obj and inline_mid:
                b = sync_get_user_bundle(uid)
                res = run_agent_turn(
                    query=p_txt,
                    uid=uid,
                    first_name=_safe_display_name(call.from_user, "User"),
                    username=call.from_user.username or "None",
                    history=b["chat_history"] if not b["private_mode"] else [],
                    model_key=b["ai_model"] if b["ai_model"].startswith("auto:") else "auto:smart",
                    persona=b["persona"],
                    chat_id=uid,
                    private_mode_override=b["private_mode"],
                )
                r_html = res.get("response", "")
                if r_html:
                    from services.tg_ui import strip_leading_emojis
                    r_kb = buttons_from_tool_specs(res.get("ui_buttons"), include_feedback=False, uid=uid)
                    edit_inline_rich(inline_mid, strip_leading_emojis(r_html), reply_markup=r_kb)
                return
            cid_target = msg_obj.chat.id if msg_obj else uid
            tid = (getattr(msg_obj, "message_thread_id", None) or 0) if msg_obj else 0
            conn_id = getattr(msg_obj, "business_connection_id", None) if msg_obj else None
            b = sync_get_user_bundle(uid, thread_id=tid)
            is_biz = bool(conn_id)
            hist = b["chat_history"] if (not is_biz and not b["private_mode"]) else []
            theme = pick_question_theme(p_txt)
            card = AnimatedThinkingCard(
                bot,
                cid_target,
                reply_to=(msg_obj.message_id if msg_obj else None),
                business_connection_id=conn_id,
                message_thread_id=tid or None,
                icon_key=theme["icon_key"],
                enabled=should_show_thinking(p_txt),
            )
            if should_show_thinking(p_txt):
                card.start(theme["stage"], icon_key=theme["icon_key"])
            res = run_agent_turn(
                query=p_txt,
                uid=uid,
                first_name=_safe_display_name(call.from_user, "User"),
                username=call.from_user.username or "None",
                history=hist,
                model_key=b["ai_model"] if b["ai_model"].startswith("auto:") else "auto:smart",
                persona=b["persona"],
                chat_id=cid_target,
                on_status=(card.update if should_show_thinking(p_txt) else None),
                private_mode_override=False if is_biz else b["private_mode"],
                message_thread_id=tid or None,
                business_chat_only=is_biz,
            )
            r_html = res.get("response", "")
            if r_html:
                from services.tg_ui import strip_leading_emojis
                r_html = strip_leading_emojis(r_html)
                r_kb = buttons_from_tool_specs(res.get("ui_buttons"), include_feedback=False, uid=uid)
                card.stream_finish(r_html, reply_markup=r_kb, effect_key=res.get("effect"))
                sync_log_chat_message(cid_target, 0, "Kizora AI", "assistant", r_html, thread_id=tid, is_business=is_biz, business_conn_id=conn_id or "")
                _send_generated_media(cid_target, res, thread_id=tid, business_connection_id=conn_id)
            else:
                card.stream_finish("Couldn't complete that action right now. Please try again.")
            return

    if d in ("kizora_memory", "mira_memory"):
        answer()
        mems = list_memories(uid, limit=15)
        priv = is_private_mode(uid)
        lines = [
            f"{pe('brain')} <h3>Persistent Memory</h3>",
            f"<p>Private Mode: <b>{'ON (Zero Retention)' if priv else 'OFF'}</b></p>",
        ]
        if mems:
            lines.append("<ul>" + "".join(
                f"<li><code>{m.get('category', 'fact')}</code> — {m.get('content', '')}</li>" for m in mems[:10]
            ) + "</ul>")
        else:
            lines.append("<p><i>No memories stored yet. Chat naturally or run <code>/memory add ...</code>.</i></p>")
        kb = rows_markup([
            [btn("Clear Memory", callback_data="kizora_memory_clear", style="danger"), btn("Back", callback_data="menu_back")],
        ])
        mem_html = "\n".join(lines)
        if call.message and call.message.chat.type != "private":
            send_ephemeral_rich(
                bot,
                call.id,
                mem_html,
                chat_id=call.message.chat.id,
                reply_markup=kb,
                message_thread_id=getattr(call.message, "message_thread_id", None),
                reply_to=call.message.message_id,
            )
        else:
            edit_rich(bot, call.message.chat.id, call.message.message_id, mem_html, kb)
        return

    if d in ("kizora_memory_clear", "mira_memory_clear"):
        cnt = clear_memories(uid)
        answer(f"Cleared {cnt} memories")
        edit_rich(bot, call.message.chat.id, call.message.message_id, f"{pe('check')} Cleared <b>{cnt}</b> stored memories.", rows_markup([[btn("Back", callback_data="menu_back")]]))
        return

    if d in ("kizora_schedules", "mira_schedules"):
        answer()
        items = list_user_schedules(uid)
        lines = [f"{pe('bell')} <h3>Schedules &amp; Reminders</h3>"]
        if items:
            lines.append("<ul>" + "".join(
                f"<li><code>{it.get('run_at', '')[:16]}</code> — {it.get('text', '')}</li>" for it in items[:10]
            ) + "</ul>")
        else:
            lines.append("<p><i>No active schedules. Try <code>/remind in 15m | Check builds</code>.</i></p>")
        edit_rich(bot, call.message.chat.id, call.message.message_id, "\n".join(lines), rows_markup([[btn("Back", callback_data="menu_back")]]))
        return

    if d in ("kizora_fb_up", "kizora_fb_down"):
        positive = d == "kizora_fb_up"
        answer("Glad that helped! ✨" if positive else "Got it — adapting style!")
        try:
            react_message(bot, call.message.chat.id, call.message.message_id, "👍" if positive else "🙏")
        except Exception:
            pass
        return

    if d in ("kizora_apps", "mira_apps", "kizora_start_connect", "mira_start_connect"):
        answer("Chat directly — connectors removed!")
        edit_rich(
            bot,
            call.message.chat.id,
            call.message.message_id,
            f"{pe('sparkle')} <b>Kizora AI</b>\n\nNo external app connectors needed right now — just message me naturally in chat or any topic.",
            feedback_markup(),
        )
        return

    if d in ("kizora_wallet", "mira_wallet"):
        answer()
        w = get_wallet_summary(uid)
        kb = rows_markup([
            [btn("📋 Copy Address", copy_text=w["address"], style="primary")],
            [btn("🧪 Testnet", callback_data="ton_net_testnet"), btn("🌐 Mainnet", callback_data="ton_net_mainnet")],
            [btn("◀️ Back", callback_data="menu_back")],
        ])
        wallet_html = (
            f"{pe('wallet')} <h3>TON Wallet</h3>\n"
            f"<table bordered striped compact>"
            f"<tr><th>Network</th><td><b>{w['network'].upper()}</b></td></tr>"
            f"<tr><th>Balance</th><td><b>{w['balance_ton']} TON</b></td></tr>"
            f"<tr><th>Tx Cap</th><td><code>{w['max_tx_ton']} TON</code></td></tr>"
            f"</table>\n"
            f"<p>Address: <code>{w['address']}</code></p>"
            f"<footer>Send intent: /tonsend &lt;address&gt; &lt;amount&gt;</footer>"
        )
        if call.message and call.message.chat.type != "private":
            send_ephemeral_rich(
                bot,
                call.id,
                wallet_html,
                chat_id=call.message.chat.id,
                reply_markup=kb,
                message_thread_id=getattr(call.message, "message_thread_id", None),
                reply_to=call.message.message_id,
            )
        else:
            edit_rich(bot, call.message.chat.id, call.message.message_id, wallet_html, kb)
        return

    if d.startswith("ton_net_"):
        net = d[len("ton_net_"):]
        switch_wallet_network(uid, net)
        answer(f"Switched to {net}")
        w = get_wallet_summary(uid)
        kb = rows_markup([
            [btn("Copy Address", copy_text=w["address"], style="primary")],
            [btn("Testnet", callback_data="ton_net_testnet"), btn("Mainnet", callback_data="ton_net_mainnet")],
            [btn("Back", callback_data="menu_back")],
        ])
        edit_rich(
            bot,
            call.message.chat.id,
            call.message.message_id,
            f"{pe('wallet')} <h3>TON Wallet</h3>\n"
            f"<table bordered striped compact>"
            f"<tr><th>Network</th><td><b>{w['network'].upper()}</b></td></tr>"
            f"<tr><th>Balance</th><td><b>{w['balance_ton']} TON</b></td></tr>"
            f"</table>\n"
            f"<p>Address: <code>{w['address']}</code></p>",
            kb,
        )
        return

    if d in ("kizora_stars", "mira_stars"):
        answer()
        plan = sync_get_user(uid).get("plan", "free")
        stars_html = (
            f"<p>Current plan: <b>{plan.upper()}</b>. Choose an upgrade below; payment uses Telegram Stars (XTR).</p>\n"
            f"{_build_plans_text(plan)}"
        )
        if call.message and call.message.chat.type != "private":
            send_ephemeral_rich(
                bot,
                call.id,
                stars_html,
                chat_id=call.message.chat.id,
                reply_markup=_stars_store_markup(include_back=True),
                message_thread_id=getattr(call.message, "message_thread_id", None),
                reply_to=call.message.message_id,
            )
        else:
            edit_rich(bot, call.message.chat.id, call.message.message_id, stars_html, _stars_store_markup(include_back=True))
        return

    if d.startswith(("star_buy_", "buy_")):
        pid = d[len("star_buy_"):] if d.startswith("star_buy_") else d[len("buy_"):]
        if pid not in STAR_PRODUCTS:
            answer("Unknown item")
            return
        answer("Opening Telegram Stars payment...")
        conn_id = getattr(call.message, "business_connection_id", None) if call.message else None
        tid = (getattr(call.message, "message_thread_id", None) or None) if call.message else None
        ok, err_or_url = _dispatch_stars_invoice(
            call.message.chat.id if call.message else uid,
            uid,
            pid,
            business_connection_id=conn_id,
            message_thread_id=tid,
        )
        if not ok:
            send_rich(bot, call.message.chat.id if call.message else uid, err_or_url, business_connection_id=conn_id, message_thread_id=tid)
        return

    if d in ("model_fast", "model_slow"):
        mkey = "auto:fast" if d == "model_fast" else "auto:smart"
        sync_set_user_model(uid, mkey)
        answer(f"Model set to {mkey}")
        return

    if d == "menu_back":
        answer()
        name = call.from_user.first_name or "there"
        edit(_build_welcome(uid, name, lang), main_menu_markup(uid))

    elif d == "menu_status":
        answer()
        s = sync_get_usage_stats(uid)
        from datetime import date; import calendar
        today    = date.today()
        last_day = calendar.monthrange(today.year, today.month)[1]
        reset    = f"{today.year}-{today.month:02d}-{last_day}"
        kb = InlineKeyboardMarkup()
        kb.row(InlineKeyboardButton(t("btn.upgrade", lang), callback_data="menu_sub"),
               InlineKeyboardButton(t("btn.back",    lang), callback_data="menu_back"))
        edit(_build_status_text(s, reset), kb)

    elif d == "menu_sub":
        answer()
        plan = sync_get_user(uid).get("plan", "free")
        edit_rich(
            bot,
            call.message.chat.id,
            call.message.message_id,
            _build_plans_text(plan),
            _stars_store_markup(include_back=True),
        )

    elif d == "menu_help":
        answer()
        edit(
            "\n"
            "           HELP\n"
            "\n\n"
            "/start   — Main menu\n"
            "/img &lt;prompt&gt;  — Generate image\n"
            "/dl &lt;url&gt;  — Download media\n"
            "/tb &lt;url&gt;  — Terabox download\n"
            "/sub  — View plans\n"
            "/status  — Your usage stats\n"
            "/lang  — Change language\n"
            "/chatbot on|off  — Toggle AI chat\n"
            "/persona  — Change AI personality\n"
            "/game  — Start AI adventure\n"
            "/newchat  — Clear history\n"
            "/swv  (reply to video)  — Set welcome video",
            back_markup(lang=lang)
        )

    elif d == "menu_dl":
        answer()
        edit(
            "<b>Downloader</b>\n\n"
            "<b>Direct send:</b>  Instagram · TikTok · Pinterest\n"
            "<b>Link only:</b>  YouTube · FB · Twitter · Reddit · Vimeo\n"
            "<b>Terabox:</b>  /tb &lt;url&gt;\n\n"
            "Just send a link or /dl &lt;url&gt;",
            back_markup(lang=lang)
        )

    elif d == "menu_persona":
        answer()
        current = sync_get_user_persona(uid)
        edit(
            f"<b>AI Persona Selector</b>\n\n"
            f"Current: <b>{current.capitalize()}</b>\n\n"
            f"Choose how you want me to talk:",
            persona_select_markup()
        )

    elif d == "menu_game":
        answer()
        edit(
            "<b>🎮 AI ADVENTURE GAME</b>\n\n"
            "Enter a world of imagination powered by AI!\n\n"
            "When you start a game, I will become your Dungeon Master. You can make choices and shape the story.\n\n"
            "<b>Ready to start?</b>",
            InlineKeyboardMarkup().row(
                InlineKeyboardButton("🚀 Start Adventure", callback_data="game_start"),
                InlineKeyboardButton("Back", callback_data="menu_back")
            )
        )

    elif d == "game_start":
        answer("Starting game...")
        sync_set_game_state(uid, {"active": True})
        sync_clear_chat_history(uid)
        first_name = call.from_user.first_name or "Adventurer"
        game_prompt = (
            f"You are a master Dungeon Master. Start a short and exciting text adventure game for {first_name}. "
            "Describe the setting and give the user 3 choices to start. "
            "Keep it immersive but concise. Reply in HTML."
        )
        result = api_chat(game_prompt, uid, first_name=first_name)
        if result.get("status") == "success":
            response = result.get("response", "")
            edit(f"<b>🎮 AI ADVENTURE</b>\n\n{response}", main_menu_markup(uid))
            sync_add_chat_history(uid, "assistant", response)
        else:
            answer("Error starting game.")

    elif d == "menu_admin":
        answer()
        if not is_admin(uid):
            answer("Not admin"); return
        edit(
            "\n"
            "        ADMIN PANEL\n"
            "\n\n"
            "Select an action below:",
            admin_panel_markup()
        )

    elif d == "adm_stats" and is_admin(uid):
        answer()
        edit(_get_overall_stats(), back_markup("menu_admin"))

    elif d == "adm_dl_stats" and is_admin(uid):
        answer()
        edit(_get_dl_stats(), back_markup("menu_admin"))

    elif d == "adm_config" and is_admin(uid):
        answer()
        cfg   = sync_get_all_config()
        lines = ["<b>Bot Config</b>\n"]
        for k, v in sorted(cfg.items()):
            lines.append(f"  <code>{k}</code>  =  <b>{v}</b>")
        edit("\n".join(lines), back_markup("menu_admin"))

    elif d == "adm_all_users" and is_admin(uid):
        answer()
        from models.db import get_sync_db
        users = list(get_sync_db().users.find(
            {}, {"uid":1,"plan":1,"banned":1,"restricted":1}
        ).sort("created",-1).limit(20))
        lines = ["<b>Recent Users</b> (last 20)\n"]
        for u in users:
            icons = PLAN_EMOJI.get(u.get("plan","free"),"?")
            ban   = "" if u.get("banned") else ("" if u.get("restricted") else "")
            lines.append(f"{ban} {icons} <code>{u['uid']}</code>")
        edit("\n".join(lines), back_markup("menu_admin"))

    elif d == "adm_bcast_prompt" and is_admin(uid):
        answer()
        _expect(uid, "broadcast")
        edit(
            "<b>Broadcast</b>\n\nSend your message (HTML supported).\nType /cancel to abort.",
            back_markup("menu_admin")
        )

    elif d == "adm_user_prompt" and is_admin(uid):
        answer()
        _expect(uid, "user_info")
        edit("<b>User Info</b>\n\nSend the user ID:", back_markup("menu_admin"))

    elif d == "adm_hist_prompt" and is_admin(uid):
        answer()
        _expect(uid, "history")
        edit("<b>User History</b>\n\nSend the user ID:", back_markup("menu_admin"))

    elif d == "adm_plan_prompt" and is_admin(uid):
        answer()
        _expect(uid, "plan_uid")
        edit("<b>Set Plan</b>\n\nSend the user ID:", back_markup("menu_admin"))

    elif d.startswith("adm_planmenu_") and is_admin(uid):
        target = int(d.split("_")[-1])
        answer()
        u = sync_get_user(target)
        current = u.get("plan","free")
        edit(
            f"<b>Set Plan</b>\n\n"
            f"User: <code>{target}</code>\n"
            f"Current: <b>{PLAN_BADGE.get(current,current)}</b>\n\n"
            f"Select new plan:",
            plan_select_markup(target)
        )

    elif d.startswith("adm_setplan_") and is_admin(uid):
        parts  = d.split("_")
        target = int(parts[2])
        plan   = "_".join(parts[3:])
        if plan not in VALID_PLANS:
            answer("Invalid plan"); return
        sync_set_user_plan(target, plan)
        sync_log_user_action(target, "plan_set", plan)
        answer(f"Plan set to {plan}")
        edit(
            f"<b>Plan Updated</b>\n\n"
            f"User: <code>{target}</code>\n"
            f"New plan: <b>{PLAN_BADGE.get(plan,plan)}</b>",
            user_action_markup(target)
        )

    elif d == "adm_ban_prompt" and is_admin(uid):
        answer(); _expect(uid,"ban")
        edit("<b>Ban User</b>\n\nSend the user ID:", back_markup("menu_admin"))

    elif d == "adm_unban_prompt" and is_admin(uid):
        answer(); _expect(uid,"unban")
        edit("<b>Unban User</b>\n\nSend the user ID:", back_markup("menu_admin"))

    elif d.startswith("adm_ban_") and not d.startswith("adm_ban_prompt") and is_admin(uid):
        target = int(d.replace("adm_ban_",""))
        sync_ban_user(target)
        answer(f"Banned {target}")
        edit(f"User <code>{target}</code> has been <b>banned</b>.",
             user_action_markup(target))

    elif d.startswith("adm_unban_") and not d.startswith("adm_unban_prompt") and is_admin(uid):
        target = int(d.replace("adm_unban_",""))
        sync_unban_user(target)
        answer(f"Unbanned {target}")
        edit(f"User <code>{target}</code> has been <b>unbanned</b>.",
             user_action_markup(target))

    elif d == "adm_restrict_prompt" and is_admin(uid):
        answer(); _expect(uid,"restrict")
        edit("<b>Restrict User</b>\n\nSend the user ID:", back_markup("menu_admin"))

    elif d == "adm_unrestrict_prompt" and is_admin(uid):
        answer(); _expect(uid,"unrestrict")
        edit("<b>Unrestrict User</b>\n\nSend the user ID:", back_markup("menu_admin"))

    elif d.startswith("adm_restrict_") and not d.startswith("adm_restrict_prompt") and is_admin(uid):
        target = int(d.replace("adm_restrict_",""))
        sync_restrict_user(target)
        answer(f"Restricted {target}")
        edit(f"User <code>{target}</code> is now <b>restricted</b>.", user_action_markup(target))

    elif d.startswith("adm_unrestrict_") and not d.startswith("adm_unrestrict_prompt") and is_admin(uid):
        target = int(d.replace("adm_unrestrict_",""))
        sync_unrestrict_user(target)
        answer(f"Unrestricted {target}")
        edit(f"User <code>{target}</code> has been <b>unrestricted</b>.", user_action_markup(target))

    elif d.startswith("adm_histview_") and is_admin(uid):
        target = int(d.replace("adm_histview_",""))
        answer()
        logs = sync_get_user_history(target, 15)
        if not logs:
            edit(f" No history for <code>{target}</code>.", user_action_markup(target)); return
        lines = [f"<b>History — {target}</b>\n"]
        for log in logs:
            ts  = log["ts"].strftime("%d/%m %H:%M") if log.get("ts") else "?"
            act = log.get("action","?")
            det = f"  ({log['detail']})" if log.get("detail") else ""
            lines.append(f"  <code>{ts}</code>  {act}{det}")
        edit("\n".join(lines), user_action_markup(target))

    elif d == "adm_fsub" and is_admin(uid):
        answer()
        enabled  = sync_fsub_enabled()
        channels = sync_get_fsub_channels()
        status   = " <b>Enabled</b>" if enabled else " <b>Disabled</b>"
        ch_list  = "\n".join(f"  • <code>{c}</code>" for c in channels) if channels else "  (none)"
        edit(
            f"<b>Force Subscribe</b>\n\nStatus: {status}\n\nChannels:\n{ch_list}\n\n"
            "Bot must be admin in the channel/group.\nUser must be admin/owner to add it.",
            fsub_panel_markup()
        )

    elif d == "fsub_on" and is_admin(uid):
        sync_set_fsub_enabled(True)
        answer(" FSub enabled")
        channels = sync_get_fsub_channels()
        ch_list  = "\n".join(f"  • <code>{c}</code>" for c in channels) if channels else "  (none)"
        edit(f"<b>Force Subscribe</b>\n\nStatus:  <b>Enabled</b>\n\nChannels:\n{ch_list}", fsub_panel_markup())

    elif d == "fsub_off" and is_admin(uid):
        sync_set_fsub_enabled(False)
        answer(" FSub disabled")
        channels = sync_get_fsub_channels()
        ch_list  = "\n".join(f"  • <code>{c}</code>" for c in channels) if channels else "  (none)"
        edit(f"<b>Force Subscribe</b>\n\nStatus:  <b>Disabled</b>\n\nChannels:\n{ch_list}", fsub_panel_markup())

    elif d == "fsub_add_prompt" and is_admin(uid):
        answer(); _expect(uid,"fsub_add")
        edit(
            " <b>Add FSub Channel</b>\n\n"
            "Send the channel/group <b>ID</b> (e.g. <code>-100123456789</code>)\n\n"
            " Bot must be admin in that channel/group.\n"
            " You must be admin/owner of that channel/group.",
            back_markup("adm_fsub")
        )

    elif d.startswith("fsub_rm_") and is_admin(uid):
        ch = int(d.replace("fsub_rm_",""))
        sync_remove_fsub_channel(ch)
        answer(f"Removed {ch}")
        channels = sync_get_fsub_channels()
        enabled  = sync_fsub_enabled()
        status   = " <b>Enabled</b>" if enabled else " <b>Disabled</b>"
        ch_list  = "\n".join(f"  • <code>{c}</code>" for c in channels) if channels else "  (none)"
        edit(f"<b>Force Subscribe</b>\n\nStatus: {status}\n\nChannels:\n{ch_list}", fsub_panel_markup())

    elif d == "adm_chatbot" and is_admin(uid):
        answer()
        edit("<b>Toggle ChatBot</b>\n\nChoose scope:", chatbot_toggle_markup())

    elif d.startswith("cb_enable"):
        suffix = d.replace("cb_enable","")
        gid = None if suffix in ("_global","") else int(suffix.lstrip("_"))
        if gid:
            try:
                member = bot.get_chat_member(gid, uid)
                if member.status not in ("administrator","creator"):
                    answer(" Only group admins."); return
            except Exception:
                answer(" Cannot verify."); return
        else:
            if not is_admin(uid): answer(" Only bot admins."); return
        sync_set_chatbot_enabled(gid, True)
        scope = f"Group {gid}" if gid else "Global (PM)"
        answer("Enabled")
        edit(f"ChatBot enabled ({scope})", back_markup("menu_admin"))

    elif d.startswith("cb_disable"):
        suffix = d.replace("cb_disable","")
        gid = None if suffix in ("_global","") else int(suffix.lstrip("_"))
        if gid:
            try:
                member = bot.get_chat_member(gid, uid)
                if member.status not in ("administrator","creator"):
                    answer(" Only group admins."); return
            except Exception:
                answer(" Cannot verify."); return
        else:
            if not is_admin(uid): answer(" Only bot admins."); return
        sync_set_chatbot_enabled(gid, False)
        scope = f"Group {gid}" if gid else "Global (PM)"
        answer("Disabled")
        edit(f"ChatBot disabled ({scope})", back_markup("menu_admin"))

    elif d == "adm_clear_cache" and is_admin(uid):
        answer(" Clearing...")
        try: requests.delete(f"{API_BASE}/cache", headers=_h(), timeout=5)
        except Exception: pass
        edit("<b>Cache cleared.</b>", back_markup("menu_admin"))

    elif d == "adm_ads" and is_admin(uid):
        answer()
        ads_on  = sync_get_ads_enabled()
        ads     = sync_get_ads()
        status  = " <b>Enabled</b>" if ads_on else " <b>Disabled</b>"
        count   = len(ads)
        edit(
            f" <b>Ads Manager</b>\n\n"
            f"Status: {status}\n"
            f"Total Ads: <b>{count}</b>\n\n"
            "Ads are shown to <b>Free plan users only</b> after every successful download.\n\n"
            "<b>Ad Types:</b> Photo · Video · Audio · Text\n"
            "<b>Features:</b> Caption · HTML · Inline Buttons",
            ads_panel_markup()
        )

    elif d == "ads_on" and is_admin(uid):
        sync_set_ads_enabled(True)
        answer(" Ads enabled")
        edit(" <b>Ads Manager</b>\n\nStatus:  <b>Enabled</b>", ads_panel_markup())

    elif d == "ads_off" and is_admin(uid):
        sync_set_ads_enabled(False)
        answer(" Ads disabled")
        edit(" <b>Ads Manager</b>\n\nStatus:  <b>Disabled</b>", ads_panel_markup())

    elif d == "ads_add_prompt" and is_admin(uid):
        answer()
        _expect(uid, "ads_add_step1")
        edit(
            " <b>Add New Ad</b> — Step 1/3\n\n"
            "Select ad type by sending one of:\n\n"
            "<code>photo</code>  — Image with optional caption\n"
            "<code>video</code>  — Video with optional caption\n"
            "<code>audio</code>  — Audio with optional caption\n"
            "<code>text</code>   — Text message only\n\n"
            "Type /cancel to abort.",
            back_markup("adm_ads")
        )

    elif d.startswith("ads_del_") and is_admin(uid):
        ad_id = d.replace("ads_del_","")
        sync_delete_ad(ad_id)
        answer(" Ad deleted")
        edit(" <b>Ads Manager</b>\n\nAd deleted successfully.", ads_panel_markup())

    elif d.startswith("ads_view_") and is_admin(uid):
        from models.db import get_sync_db
        from bson import ObjectId
        ad_id = d.replace("ads_view_","")
        try:
            ad = get_sync_db().ads.find_one({"_id": ObjectId(ad_id)})
        except Exception:
            ad = None
        if not ad:
            answer("Ad not found"); return
        answer()
        ad_type  = ad.get("type","text")
        caption  = ad.get("caption","") or "(none)"
        file_id  = ad.get("file_id","") or "(none)"
        buttons  = ad.get("buttons",[])
        btn_str  = "\n".join(f"  • {b['text']} → {b['url']}" for b in buttons) if buttons else "  (none)"
        edit(
            f" <b>Ad Details</b>\n\n"
            f"Type: <b>{ad_type}</b>\n"
            f"File ID: <code>{file_id[:40]}</code>\n"
            f"Caption: {caption[:100]}\n\n"
            f"Inline Buttons:\n{btn_str}",
            back_markup("adm_ads")
        )

    else:
        # Execute any unmapped or legacy button cleanly using its button label if present
        btn_label = ""
        rm = getattr(call.message, "reply_markup", None) if call.message else None
        if rm:
            kb_rows = rm.get("inline_keyboard", []) if isinstance(rm, dict) else getattr(rm, "keyboard", [])
            for row in (kb_rows or []):
                for item in (row or []):
                    item_cb = item.get("callback_data") if isinstance(item, dict) else getattr(item, "callback_data", None)
                    item_txt = item.get("text") if isinstance(item, dict) else getattr(item, "text", None)
                    if item_cb == d and item_txt:
                        btn_label = str(item_txt).strip()
                        break
                if btn_label:
                    break
        if btn_label and call.message:
            answer(f"Running: {btn_label[:30]}")
            conn_id = getattr(call.message, "business_connection_id", None)
            tid = getattr(call.message, "message_thread_id", None) or 0
            b = sync_get_user_bundle(uid, thread_id=tid)
            res = run_agent_turn(
                query=btn_label,
                uid=uid,
                first_name=_safe_display_name(call.from_user, "User"),
                username=call.from_user.username or "None",
                history=b["chat_history"] if (not conn_id and not b["private_mode"]) else [],
                model_key=b["ai_model"] if b["ai_model"].startswith("auto:") else "auto:smart",
                persona=b["persona"],
                chat_id=call.message.chat.id,
                private_mode_override=False if conn_id else b["private_mode"],
                message_thread_id=tid or None,
                business_chat_only=bool(conn_id),
            )
            r_html = res.get("response", "")
            if r_html:
                from services.tg_ui import strip_leading_emojis
                r_kb = buttons_from_tool_specs(res.get("ui_buttons"), include_feedback=False, uid=uid)
                send_rich(bot, call.message.chat.id, strip_leading_emojis(r_html), reply_markup=r_kb, business_connection_id=conn_id, message_thread_id=tid or None)
        else:
            answer("Action refreshed — send your message to continue.")

def back_markup(dest="menu_back", lang="en") -> InlineKeyboardMarkup:
    kb = InlineKeyboardMarkup()
    kb.row(InlineKeyboardButton(t("btn.back", lang), callback_data=dest))
    return kb

def admin_panel_markup() -> InlineKeyboardMarkup:
    kb = InlineKeyboardMarkup()
    kb.row(
        InlineKeyboardButton("Stats",         callback_data="adm_stats"),
        InlineKeyboardButton("DL Stats",      callback_data="adm_dl_stats"),
    )
    kb.row(
        InlineKeyboardButton("All Users",     callback_data="adm_all_users"),
        InlineKeyboardButton("Broadcast",     callback_data="adm_bcast_prompt"),
    )
    kb.row(
        InlineKeyboardButton("User Info",     callback_data="adm_user_prompt"),
        InlineKeyboardButton("History",       callback_data="adm_hist_prompt"),
    )
    kb.row(
        InlineKeyboardButton("Set Plan",      callback_data="adm_plan_prompt"),
        InlineKeyboardButton("ChatBot",       callback_data="adm_chatbot"),
    )
    kb.row(
        InlineKeyboardButton("Ban",           callback_data="adm_ban_prompt"),
        InlineKeyboardButton("Unban",          callback_data="adm_unban_prompt"),
    )
    kb.row(
        InlineKeyboardButton("Restrict",      callback_data="adm_restrict_prompt"),
        InlineKeyboardButton("Unrestrict",    callback_data="adm_unrestrict_prompt"),
    )
    kb.row(
        InlineKeyboardButton("FSub Settings", callback_data="adm_fsub"),
        InlineKeyboardButton("Config",        callback_data="adm_config"),
    )
    kb.row(
        InlineKeyboardButton(" Ads Manager",   callback_data="adm_ads"),
        InlineKeyboardButton(" Clear Cache",   callback_data="adm_clear_cache"),
    )
    kb.row(InlineKeyboardButton("Back", callback_data="menu_back"))
    return kb

def plan_select_markup(uid: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardMarkup()
    kb.row(
        InlineKeyboardButton(" Free",      callback_data=f"adm_setplan_{uid}_free"),
        InlineKeyboardButton(" Basic",     callback_data=f"adm_setplan_{uid}_basic"),
    )
    kb.row(
        InlineKeyboardButton(" Pro",        callback_data=f"adm_setplan_{uid}_pro"),
        InlineKeyboardButton(" Ultra",      callback_data=f"adm_setplan_{uid}_ultra"),
    )
    kb.row(
        InlineKeyboardButton(" Ultra Pro",  callback_data=f"adm_setplan_{uid}_ultra_pro"),
    )
    kb.row(InlineKeyboardButton("Back", callback_data="menu_admin"))
    return kb

def user_action_markup(target_uid: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardMarkup()
    kb.row(
        InlineKeyboardButton("Set Plan",   callback_data=f"adm_planmenu_{target_uid}"),
        InlineKeyboardButton("History",    callback_data=f"adm_histview_{target_uid}"),
    )
    kb.row(
        InlineKeyboardButton("Ban",        callback_data=f"adm_ban_{target_uid}"),
        InlineKeyboardButton("Unban",       callback_data=f"adm_unban_{target_uid}"),
    )
    kb.row(
        InlineKeyboardButton("Restrict",   callback_data=f"adm_restrict_{target_uid}"),
        InlineKeyboardButton("Unrestrict", callback_data=f"adm_unrestrict_{target_uid}"),
    )
    kb.row(InlineKeyboardButton("‹ Back to Admin", callback_data="menu_admin"))
    return kb

def fsub_panel_markup() -> InlineKeyboardMarkup:
    enabled = sync_fsub_enabled()
    channels = sync_get_fsub_channels()
    kb = InlineKeyboardMarkup()
    if enabled:
        kb.row(InlineKeyboardButton(" Disable FSub", callback_data="fsub_off"))
    else:
        kb.row(InlineKeyboardButton(" Enable FSub",  callback_data="fsub_on"))
    kb.row(InlineKeyboardButton(" Add Channel",    callback_data="fsub_add_prompt"))
    for ch in channels:
        try:
            chat  = bot.get_chat(ch)
            title = getattr(chat,"title",str(ch))[:20]
        except Exception:
            title = str(ch)
        kb.row(InlineKeyboardButton(f" Remove: {title}", callback_data=f"fsub_rm_{ch}"))
    kb.row(InlineKeyboardButton("Back", callback_data="menu_admin"))
    return kb

def chatbot_toggle_markup(group_id=None) -> InlineKeyboardMarkup:
    kb = InlineKeyboardMarkup()
    suffix = f"_{group_id}" if group_id else "_global"
    kb.row(
        InlineKeyboardButton("Enable",  callback_data=f"cb_enable{suffix}"),
        InlineKeyboardButton("Disable", callback_data=f"cb_disable{suffix}"),
    )
    kb.row(InlineKeyboardButton("Back", callback_data="menu_admin"))
    return kb

def ads_panel_markup() -> InlineKeyboardMarkup:
    ads_on = sync_get_ads_enabled()
    kb = InlineKeyboardMarkup()
    if ads_on:
        kb.row(InlineKeyboardButton(" Disable Ads", callback_data="ads_off"))
    else:
        kb.row(InlineKeyboardButton(" Enable Ads",  callback_data="ads_on"))
    kb.row(InlineKeyboardButton(" Add New Ad", callback_data="ads_add_prompt"))
    ads = sync_get_ads()
    for ad in ads:
        ad_id   = str(ad.get("_id",""))
        ad_type = ad.get("type","text")
        preview = (ad.get("caption","") or "")[:20] or f"[{ad_type}]"
        icon    = {"photo":"","video":"","audio":"","text":""}.get(ad_type,"")
        kb.row(InlineKeyboardButton(f"{icon} {preview}…", callback_data=f"ads_view_{ad_id}"),
               InlineKeyboardButton(" Delete",          callback_data=f"ads_del_{ad_id}"))
    kb.row(InlineKeyboardButton("Back", callback_data="menu_admin"))
    return kb

_pending = {}

def _expect(uid: int, action: str, **kw):
    _pending[uid] = {"action": action, **kw}
    try:
        sync_set_pending(uid, action, kw)
    except Exception:
        pass

def _get_pending(uid: int) -> dict:
    mem = _pending.pop(uid, None)
    try:
        db_val = sync_pop_pending(uid)
        return db_val or mem
    except Exception:
        return mem

def _peek_pending(uid: int) -> dict:
    mem = _pending.get(uid, None)
    if mem:
        return mem
    try:
        return sync_peek_pending(uid)
    except Exception:
        return None

@bot.message_handler(content_types=["write_access_allowed"])
def handle_write_access_allowed(msg):
    """Greet users invited via Bot API 10.5 https://t.me/botinvite/KizoraAi or WriteAccessAllowed."""
    uid = msg.from_user.id
    sync_get_user(uid)
    name = _safe_display_name(msg.from_user, fallback="there")
    waa = getattr(msg, "write_access_allowed", None)
    inviter = getattr(waa, "inviter", None) if waa else None
    inv_name = _safe_display_name(inviter, fallback="") if inviter else ""
    note = f" (invited by <b>{inv_name}</b>)" if inv_name else ""
    send_rich(
        bot,
        msg.chat.id,
        f"{pe('sparkle')} <b>Welcome to Kizora AI, {name}</b>{note}!\n\n"
        f"Ask anything in natural text — live web search, domain/DNS tables, TON analytics, PDFs, FLUX images, or Stars upgrades.",
        effect_key="party",
    )


def register_scoped_commands() -> bool:
    """Register Bot API 10.x scoped commands across Private Chats, Groups (with ephemeral /help), and Admins."""
    scopes = [
        (
            {"type": "all_private_chats"},
            [
                {"command": "start", "description": "Start or manage Kizora AI"},
                {"command": "newchat", "description": "Start a fresh conversation context"},
                {"command": "model", "description": "Switch Kizora model tier"},
                {"command": "search", "description": "Run live web search"},
                {"command": "img", "description": "Generate an AI image"},
                {"command": "video", "description": "Generate an AI video"},
                {"command": "remind", "description": "Set a reminder or schedule"},
                {"command": "widget", "description": "Open interactive Kizora Hub"},
                {"command": "stars", "description": "Upgrade plan with Telegram Stars"},
                {"command": "private", "description": "Toggle private memory mode"},
                {"command": "help", "description": "Show Kizora capabilities"},
            ],
        ),
        (
            {"type": "all_group_chats"},
            [
                {"command": "start", "description": "Activate Kizora in group"},
                {"command": "summarize", "description": "Summarize recent group messages"},
                {"command": "newchat", "description": "Start fresh thread context"},
                {"command": "help", "description": "Private Kizora quick guide", "is_ephemeral": True},
            ],
        ),
        (
            {"type": "all_chat_administrators"},
            [
                {"command": "chatbot", "description": "Toggle auto-reply in this group"},
                {"command": "summarize", "description": "Summarize recent group messages"},
                {"command": "newchat", "description": "Start fresh thread context"},
                {"command": "help", "description": "Private Kizora quick guide", "is_ephemeral": True},
            ],
        ),
        (
            {"type": "default"},
            [
                {"command": "start", "description": "Open Kizora AI"},
                {"command": "help", "description": "Show Kizora capabilities"},
            ],
        ),
    ]
    all_ok = True
    for scope, cmds in scopes:
        res = _api_call("setMyCommands", {"scope": scope, "commands": cmds})
        if not res.get("ok"):
            # Fallback cleanly if older validator rejects is_ephemeral on BotCommand
            clean_cmds = [{k: v for k, v in c.items() if k != "is_ephemeral"} for c in cmds]
            res2 = _api_call("setMyCommands", {"scope": scope, "commands": clean_cmds})
            all_ok = all_ok and bool(res2.get("ok"))
    return all_ok


@bot.message_handler(commands=["start","help"])
def cmd_start(msg):
    uid, name, uname, _ = _effective_sender(msg)
    sync_touch_user_identity(uid, first_name=name, username=uname)
    lang = ulang(uid)
    if not name or name == "User":
        name = "there"

    not_joined = check_fsub(uid, msg.chat.id)
    if not_joined:
        bot.reply_to(
            msg,
            "\n"
            "   ᴊᴏɪɴ ʀᴇQᴜɪʀᴇᴅ\n"
            "\n\n"
            " Please join the required channels/groups to use this bot.",
            reply_markup=fsub_markup(not_joined),
            parse_mode="HTML",
        )
        return

    raw_cmd = (getattr(msg, "text", None) or "").strip()
    parts = raw_cmd.split(None, 1)
    cmd_head = parts[0].lower().split("@")[0] if parts else "/start"
    start_arg = parts[1].strip() if len(parts) > 1 else ""
    thread_id = getattr(msg, "message_thread_id", None) or None

    # Telegram Business "Manage Bot" deep link: /start bizChat<partner_chat_id>
    if msg.chat.type == "private" and start_arg.startswith("bizChat"):
        partner_raw = start_arg[len("bizChat"):].strip()
        try:
            partner_cid = int(partner_raw)
        except Exception:
            partner_cid = 0
        if partner_cid:
            from models.db import sync_get_business_client
            crm_contact = sync_get_business_client(uid, partner_cid)
            if not crm_contact:
                send_rich(
                    bot,
                    msg.chat.id,
                    "<b>Client not found.</b><p>This chat is not in your Business CRM.</p>",
                    reply_to=msg.message_id,
                    message_thread_id=thread_id,
                )
                return
            cfg = sync_get_business_chat_mode(partner_cid)
            partner_label = crm_contact.get("partner_name") or f"Chat {partner_cid}"
            topics = ", ".join(crm_contact.get("topics") or []) or "No topic tags yet"
            fact_count = len(crm_contact.get("business_facts") or [])
            biz_html = (
                f"{pe('sparkle')} <h3>Business Chat Control — {partner_label}</h3>\n"
                f"<table bordered striped compact>"
                f"<tr><th>Chat ID</th><td><code>{partner_cid}</code></td></tr>"
                f"<tr><th>Reply Mode</th><td><code>{cfg.get('mode', 'branded')}</code></td></tr>"
                f"<tr><th>Auto-Reply</th><td><b>{'ON' if cfg.get('auto_reply') else 'OFF'}</b></td></tr>"
                f"<tr><th>Business facts</th><td>{fact_count}/{config.CLIENT_MEMORY_MAX_FACTS}</td></tr>"
                f"</table>\n"
                f"<blockquote><b>Topics:</b> {topics}<br>New raw DM text is not stored; older text is hidden pending owner-confirmed purge.</blockquote>"
            )
            kb = buttons_from_tool_specs([
                {"text": "Review Client Facts", "prompt": f"Review business facts for client chat_id={partner_cid}", "style": "primary", "emoji_key": "search"},
                {"text": "Ghost Mode", "prompt": f"Set Business PM mode for chat_id={partner_cid} to ghost", "emoji_key": "lock"},
                {"text": "Branded Mode", "prompt": f"Set Business PM mode for chat_id={partner_cid} to branded", "emoji_key": "sparkle"},
            ], include_feedback=False, uid=uid)
            send_rich(bot, msg.chat.id, biz_html, reply_to=msg.message_id, reply_markup=kb, message_thread_id=thread_id)
            return

    # Ephemeral private /help inside Groups so public group timelines stay clutter-free
    if cmd_head == "/help" and msg.chat.type in ("group", "supergroup"):
        _, bot_uname = _get_bot_identity()
        tag = f"@{bot_uname}" if bot_uname else "@KizoraAi"
        help_html = (
            f"{pe('sparkle')} <h3>Kizora AI — Group Quick Guide</h3>\n"
            f"<ul>"
            f"<li>Mention <code>{tag}</code> or start with <b>Kizora ...</b></li>"
            f"<li>Reply to any of my messages to continue in thread</li>"
            f"<li>Ask me to create live <b>Polls</b>, <b>Quizzes</b>, <b>PDFs</b>, <b>Images</b>, or <b>Web Searches</b></li>"
            f"<li>Admins can toggle auto-reply anytime via <code>/chatbot on</code> or <code>/chatbot off</code></li>"
            f"</ul>\n"
            f"<footer>Only you can see this ephemeral help message.</footer>"
        )
        send_ephemeral_rich(
            bot,
            text=help_html,
            chat_id=msg.chat.id,
            receiver_user_id=uid,
            reply_to=msg.message_id,
            message_thread_id=thread_id,
        )
        return

    if cmd_head == "/help":
        send_rich(
            bot,
            msg.chat.id,
            _build_capabilities_text(uid),
            reply_to=msg.message_id,
            reply_markup=_capabilities_markup(uid),
            message_thread_id=thread_id,
        )
        return

    text = _build_welcome(uid, name, lang)
    sync_log_chat_message(msg.chat.id, uid, name, "user", raw_cmd or "/start", thread_id=thread_id or 0)
    sync_log_chat_message(msg.chat.id, 0, "Kizora AI", "assistant", text, thread_id=thread_id or 0)
    send_rich(
        bot,
        msg.chat.id,
        text,
        reply_to=msg.message_id,
        reply_markup=None,
        message_thread_id=thread_id,
    )


def _safe_display_name(user_obj, fallback: str = "there") -> str:
    raw = (getattr(user_obj, "first_name", None) or "").strip()
    cleaned = re.sub(r"[\u200b-\u200f\u202a-\u202e\u2060\u3164\ufe0e\ufe0f<>]+", "", raw).strip()
    if cleaned:
        return cleaned
    uname = (getattr(user_obj, "username", None) or "").strip()
    return f"@{uname}" if uname else fallback


_GREETING_VARIANTS = (
    lambda name: f"Hey{', <b>' + name + '</b>' if name and name != 'there' else ''}, welcome back! 👋\n\nWhat are we getting into today?",
    lambda name: f"Good to see you again{', <b>' + name + '</b>' if name and name != 'there' else ''}! 👋\n\nFresh start — what do you need today?",
    lambda name: f"Hello again{', <b>' + name + '</b>' if name and name != 'there' else ''}! ✨\n\nWhat would you like to explore or build right now?",
    lambda name: f"Ready whenever you are{', <b>' + name + '</b>' if name and name != 'there' else ''}.\n\nAsk anything, drop a link, or check live updates.",
    lambda name: f"Hey{', <b>' + name + '</b>' if name and name != 'there' else ''} — Kizora is tuned in.\n\nWhat’s on your mind today?",
    lambda name: f"Back in action{', <b>' + name + '</b>' if name and name != 'there' else ''}.\n\nTell me what you want to check, create, or look up.",
)


def _build_welcome(uid: int, name: str, lang: str) -> str:
    cleaned = re.sub(r"[\u200b-\u200f\u202a-\u202e\u2060\u3164\ufe0e\ufe0f<>]+", "", name or "").strip()
    return random.choice(_GREETING_VARIANTS)(cleaned or "there")

@bot.message_handler(commands=["swv"])
def cmd_swv(msg):
    uid = msg.from_user.id
    if not is_admin(uid):
        bot.reply_to(msg, " <b>Admins only.</b>", parse_mode="HTML"); return

    reply = msg.reply_to_message
    if not reply or not reply.video:
        bot.reply_to(
            msg,
            " <b>Usage:</b>  Reply to a video with <code>/swv</code>\n\n"
            "The video (with its caption) will be saved as the welcome message.\n"
            "Inline buttons from /start menu will be added automatically.",
            parse_mode="HTML"
        ); return

    file_id = reply.video.file_id
    caption = reply.caption or ""
    sync_set_welcome_video(file_id, caption)
    bot.send_message(
        msg.chat.id,
        "<b>Welcome video saved!</b>\n\n"
        "New users will see this video on /start.\n"
        f" Caption: <code>{caption[:100] or '(none)'}</code>\n\n"
        "Use /swv on a new video to update, or clear via admin panel.",
        parse_mode="HTML",
        reply_markup=admin_panel_markup()
    )

def lang_select_markup() -> InlineKeyboardMarkup:
    kb   = InlineKeyboardMarkup()
    row  = []
    for code, name, _ in LANGUAGES:
        row.append(InlineKeyboardButton(name, callback_data=f"cb_lang_{code}"))
        if len(row) == 3:
            kb.row(*row)
            row = []
    if row:
        kb.row(*row)
    return kb

@bot.message_handler(commands=["lang"])
def cmd_lang(msg):
    uid  = msg.from_user.id
    lang = ulang(uid)
    bot.reply_to(
        msg,
        f"<b>{t('lang.header', lang)}</b>",
        parse_mode="HTML",
        reply_markup=lang_select_markup()
    )

MODEL_LABELS = {
    "fast": " Fast Response  (Llama 3.3 70B)",
}

def umodel(uid: int) -> str:
    return sync_get_user_model(uid)


def model_select_markup(current: str = "auto:smart") -> dict:
    rows = []
    for key, info in MODEL_CATALOG.items():
        active = key == current
        rows.append([
            btn(
                f"{'✅ ' if active else '• '}{info['label']}",
                callback_data=f"set_model_{key}",
                style="primary" if active else None,
            )
        ])
    rows.append([btn("◀️ Back", callback_data="menu_back")])
    return rows_markup(rows)


def _model_text(current: str) -> str:
    info = MODEL_CATALOG.get(current, MODEL_CATALOG["auto:smart"])
    rows_html = "".join(
        f"<tr><td><b>{v['label']}</b>{' ✓' if k == current else ''}</td><td>{v['desc']}</td></tr>"
        for k, v in MODEL_CATALOG.items()
    )
    return (
        f"{pe('robot')} <h3>Kizora AI Models</h3>\n"
        f"<p>Active: <b>{info['label']}</b></p>\n"
        f"<table bordered striped compact><tr><th>Model</th><th>Specialty</th></tr>{rows_html}</table>"
    )


@bot.message_handler(commands=["model"])
def cmd_model(msg):
    uid = msg.from_user.id
    cur = umodel(uid)
    send_rich(bot, msg.chat.id, _model_text(cur), reply_to=msg.message_id, reply_markup=model_select_markup(cur))


# ───────────────── Kizora Rich Commands ─────────────────

@bot.message_handler(commands=["widget"])
def cmd_widget(msg):
    uid = msg.from_user.id
    b = sync_get_user_bundle(uid)
    mlabel = MODEL_CATALOG.get(b["ai_model"], MODEL_CATALOG["auto:smart"])["label"]
    w_html = build_kizora_hub_widget(
        msg.from_user.first_name or "User",
        b["plan"],
        mlabel,
        b["credits"],
        b["private_mode"],
    )
    send_widget(
        bot,
        msg.chat.id,
        w_html,
        height=270,
        caption=f"{pe('sparkle')} <b>Kizora Interactive Hub</b>",
        reply_markup=rows_markup([[btn("🧠 Switch Model", callback_data="kizora_models", style="primary"), btn("◀️ Menu", callback_data="menu_back")]]),
        fallback_rich_html=_build_welcome(uid, msg.from_user.first_name or "there", ulang(uid)),
    )


@bot.message_handler(commands=["search", "web"])
def cmd_search(msg):
    uid = msg.from_user.id
    parts = (msg.text or "").split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        send_rich(
            bot,
            msg.chat.id,
            f"{pe('search')} <h3>Live Web Search</h3>\n<p>Usage: <code>/search your query here</code></p>",
            reply_to=msg.message_id,
        )
        return
    q = parts[1].strip()
    card = AnimatedThinkingCard(
        bot,
        msg.chat.id,
        reply_to=msg.message_id,
        message_thread_id=getattr(msg, "message_thread_id", None),
    )
    card.start(f"Searching web for: {q[:60]}...")
    hits = web_search_free(q, max_results=6)
    res = run_agent_turn(
        f"Synthesize a clear, accurate, rich HTML answer for the query '{q}' using these live web search results:\n{json.dumps(hits, ensure_ascii=False)}",
        uid=uid,
        first_name=msg.from_user.first_name or "User",
        username=msg.from_user.username or "None",
        model_key=sync_get_user_model(uid),
        chat_id=msg.chat.id,
        enable_tools=False,
    )
    src_links = "".join(
        f'<li><a href="{h["url"]}">{h["title"][:70]}</a></li>'
        for h in hits[:5] if h.get("url")
    )
    body = res.get("response", "")
    if src_links:
        body += f"\n\n<details><summary>🌐 Sources ({len(hits)})</summary><ul>{src_links}</ul></details>"
    card.stream_finish(body, footer_html=f"{MODEL_CATALOG.get(sync_get_user_model(uid), MODEL_CATALOG['auto:smart'])['label']} • Live Web")


@bot.message_handler(commands=["private"])
def cmd_private(msg):
    uid = msg.from_user.id
    parts = (msg.text or "").split(maxsplit=1)
    arg = parts[1].strip().lower() if len(parts) > 1 else ""
    if arg in ("on", "1", "true"):
        set_private_mode(uid, True)
    elif arg in ("off", "0", "false"):
        set_private_mode(uid, False)
    else:
        set_private_mode(uid, not is_private_mode(uid))
    now = is_private_mode(uid)
    send_rich(
        bot,
        msg.chat.id,
        f"{pe('lock')} <b>Private Mode: {'ON' if now else 'OFF'}</b>\n\n"
        + ("Zero-retention active: chats and memories are NOT saved." if now else "Persistent cross-context memory is active."),
        reply_to=msg.message_id,
    )


@bot.message_handler(commands=["emojis"])
def cmd_emojis(msg):
    arg = ((msg.text or "").split(maxsplit=1)[1:2] or [""])[0].strip().lower()
    if arg in ("on", "1"):
        set_premium_emojis_enabled(True)
    elif arg in ("off", "0"):
        set_premium_emojis_enabled(False)
    else:
        set_premium_emojis_enabled(not premium_emojis_enabled())
    state = "ON" if premium_emojis_enabled() else "OFF"
    send_rich(bot, msg.chat.id, f"{pe('sparkle')} <b>Telegram Premium Emojis: {state}</b>", reply_to=msg.message_id)


@bot.message_handler(commands=["memory"])
def cmd_memory(msg):
    uid = msg.from_user.id
    parts = (msg.text or "").split(maxsplit=2)
    sub = parts[1].lower() if len(parts) > 1 else ""
    if sub == "clear":
        cnt = clear_memories(uid)
        send_rich(bot, msg.chat.id, f"{pe('check')} Cleared <b>{cnt}</b> memories.", reply_to=msg.message_id)
        return
    if sub == "add" and len(parts) > 2:
        mid = add_memory(uid, parts[2], category="manual", chat_id=msg.chat.id)
        if not mid:
            send_rich(bot, msg.chat.id, f"{pe('lock')} Private Mode is ON — turn it off with <code>/private off</code> to save memories.", reply_to=msg.message_id)
        else:
            send_rich(bot, msg.chat.id, f"{pe('brain')} Saved memory: <i>{parts[2]}</i>", reply_to=msg.message_id)
        return
    mems = list_memories(uid, limit=15)
    lines = [f"{pe('brain')} <b>Your Persistent Memories</b>\n"]
    for m in mems[:12]:
        lines.append(f"• <code>[{m.get('category', 'fact')}]</code> {m.get('content', '')}")
    if not mems:
        lines.append("<i>Empty. Use <code>/memory add I prefer Python</code> or chat naturally.</i>")
    send_rich(bot, msg.chat.id, "\n".join(lines), reply_to=msg.message_id)


@bot.message_handler(commands=["remind"])
def cmd_remind(msg):
    uid = msg.from_user.id
    raw = (msg.text or "").split(maxsplit=1)
    if len(raw) < 2:
        send_rich(
            bot,
            msg.chat.id,
            f"{pe('bell')} <b>Usage:</b>\n"
            f"<code>/remind in 15m | Check server logs</code>\n"
            f"<code>/remind daily 08:30 | Morning briefing</code>",
            reply_to=msg.message_id,
        )
        return
    body = raw[1].strip()
    if "|" in body:
        when, task = [x.strip() for x in body.split("|", 1)]
    else:
        tokens = body.split()
        if len(tokens) >= 3 and tokens[0].lower() in ("in", "daily", "tomorrow"):
            when = " ".join(tokens[:2])
            task = " ".join(tokens[2:])
        else:
            when, task = "in 10m", body
    res = schedule_from_text(uid, msg.chat.id, when, task)
    send_rich(
        bot,
        msg.chat.id,
        f"{pe('bell')} <b>Reminder Scheduled</b>\nTask: {res['task']}\nWhen: <code>{res['run_at'][:19]} UTC</code> ({res['recurring']})",
        reply_to=msg.message_id,
    )


@bot.message_handler(commands=["schedules"])
def cmd_schedules(msg):
    uid = msg.from_user.id
    items = list_user_schedules(uid)
    lines = [f"{pe('bell')} <b>Active Schedules</b>\n"]
    for it in items[:15]:
        lines.append(f"• <code>{it['id'][:8]}</code> [{it.get('recurring') or it.get('run_at', '')[:16]}] {it.get('text', '')}")
    if not items:
        lines.append("<i>No active schedules.</i>")
    send_rich(bot, msg.chat.id, "\n".join(lines), reply_to=msg.message_id)


@bot.message_handler(commands=["schedulepost"])
def cmd_schedulepost(msg):
    uid = msg.from_user.id
    raw = (msg.text or "").split(maxsplit=1)
    if len(raw) < 2 or raw[1].count("|") < 2:
        send_rich(
            bot,
            msg.chat.id,
            f"{pe('rocket')} <b>Usage:</b>\n<code>/schedulepost @mychannel | in 1h | Good morning everyone!</code>",
            reply_to=msg.message_id,
        )
        return
    target_chat, when, text = [x.strip() for x in raw[1].split("|", 2)]
    res = schedule_from_text(uid, msg.chat.id, when, text, kind="scheduled_post", target_chat=target_chat)
    send_rich(
        bot,
        msg.chat.id,
        f"{pe('rocket')} <b>Post Scheduled</b>\nTarget: <code>{target_chat}</code>\nWhen: <code>{res['run_at'][:19]} UTC</code>",
        reply_to=msg.message_id,
    )


@bot.message_handler(commands=["summarize"])
def cmd_summarize(msg):
    uid = msg.from_user.id
    parts = (msg.text or "").split()
    limit = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 50
    card = AnimatedThinkingCard(
        bot,
        msg.chat.id,
        reply_to=msg.message_id,
        message_thread_id=getattr(msg, "message_thread_id", None),
    )
    card.start("Summarizing recent group conversation...")
    msgs = sync_get_group_messages(msg.chat.id, limit=limit)
    if not msgs:
        card.stream_finish("No recent group messages captured yet. Chat in this group with Kizora present and run <code>/summarize</code>.")
        return
    transcript = "\n".join(f"{m.get('sender', 'User')}: {m.get('text', '')}" for m in msgs[-50:])
    res = run_agent_turn(
        f"Summarize these {len(msgs)} group messages into Key Topics, Decisions, and Action Items:\n\n{transcript}",
        uid=uid,
        model_key="auto:fast",
        enable_tools=False,
        chat_id=msg.chat.id,
    )
    card.stream_finish(res.get("response", ""), footer_html=f"Summarized {len(msgs)} messages")


@bot.message_handler(commands=["connect", "apps"])
def cmd_connect_removed(msg):
    thread_id = getattr(msg, "message_thread_id", None) or None
    send_rich(
        bot,
        msg.chat.id,
        f"{pe('sparkle')} <b>Kizora AI</b>\n\nApp connectors are turned off — just talk to me directly here or inside any topic!",
        reply_to=msg.message_id,
        reply_markup=feedback_markup(),
        message_thread_id=thread_id,
    )


@bot.message_handler(commands=["wallet", "ton"])
def cmd_wallet(msg):
    uid = msg.from_user.id
    w = get_wallet_summary(uid)
    kb = rows_markup([
        [btn("Copy Address", copy_text=w["address"], style="primary")],
        [btn("Testnet", callback_data="ton_net_testnet"), btn("Mainnet", callback_data="ton_net_mainnet")],
    ])
    send_rich(
        bot,
        msg.chat.id,
        f"{pe('wallet')} <h3>TON Wallet</h3>\n"
        f"<table bordered striped compact>"
        f"<tr><th>Network</th><td><b>{w['network'].upper()}</b></td></tr>"
        f"<tr><th>Balance</th><td><b>{w['balance_ton']} TON</b></td></tr>"
        f"<tr><th>Tx Limit</th><td><code>{w['max_tx_ton']} TON</code></td></tr>"
        f"</table>\n"
        f"<p>Address: <code>{w['address']}</code></p>"
        f"<footer>Send intent: /tonsend &lt;address&gt; &lt;amount&gt;</footer>",
        reply_to=msg.message_id,
        reply_markup=kb,
    )


@bot.message_handler(commands=["tonsend"])
def cmd_tonsend(msg):
    uid = msg.from_user.id
    parts = (msg.text or "").split()
    if len(parts) < 3:
        send_rich(bot, msg.chat.id, "Usage: <code>/tonsend &lt;ton_address&gt; &lt;amount&gt;</code>", reply_to=msg.message_id)
        return
    try:
        amt = float(parts[2])
    except ValueError:
        send_rich(bot, msg.chat.id, "Invalid TON amount.", reply_to=msg.message_id)
        return
    res = sign_transfer_intent(uid, parts[1], amt)
    if res.get("status") == "signed_intent":
        kb = InlineKeyboardMarkup()
        kb.row(InlineKeyboardButton("💎 Open in Tonkeeper", url=res["deeplink"]))
        send_rich(
            bot,
            msg.chat.id,
            f"{pe('wallet')} <b>Signed Transfer Intent Ready</b>\n"
            f"To: <code>{res['to']}</code>\n"
            f"Amount: <b>{res['amount_ton']} TON</b> ({res['network']})\n"
            f"Sig: <code>{res['signature_prefix']}...</code>",
            reply_to=msg.message_id,
            reply_markup=kb,
        )
    else:
        send_rich(bot, msg.chat.id, f"⚠️ {res.get('message', 'Transfer blocked.')}", reply_to=msg.message_id)


@bot.message_handler(commands=["stars"])
def cmd_stars(msg):
    send_rich(
        bot,
        msg.chat.id,
        f"{pe('sparkle')} <h3>Kizora Stars Store</h3>\n\n<p>Select a plan or credit pack below to pay with Telegram Stars (XTR):</p>",
        reply_to=msg.message_id,
        reply_markup=_stars_store_markup(include_back=False),
        message_thread_id=getattr(msg, "message_thread_id", None),
    )


@bot.pre_checkout_query_handler(func=lambda q: True)
def handle_pre_checkout(pre_checkout_query):
    bot.answer_pre_checkout_query(pre_checkout_query.id, ok=True)


@bot.message_handler(content_types=["successful_payment"])
def handle_successful_payment(msg):
    uid = msg.from_user.id
    sp = msg.successful_payment
    res = fulfill_star_payment(
        uid=uid,
        payload=sp.invoice_payload,
        total_stars=sp.total_amount,
        charge_id=sp.telegram_payment_charge_id,
    )
    send_rich(
        bot,
        msg.chat.id,
        f"{pe('star')} <b>Payment Confirmed!</b>\n\n"
        f"Item: <b>{res.get('title', sp.invoice_payload)}</b>\n"
        f"Credits Added: <b>{res.get('credits_added', 0)}</b>",
        reply_to=msg.message_id,
        effect_key="party",
    )


# ───────────────── Official Telegram Business Handlers ─────────────────

def _resolve_business_owner(conn_id: str) -> dict:
    """Resolve the Telegram account owner for a Business connection (cached in DB)."""
    owner = sync_get_business_owner(conn_id) or {}
    if owner.get("uid"):
        return {
            "uid": int(owner["uid"]),
            "first_name": owner.get("first_name") or owner.get("username") or "Owner",
            "username": owner.get("username") or "",
        }
    try:
        res = requests.get(
            f"https://api.telegram.org/bot{config.BOT_TOKEN}/getBusinessConnection",
            params={"business_connection_id": conn_id},
            timeout=6,
        ).json()
        if res.get("ok") and isinstance(res.get("result"), dict):
            u = res["result"].get("user") or {}
            oid = int(u.get("id") or 0)
            fname = _safe_display_name(type("_U", (), u)(), fallback=u.get("username") or "Owner")
            uname = u.get("username") or ""
            if oid:
                sync_save_tg_account(oid, username=uname, first_name=fname, business_conn_id=conn_id)
                return {"uid": oid, "first_name": fname, "username": uname}
    except Exception:
        pass
    return {"uid": 0, "first_name": "Owner", "username": ""}


def _telegram_media_caption(rich_html: str) -> str:
    caption = to_classic_html(rich_html or "").strip()
    plain_caption = html_lib.unescape(re.sub(r"<[^>]+>", "", caption)).strip()
    if len(plain_caption) <= 1024:
        return caption
    short = plain_caption[:950].rsplit(" ", 1)[0].strip()
    return f"<b>{html_lib.escape(short)}…</b>"


def _telegram_photo_markup(reply_markup):
    if not isinstance(reply_markup, dict):
        return reply_markup
    from services.tg_ui import _dict_to_telebot_markup, _serialize_markup
    return _dict_to_telebot_markup(_serialize_markup(reply_markup, strip_icons=True))


def _send_generated_media(
    chat_id: int,
    res: dict,
    thread_id: int = 0,
    business_connection_id: str = None,
    response_html: str = "",
    reply_markup=None,
    reply_to: int = None,
):
    """Send generated PDFs, files, FLUX images, and LTX videos cleanly in PM, Groups, Topics & Business DMs."""
    import io as _io
    base_kw: dict = {"parse_mode": "HTML"}
    if thread_id:
        base_kw["message_thread_id"] = int(thread_id)
    if business_connection_id:
        base_kw["business_connection_id"] = business_connection_id
    response_caption = _telegram_media_caption(response_html)
    photo_markup = _telegram_photo_markup(reply_markup) if reply_markup else None
    caption_sent = False
    markup_sent = False
    reply_sent = False
    delivery_failures = []

    def _send_as_document(data: bytes, filename: str, kwargs: dict):
        fobj = _io.BytesIO(data)
        fobj.name = filename
        bot.send_document(chat_id, fobj, **kwargs)

    for pdf_doc in (res.get("pdfs") or [])[:2]:
        try:
            fobj = _io.BytesIO(pdf_doc["bytes"])
            fname = pdf_doc.get("filename") or "kizora_document.pdf"
            fobj.name = fname
            bot.send_document(chat_id, fobj, caption=f"<b>{pdf_doc.get('title', 'Document')}</b>", **base_kw)
        except Exception as _pe:
            delivery_failures.append("document")
            print(f"[media pdf] error: {_pe}")

    imgs = list(res.get("images") or [])[:12]
    if imgs:
        img = imgs[0]
        img_ref = img.get("url") if isinstance(img, dict) else img
        img_bytes = img.get("bytes") if isinstance(img, dict) else None
        if img_ref or img_bytes:
            try:
                photo = _io.BytesIO(img_bytes) if img_bytes else img_ref
                if img_bytes:
                    photo.name = img.get("filename") or "kizora_image.webp"
                kwargs = dict(base_kw)
                kwargs["caption"] = response_caption or (
                    (img.get("caption") if isinstance(img, dict) else "") or "Generated by Kizora AI"
                )
                used_markup = bool(response_caption and reply_markup)
                if used_markup:
                    kwargs["reply_markup"] = photo_markup
                used_reply = bool(reply_to and not reply_sent)
                if used_reply:
                    kwargs["reply_to_message_id"] = int(reply_to)
                bot.send_photo(chat_id, photo, **kwargs)
                caption_sent = bool(response_caption)
                markup_sent = used_markup
                reply_sent = used_reply
            except Exception as _ie:
                print(f"[media img] error: {_ie}")
                if img_bytes:
                    try:
                        _send_as_document(
                            img_bytes,
                            img.get("filename") or "kizora_image.webp",
                            kwargs,
                        )
                        caption_sent = bool(response_caption)
                        markup_sent = used_markup
                        reply_sent = used_reply
                    except Exception as _de:
                        delivery_failures.append("photo")
                        print(f"[media img document fallback] error: {_de}")
                else:
                    delivery_failures.append("photo")

    remaining_imgs = imgs[1:]
    url_only_imgs = [
        im for im in remaining_imgs
        if (im.get("url") if isinstance(im, dict) else im) and not (isinstance(im, dict) and im.get("bytes"))
    ]
    byte_imgs = [im for im in remaining_imgs if isinstance(im, dict) and im.get("bytes")]

    if len(url_only_imgs) >= 2:
        try:
            from telebot.types import InputMediaPhoto
            mg_kw: dict = {}
            if thread_id:
                mg_kw["message_thread_id"] = int(thread_id)
            if business_connection_id:
                mg_kw["business_connection_id"] = business_connection_id
            for chunk_start in range(0, len(url_only_imgs), 10):
                chunk = url_only_imgs[chunk_start : chunk_start + 10]
                album = []
                for idx_a, im in enumerate(chunk):
                    ref = im.get("url") if isinstance(im, dict) else im
                    cap = (im.get("caption") or "") if isinstance(im, dict) else ""
                    if ref:
                        album.append(InputMediaPhoto(ref, caption=(cap[:1024] if (idx_a == 0 and cap) else None), parse_mode="HTML" if (idx_a == 0 and cap) else None))
                if album:
                    bot.send_media_group(chat_id, album, **mg_kw)
            url_only_imgs = []
        except Exception as _mge:
            print(f"[media album] fallback: {_mge}")

    for img in url_only_imgs:
        try:
            img_ref = img.get("url") if isinstance(img, dict) else img
            if img_ref:
                bot.send_photo(chat_id, img_ref, caption=(img.get("caption") or "")[:1024] if isinstance(img, dict) else "", **base_kw)
        except Exception as _ie:
            delivery_failures.append("photo")
            print(f"[media img] error: {_ie}")

    for img in byte_imgs:
        try:
            fobj = _io.BytesIO(img["bytes"])
            fobj.name = img.get("filename") or "kizora_image.webp"
            bot.send_photo(chat_id, fobj, caption=(img.get("caption") or ""), **base_kw)
        except Exception as _ie:
            print(f"[media img] error: {_ie}")
            try:
                _send_as_document(
                    img["bytes"],
                    img.get("filename") or "kizora_image.webp",
                    {**base_kw, "caption": (img.get("caption") or "")},
                )
            except Exception as _de:
                delivery_failures.append("photo")
                print(f"[media img document fallback] error: {_de}")

    for vid in (res.get("videos") or [])[:5]:
        try:
            kwargs = dict(base_kw)
            used_caption = bool(response_caption and not caption_sent)
            used_markup = bool(used_caption and reply_markup and not markup_sent)
            if used_caption:
                kwargs["caption"] = response_caption
                if used_markup:
                    kwargs["reply_markup"] = photo_markup
            else:
                kwargs["caption"] = (vid.get("caption") or "Generated by Kizora AI") if isinstance(vid, dict) else "Generated by Kizora AI"
            used_reply = bool(reply_to and not reply_sent)
            if used_reply:
                kwargs["reply_to_message_id"] = int(reply_to)
            if isinstance(vid, dict) and vid.get("bytes"):
                fobj = _io.BytesIO(vid["bytes"])
                fobj.name = vid.get("filename") or "kizora_video.mp4"
                bot.send_video(chat_id, fobj, **kwargs)
            elif isinstance(vid, dict) and vid.get("url"):
                bot.send_video(chat_id, vid["url"], **kwargs)
            caption_sent = caption_sent or used_caption
            markup_sent = markup_sent or used_markup
            reply_sent = reply_sent or used_reply
        except Exception as _ve:
            print(f"[media vid] error: {_ve}")
            if isinstance(vid, dict) and vid.get("bytes"):
                try:
                    _send_as_document(
                        vid["bytes"],
                        vid.get("filename") or "kizora_video.mp4",
                        kwargs,
                    )
                    caption_sent = caption_sent or used_caption
                    markup_sent = markup_sent or used_markup
                    reply_sent = reply_sent or used_reply
                except Exception as _de:
                    delivery_failures.append("video")
                    print(f"[media vid document fallback] error: {_de}")
            else:
                delivery_failures.append("video")

    st_kw = {k: v for k, v in base_kw.items() if k != "parse_mode"}
    for st_id in (res.get("stickers") or [])[:6]:
        try:
            if st_id:
                bot.send_sticker(chat_id, st_id, **st_kw)
        except Exception as _se:
            delivery_failures.append("sticker")
            print(f"[media sticker] error: {_se}")

    for poll_spec in (res.get("polls") or [])[:2]:
        try:
            p_payload = {"chat_id": chat_id, **poll_spec}
            if thread_id:
                p_payload["message_thread_id"] = int(thread_id)
            if business_connection_id:
                p_payload["business_connection_id"] = business_connection_id
            _api_call("sendPoll", p_payload)
        except Exception as _ple:
            print(f"[media poll] error: {_ple}")

    for cl_spec in (res.get("checklists") or [])[:2]:
        try:
            if business_connection_id:
                _api_call("sendChecklist", {
                    "business_connection_id": business_connection_id,
                    "chat_id": chat_id,
                    "checklist": cl_spec,
                })
            else:
                items_html = "".join(f"<li>☐ {t['text']}</li>" for t in (cl_spec.get("tasks") or [])[:30])
                send_rich(
                    bot,
                    chat_id,
                    f"{pe('checklist')} <h3>{cl_spec.get('title', 'Checklist')}</h3>\n<ul>{items_html}</ul>",
                    message_thread_id=thread_id or None,
                )
        except Exception as _cle:
            print(f"[media checklist] error: {_cle}")

    if delivery_failures:
        try:
            send_rich(
                bot,
                chat_id,
                "<h3>Attachment delivery issue</h3><p>I could not attach one or more generated files to this chat. Any items that did send remain attached; please retry for the missing ones.</p>",
                reply_to=reply_to,
                reply_markup=reply_markup,
                business_connection_id=business_connection_id,
                message_thread_id=thread_id or None,
            )
        except Exception as _fe:
            print(f"[media fallback] error: {_fe}")


_FEATURE_GAP_GUIDANCE = {
    "generate_image": "Check the Hugging Face token, model access, and image-generation service health.",
    "generate_video": "Check the Hugging Face token, image upload access, and video-generation service health.",
    "fetch_webpage": "Review the page-fetcher support for the requested public site; do not bypass site access controls.",
    "web_search": "Review search-provider availability and the configured web-search route.",
    "market_analysis": "Review the market-data provider and symbol coverage.",
    "inspect_telegram_profile": "Review public Telegram profile access or configure an authorized account connection.",
    "unsupported_tool": "Add the missing capability through an owner-reviewed update; Kizora does not modify or deploy its own code.",
}


def _feature_gap_owner_uid() -> int:
    admins = getattr(config, "ADMIN_IDS", None) or []
    return int(admins[0]) if admins else 0


def _notify_owner_feature_gap(owner_uid: int, gap: dict, current_chat_id: int = 0) -> bool:
    owner_uid = int(owner_uid or 0)
    if not owner_uid or owner_uid == int(current_chat_id or 0):
        return False
    capability = str((gap or {}).get("capability") or "").strip()
    reason_code = str((gap or {}).get("reason_code") or "").strip()
    if capability not in _FEATURE_GAP_GUIDANCE:
        return False

    from models.db import (
        sync_claim_feature_gap_alert,
        sync_mark_feature_gap_delivery,
        sync_save_action_token,
    )
    if not sync_claim_feature_gap_alert(owner_uid, capability, reason_code):
        return False

    token = sync_save_action_token(owner_uid, {
        "action": "ack_feature_gap",
        "capability": capability,
    })
    markup = InlineKeyboardMarkup()
    markup.add(InlineKeyboardButton("Acknowledge", callback_data=token))
    reason_labels = {
        "provider_not_configured": "Required provider configuration is missing.",
        "provider_unavailable": "The provider is unavailable or denied access.",
        "timeout": "The provider timed out.",
        "tool_failed": "The capability returned an error.",
        "unsupported_tool": "The requested tool is not implemented.",
    }
    html = (
        f"<h3>Feature gap: {html_lib.escape(capability)}</h3>"
        f"<p>{html_lib.escape(reason_labels.get(reason_code, 'The capability could not complete the request.'))}</p>"
        f"<p><b>Suggested next step:</b> {html_lib.escape(_FEATURE_GAP_GUIDANCE[capability])}</p>"
        "<footer>No code changes or deployments happen automatically. Acknowledging this alert allows a later report if the same capability fails again.</footer>"
    )
    try:
        delivered = bool(send_rich(bot, owner_uid, html, reply_markup=markup))
    except Exception as exc:
        print(f"[feature gap alert] delivery failed: {exc}")
        delivered = False
    sync_mark_feature_gap_delivery(owner_uid, capability, delivered)
    return delivered


def _notify_feature_gap_for_request(gap: dict, current_chat_id: int = 0, business_owner_uid: int = 0) -> bool:
    target_uid = int(business_owner_uid or _feature_gap_owner_uid())
    return _notify_owner_feature_gap(target_uid, gap, current_chat_id=current_chat_id)


if hasattr(bot, "business_connection_handler"):
    @bot.business_connection_handler(func=lambda c: True)
    def handle_business_connection(conn):
        try:
            uid = conn.user.id
            fname = _safe_display_name(conn.user, fallback="Owner")
            sync_save_tg_account(
                uid,
                username=getattr(conn.user, "username", "") or "",
                first_name=fname,
                business_conn_id=conn.id if conn.is_enabled else "",
            )
            send_rich(
                bot,
                uid,
                f"{pe('check')} <b>Telegram Business {'Connected' if conn.is_enabled else 'Disconnected'}!</b>\n"
                f"Kizora AI can handle your Business DMs with isolated history and modes (<code>branded</code>, <code>ghost</code>, <code>private</code>).",
                effect_key=("party" if conn.is_enabled else None),
            )
        except Exception as e:
            print(f"[business] Connection handler error: {e}")


_BOT_ME_CACHE: dict = {}


def _token_bot_id() -> int:
    tok = str(getattr(config, "BOT_TOKEN", "") or "").strip()
    head = tok.split(":", 1)[0]
    return int(head) if head.isdigit() else 0


def _get_bot_identity() -> tuple[int, str]:
    if not _BOT_ME_CACHE or not _BOT_ME_CACHE.get("id"):
        try:
            me = bot.get_me()
            bid = getattr(me, "id", 0) or _token_bot_id()
            buname = (getattr(me, "username", "") or "kizoraai").lower()
            if bid:
                _BOT_ME_CACHE["id"] = bid
                _BOT_ME_CACHE["username"] = buname
            return bid, buname
        except Exception:
            return _token_bot_id(), _BOT_ME_CACHE.get("username", "kizoraai")
    return _BOT_ME_CACHE["id"], _BOT_ME_CACHE["username"]


_BOT_LOOP_GUARD: dict[tuple[int, int], tuple[float, str, int]] = {}
_BOT_LOOP_LOCK = threading.Lock()


def _allow_bot_interaction(msg, text: str) -> bool:
    """Bot-to-Bot loop prevention (Telegram spec): dedup, rate-limit, and cap bot chains without blocking humans/anon admins."""
    fu = getattr(msg, "from_user", None)
    if not fu or not getattr(fu, "is_bot", False):
        chat_id = int(getattr(getattr(msg, "chat", None), "id", 0) or 0)
        if chat_id:
            with _BOT_LOOP_LOCK:
                # Human message resets consecutive bot-to-bot depth in that chat
                for k in [k for k in _BOT_LOOP_GUARD if k[0] == chat_id]:
                    ts, h, _ = _BOT_LOOP_GUARD[k]
                    _BOT_LOOP_GUARD[k] = (ts, h, 0)
        return True
    fu_id = int(getattr(fu, "id", 0) or 0)
    # Telegram GroupAnonymousBot (1087968824) & Channel_Bot (136817688) represent group admins/channels
    if fu_id in (1087968824, 136817688):
        return True
    bot_id, _ = _get_bot_identity()
    if bot_id and fu_id == bot_id:
        return False
    chat_id = int(getattr(getattr(msg, "chat", None), "id", 0) or 0)
    now = time.time()
    msg_sig = str(hash((text or "").strip().lower()[:200]))
    key = (chat_id, fu_id)
    with _BOT_LOOP_LOCK:
        last_ts, last_sig, streak = _BOT_LOOP_GUARD.get(key, (0.0, "", 0))
        if (now - last_ts) < 5.0:
            return False
        if msg_sig == last_sig and (now - last_ts) < 30.0:
            return False
        if streak >= 3 and (now - last_ts) < 120.0:
            return False
        _BOT_LOOP_GUARD[key] = (now, msg_sig, streak + 1 if (now - last_ts) < 120.0 else 1)
    return True


def _effective_sender(msg) -> tuple[int, str, str, bool]:
    """Safely resolve (uid, first_name, username, is_anon_admin) for DM, Group, Anonymous Admin, and Channel posts."""
    fu = getattr(msg, "from_user", None)
    sc = getattr(msg, "sender_chat", None)
    chat = getattr(msg, "chat", None)
    chat_id = int(getattr(chat, "id", 0) or 0)
    fu_id = int(getattr(fu, "id", 0) or 0) if fu is not None else 0
    if fu is None or (sc is not None and fu_id in (1087968824, 136817688)):
        sc_id = int(getattr(sc, "id", 0) or 0)
        uid = sc_id or fu_id or chat_id
        first_name = (
            re.sub(r"[<>]+", "", str(getattr(sc, "title", "") or "")).strip()
            or _safe_display_name(fu, "Admin" if sc_id == chat_id else "Channel")
        )
        username = (getattr(sc, "username", None) or (getattr(fu, "username", None) if fu else None) or "None")
        is_anon_admin = bool(sc is not None and chat_id and sc_id == chat_id)
        return uid, first_name, username, is_anon_admin
    return fu_id, _safe_display_name(fu, "User"), (getattr(fu, "username", None) or "None"), False


def _strip_kizora_mention(text: str) -> str:
    _, bot_uname = _get_bot_identity()
    s = (text or "").strip()
    if bot_uname:
        s = re.sub(rf"(?<!\S)@{re.escape(bot_uname)}\b", "", s, flags=re.I)
    s = re.sub(r"^\s*kizora(?:ai|bot)?[\s,:;-]+", "", s, flags=re.I)
    return re.sub(r"\s{2,}", " ", s).strip()


def handle_guest_message(guest_msg: dict):
    """Handle Telegram Bot API 10.x guest_message (direct @KizoraAi call in any external chat)."""
    if not isinstance(guest_msg, dict):
        return
    gq_id = str(guest_msg.get("guest_query_id") or "").strip()
    if not gq_id:
        return
    sender = guest_msg.get("from") or {}
    if sender.get("is_bot"):
        return
    uid = int(sender.get("id") or 0)
    if not uid:
        return
    first_name = re.sub(r"[<>]+", "", str(sender.get("first_name") or "").strip()) or "User"
    username = str(sender.get("username") or "None")
    chat_obj = guest_msg.get("chat") or {}
    chat_id = int(chat_obj.get("id") or uid)
    raw_text = str(guest_msg.get("text") or guest_msg.get("caption") or "").strip()
    clean_q = _strip_kizora_mention(raw_text) or raw_text

    rep = guest_msg.get("reply_to_message") or {}
    rep_txt = str(rep.get("text") or rep.get("caption") or "").strip()
    rep_from = str((rep.get("from") or {}).get("first_name") or "User")
    if rep_txt:
        full_query = f'[Replying to {rep_from}: "{rep_txt[:700]}"]\n{clean_q or "help with this message"}'.strip()
    else:
        full_query = clean_q or "hi"

    theme = pick_question_theme(full_query)
    init_res = answer_guest_query(gq_id, f"{pe(theme['icon_key'], '🧠')} <i>{theme['stage']}</i>", title="Kizora AI")
    inline_mid = str(((init_res.get("result") or {}) if isinstance(init_res, dict) else {}).get("inline_message_id") or "")

    bundle = sync_get_user_bundle(uid)
    chosen_model = bundle["ai_model"] if bundle["ai_model"].startswith("auto:") else "auto:smart"

    def _on_guest_status(stage: str):
        if inline_mid and stage:
            edit_inline_rich(inline_mid, f"{pe(theme['icon_key'], '🧠')} <i>{stage}</i>")

    res = run_agent_turn(
        query=full_query,
        uid=uid,
        first_name=first_name,
        username=username,
        history=[],
        model_key=chosen_model,
        persona=bundle["persona"],
        chat_id=chat_id,
        on_status=(_on_guest_status if inline_mid else None),
        private_mode_override=True,
    )
    reply_html = res.get("response", "") or "I couldn't generate a response right now."
    from services.tg_ui import strip_leading_emojis
    reply_html = strip_leading_emojis(reply_html)
    reply_kb = buttons_from_tool_specs(res.get("ui_buttons"), include_feedback=False, uid=uid)
    if inline_mid:
        edit_inline_rich(inline_mid, reply_html, reply_markup=reply_kb)
    else:
        answer_guest_query(gq_id, reply_html, title="Kizora AI", reply_markup=reply_kb)


def _is_kizora_addressed(msg, text: str) -> bool:
    """Return True when Kizora is called by name, @username, entity mention, or user replies to ANY Kizora message."""
    bot_id, bot_uname = _get_bot_identity()
    tl = (text or "").lower()
    if re.search(r"\bkizora(?:ai|bot)?\b", tl):
        return True
    if bot_uname and f"@{bot_uname}" in tl:
        return True
    for ent in ((getattr(msg, "entities", None) or []) + (getattr(msg, "caption_entities", None) or [])):
        etype = getattr(ent, "type", "")
        if etype == "text_mention" and bot_id and getattr(getattr(ent, "user", None), "id", None) == bot_id:
            return True
    rep = getattr(msg, "reply_to_message", None)
    if rep:
        rep_user = getattr(rep, "from_user", None)
        rep_from = getattr(rep_user, "id", None)
        rep_uname = (getattr(rep_user, "username", None) or "").lower()
        if bot_id and rep_from == bot_id:
            return True
        if bot_uname and rep_uname and rep_uname == bot_uname:
            return True
        via_bot = getattr(rep, "via_bot", None)
        if via_bot and ((bot_id and getattr(via_bot, "id", None) == bot_id) or (bot_uname and (getattr(via_bot, "username", None) or "").lower() == bot_uname)):
            return True
        biz_bot = getattr(rep, "sender_business_bot", None)
        if biz_bot and ((bot_id and getattr(biz_bot, "id", None) == bot_id) or (bot_uname and (getattr(biz_bot, "username", None) or "").lower() == bot_uname)):
            return True
        r_txt = (getattr(rep, "text", None) or getattr(rep, "caption", None) or "").strip()
        chat_id = getattr(getattr(msg, "chat", None), "id", 0)
        if r_txt and chat_id and sync_was_recent_bot_message(chat_id, r_txt):
            return True
    return False


def _extract_reply_context(msg) -> str:
    rep = getattr(msg, "reply_to_message", None)
    if not rep:
        return ""
    r_user = getattr(rep, "from_user", None)
    r_from = getattr(r_user, "first_name", None) or "User"
    r_uname = getattr(r_user, "username", None)
    sender_tag = f"{r_from} (@{r_uname})" if r_uname else r_from
    fwd_note = ""
    f_chat = getattr(rep, "forward_from_chat", None) or getattr(rep, "sender_chat", None)
    f_user = getattr(rep, "forward_from", None)
    if f_chat:
        fc_un = getattr(f_chat, "username", None)
        fc_tt = getattr(f_chat, "title", None) or "Channel"
        fwd_note = f" [Forwarded from {fc_tt}" + (f" (@{fc_un})" if fc_un else "") + "]"
    elif f_user:
        fu_un = getattr(f_user, "username", None)
        fu_nm = getattr(f_user, "first_name", None) or "User"
        fwd_note = f" [Forwarded from {fu_nm}" + (f" (@{fu_un})" if fu_un else "") + "]"
    r_txt = (getattr(rep, "text", None) or getattr(rep, "caption", None) or "").strip()
    if not r_txt and getattr(rep, "sticker", None):
        r_txt = f"[Sticker {getattr(rep.sticker, 'emoji', '')}]"
    if not r_txt and getattr(rep, "photo", None):
        r_txt = "[Photo]"
    if not r_txt and getattr(rep, "video", None):
        r_txt = "[Video]"
    if not r_txt and getattr(rep, "document", None):
        r_txt = "[Document]"
    if not r_txt and getattr(rep, "audio", None):
        r_txt = "[Audio]"
    if not r_txt and not fwd_note:
        return ""
    return f'[Replying to {sender_tag}{fwd_note}: "{r_txt[:700]}"]'


_EMOJI_ID_ASK_RE = re.compile(
    r"\b(?:emoji\s*id|sticker\s*id|iska\s*id|give\s*id|get\s*id|what(?:'s| is)\s+(?:the\s+)?id|custom\s*emoji|emoji_id|pack\s*id|find\s*id)\b",
    re.I,
)


def _is_emoji_id_request(prompt: str, content_type: str, emoji_ids: list[str], has_reply: bool = False) -> bool:
    """Only show Emoji/Sticker ID card when the user explicitly asks for the ID (never on bare emoji/sticker)."""
    if not emoji_ids:
        return False
    p = (prompt or "").strip().lower()
    if not p:
        return False
    if _EMOJI_ID_ASK_RE.search(p):
        return True
    if has_reply and re.fullmatch(r"(?:kizora\s+)?(?:id|id\??|iska\s+id|give\s+id|emoji\s*id|sticker\s*id)", p):
        return True
    return False


_STICKER_ID_REQUEST_RE = re.compile(
    r"\b(?:sticker\s*(?:file\s*)?id|file\s*id|sticker\s*details|sticker\s*info)\b",
    re.I,
)
_STICKER_DOWNLOAD_REQUEST_RE = re.compile(r"\b(?:download|save|export)\b", re.I)
_STICKER_SEND_REQUEST_RE = re.compile(r"\b(?:send|resend|forward|again|repeat|bhej|wapis)\b", re.I)


def _handle_replied_sticker_request(msg, prompt: str, details: list[dict]) -> bool:
    if not details:
        return False
    has_reply = bool(getattr(msg, "reply_to_message", None))
    file_id = details[0]["file_id"]
    handled = False

    if _STICKER_ID_REQUEST_RE.search(prompt or "") or (
        has_reply and re.fullmatch(r"\s*(?:id|iska id|give id)\s*[?.!]*\s*", prompt or "", re.I)
    ):
        card_html, card_kb = build_sticker_inspector_card(details)
        send_rich(
            bot,
            msg.chat.id,
            card_html,
            reply_to=msg.message_id,
            reply_markup=card_kb,
            message_thread_id=getattr(msg, "message_thread_id", None) or None,
            business_connection_id=getattr(msg, "business_connection_id", None),
        )
        handled = True

    if _STICKER_DOWNLOAD_REQUEST_RE.search(prompt or "") and (
        has_reply or getattr(msg, "sticker", None)
    ):
        try:
            import io as _io
            file_info = bot.get_file(file_id)
            file_path = str(getattr(file_info, "file_path", "") or "")
            data = bot.download_file(file_path) if file_path else b""
            if not data:
                send_rich(bot, msg.chat.id, "<p>Telegram did not return the sticker file.</p>", reply_to=msg.message_id)
            else:
                suffix = os.path.splitext(file_path)[1].lower()
                if suffix not in (".webp", ".tgs", ".webm", ".png"):
                    suffix = ".sticker"
                document = _io.BytesIO(data)
                document.name = f"sticker{suffix}"
                send_kwargs = {"caption": "Sticker file", "reply_to_message_id": msg.message_id}
                if getattr(msg, "business_connection_id", None):
                    send_kwargs["business_connection_id"] = msg.business_connection_id
                if getattr(msg, "message_thread_id", None):
                    send_kwargs["message_thread_id"] = int(msg.message_thread_id)
                bot.send_document(msg.chat.id, document, **send_kwargs)
        except Exception as exc:
            print(f"[sticker download] failed: {type(exc).__name__}")
            send_rich(bot, msg.chat.id, "<p>Could not download that sticker from Telegram.</p>", reply_to=msg.message_id)
        handled = True

    if _STICKER_SEND_REQUEST_RE.search(prompt or "") and re.search(r"\bsticker\b", prompt or "", re.I):
        payload = {"chat_id": msg.chat.id, "sticker": file_id}
        if getattr(msg, "message_thread_id", None):
            payload["message_thread_id"] = int(msg.message_thread_id)
        if getattr(msg, "business_connection_id", None):
            payload["business_connection_id"] = msg.business_connection_id
        result = _api_call("sendSticker", payload)
        if not result.get("ok"):
            send_rich(bot, msg.chat.id, "<p>Telegram could not resend that sticker.</p>", reply_to=msg.message_id)
        handled = True

    return handled


if hasattr(bot, "business_message_handler"):
    @bot.business_message_handler(func=lambda m: True, content_types=["text", "gift", "unique_gift"])
    def handle_business_message(msg):
        try:
            conn_id = getattr(msg, "business_connection_id", None)
            if not conn_id:
                return
            sender = msg.from_user
            if getattr(sender, "is_bot", False):
                return

            sender_name = _safe_display_name(sender, fallback="User")
            raw_text = (getattr(msg, "text", None) or getattr(msg, "caption", None) or "").strip()
            ctype = getattr(msg, "content_type", "text")
            thread_id = getattr(msg, "message_thread_id", None) or 0
            if ctype in ("gift", "unique_gift"):
                _send_received_gift_summary(msg, business_connection_id=conn_id)
                return
            emoji_ids = extract_custom_emoji_ids(msg)
            sticker_details = extract_sticker_details(msg)

            owner = _resolve_business_owner(conn_id)
            owner_uid = owner["uid"] or sender.id
            owner_name = owner["first_name"] or sender_name
            partner_raw = _safe_display_name(msg.chat, fallback="User")
            partner_uname = getattr(msg.chat, "username", None) or ""
            partner_name = f"{partner_raw} (@{partner_uname})" if (partner_uname and f"@{partner_uname}".lower() not in partner_raw.lower()) else partner_raw

            if raw_text:
                sync_log_chat_message(
                    msg.chat.id,
                    sender.id,
                    sender_name,
                    "user",
                    raw_text,
                    thread_id=thread_id,
                    is_business=True,
                    business_conn_id=conn_id,
                    owner_uid=owner_uid,
                    chat_title=partner_name,
                )
                if sender.id != owner_uid:
                    sync_upsert_business_client_meta(
                        owner_uid,
                        msg.chat.id,
                        partner_name,
                        raw_text,
                        partner_username=getattr(sender, "username", "") or "",
                        conn_id=conn_id,
                    )

            if _handle_replied_sticker_request(msg, raw_text, sticker_details):
                return

            if _is_emoji_id_request(raw_text, ctype, emoji_ids, has_reply=bool(getattr(msg, "reply_to_message", None))):
                details = inspect_custom_emojis(emoji_ids)
                card_html, card_kb = build_emoji_inspector_card(details)
                send_rich(bot, msg.chat.id, card_html, reply_to=msg.message_id, reply_markup=card_kb, business_connection_id=conn_id, message_thread_id=thread_id or None)
                return

            if not raw_text:
                return

            biz_cfg = sync_get_business_chat_mode(msg.chat.id)

            # Quick mode switch directly in Business PM chat
            if _is_kizora_addressed(msg, raw_text):
                low = raw_text.lower()
                if re.search(r"\b(ghost\s*mode|reply\s*as\s*me)\b", low):
                    sync_set_business_chat_mode(msg.chat.id, mode="ghost")
                    send_rich(bot, owner_uid, "<b>Business PM Mode:</b> <code>ghost</code> (replies cleanly in 1st-person as you).", effect_key="like")
                    return
                if re.search(r"\b(branded\s*mode|ai\s*mode|group\s*mode|public\s*mode)\b", low):
                    sync_set_business_chat_mode(msg.chat.id, mode="branded")
                    send_rich(bot, msg.chat.id, "Switched to 3rd-participant AI assistant mode.", reply_to=msg.message_id, business_connection_id=conn_id, message_thread_id=thread_id or None)
                    return
                if re.search(r"\b(private\s*mode|whisper\s*mode)\b", low):
                    sync_set_business_chat_mode(msg.chat.id, mode="private")
                    send_rich(bot, owner_uid, "<b>Business PM Mode:</b> <code>private</code> (responses sent quietly to your Bot DM).", effect_key="like")
                    return
                if re.search(r"\b(auto\s*reply\s*on|har\s*msg\s*pe\s*reply)\b", low):
                    sync_set_business_chat_mode(msg.chat.id, auto_reply=True)
                    send_rich(bot, msg.chat.id, "Auto-reply enabled for this Business PM — no need to type <code>kizora</code> each time.", reply_to=msg.message_id, business_connection_id=conn_id, message_thread_id=thread_id or None)
                    return
                if re.search(r"\b(auto\s*reply\s*off|mention\s*only)\b", low):
                    sync_set_business_chat_mode(msg.chat.id, auto_reply=False)
                    send_rich(bot, msg.chat.id, "Auto-reply paused — mention <code>kizora</code> or reply to any of my messages to talk.", reply_to=msg.message_id, business_connection_id=conn_id, message_thread_id=thread_id or None)
                    return

            # Loop prevention when another bot sends a Business DM
            if not _allow_bot_interaction(msg, raw_text):
                return

            # In Business PM, stay silent unless addressed, reply command, or chat auto-reply enabled
            dm_command = bool(re.search(r"\b(reply\s+(?:his|her|their|all|these|this)\s+msgs?)\b", raw_text, re.I))
            if not _is_kizora_addressed(msg, raw_text) and not dm_command and not biz_cfg.get("auto_reply"):
                return

            reply_ctx = _extract_reply_context(msg)
            history = []

            bundle = sync_get_user_bundle(owner_uid, thread_id=thread_id)
            chosen_model = bundle["ai_model"] if bundle["ai_model"].startswith("auto:") else "auto:smart"
            is_owner_speaker = bool(sender.id == owner_uid)
            speaker_role = "Account Owner" if is_owner_speaker else "Chat Partner"
            speaker_username = sender.username or (owner.get("username") if is_owner_speaker else "") or "None"
            mode = biz_cfg.get("mode", "branded")
            clean_biz = _strip_kizora_mention(raw_text) or ("help with this message" if reply_ctx else raw_text)
            is_partner_self_ask = bool(
                not is_owner_speaker
                and re.search(
                    r"\b(?:who\s+(?:am\s+i|i\s+am)|about\s+(?:me|myself)|what\s+do\s+you\s+know\s+about\s+me|"
                    r"meri\s+(?:details|info)|mai+\s+(?:kon|kaun)\s+hu|main\s+kaun\s+hu)\b",
                    clean_biz,
                    re.I,
                )
            )
            if is_partner_self_ask:
                history = []
                role_ctx = f"Current Speaker={sender_name} (@{speaker_username}, UID={sender.id}). Answer ONLY about this speaker."
            else:
                role_ctx = (
                    f"Business Owner={owner_name} (@{owner.get('username') or 'None'}), "
                    f"Current Speaker={sender_name} (@{speaker_username}, UID={sender.id}, role={speaker_role}), "
                    f"ReplyStyle={'1st-person ghost' if mode == 'ghost' else 'Kizora AI assistant'}"
                )
            full_query = f"{reply_ctx}\n{clean_biz}".strip() if reply_ctx else clean_biz
            if emoji_ids:
                full_query += f"\n[CUSTOM_EMOJIS_IN_MESSAGE: {', '.join(emoji_ids)}]"

            from services.tg_ui import should_show_thinking
            private_owner_response = mode == "private" and bool(owner_uid)
            show_thinking = should_show_thinking(clean_biz)
            theme = pick_question_theme(clean_biz)
            card = AnimatedThinkingCard(
                bot,
                owner_uid if private_owner_response else msg.chat.id,
                reply_to=None if private_owner_response else msg.message_id,
                business_connection_id=None if private_owner_response else conn_id,
                message_thread_id=None if private_owner_response else (thread_id or None),
                icon_key=("think" if not is_owner_speaker else theme["icon_key"]),
                enabled=show_thinking,
                minimal_mode=(not is_owner_speaker),
            )
            if show_thinking:
                card.start(("Thinking..." if not is_owner_speaker else theme["stage"]), icon_key=("think" if not is_owner_speaker else theme["icon_key"]))

            res = run_agent_turn(
                query=full_query,
                uid=owner_uid,
                first_name=sender_name,
                username=speaker_username,
                history=history,
                model_key=chosen_model,
                persona=bundle["persona"],
                chat_id=msg.chat.id,
                on_status=(card.update if (show_thinking and is_owner_speaker) else None),
                private_mode_override=False,
                message_thread_id=thread_id or None,
                business_chat_only=True,
                speaker_uid=sender.id,
                chat_context_hint=role_ctx,
                partner_uid_hint=(msg.chat.id if (is_owner_speaker and msg.chat.id != owner_uid) else (owner_uid if not is_owner_speaker else 0)),
            )
            _notify_feature_gap_for_request(res.get("feature_gap"), msg.chat.id, business_owner_uid=owner_uid)
            reply_html = res.get("response", "")
            if reply_html:
                from services.tg_ui import strip_leading_emojis
                reply_html = strip_leading_emojis(reply_html)
                reply_kb = buttons_from_tool_specs(res.get("ui_buttons"), include_feedback=False, uid=owner_uid)
                has_caption_media = bool(res.get("images") or res.get("videos"))
                if mode == "private" and owner_uid:
                    private_reply = f"<b>Business DM ({partner_name})</b>\n\n{reply_html}"
                    if has_caption_media:
                        card.stream_finish("<p>Response ready. Media is attached below.</p>")
                        _send_generated_media(
                            owner_uid,
                            res,
                            thread_id=0,
                            response_html=private_reply,
                            reply_markup=reply_kb,
                        )
                    else:
                        card.stream_finish(private_reply, reply_markup=reply_kb, effect_key=res.get("effect"))
                        _send_generated_media(owner_uid, res, thread_id=0)
                else:
                    if has_caption_media:
                        card.stream_finish("", suppress_response=True)
                    else:
                        card.stream_finish(reply_html, reply_markup=reply_kb, effect_key=res.get("effect"))
                    sync_log_chat_message(msg.chat.id, 0, "Kizora AI", "assistant", reply_html, thread_id=thread_id, is_business=True, business_conn_id=conn_id, owner_uid=owner_uid, chat_title=partner_name)
                    if res.get("reaction"):
                        react_message(bot, msg.chat.id, msg.message_id, res["reaction"])
                    _send_generated_media(
                        msg.chat.id,
                        res,
                        thread_id=thread_id,
                        business_connection_id=conn_id,
                        response_html=reply_html if has_caption_media else "",
                        reply_markup=reply_kb if has_caption_media else None,
                        reply_to=msg.message_id if has_caption_media else None,
                    )
            elif show_thinking:
                card.stream_finish("I couldn't generate a response right now. Please try again.")
        except Exception as e:
            print(f"[business] Message handler error: {e}")

@bot.message_handler(commands=["sub"])
def cmd_sub(msg):
    uid  = msg.from_user.id
    plan = sync_get_user(uid).get("plan", "free")
    thread_id = getattr(msg, "message_thread_id", None) or None
    send_rich(
        bot,
        msg.chat.id,
        _build_plans_text(plan),
        reply_to=msg.message_id,
        reply_markup=_stars_store_markup(include_back=False),
        message_thread_id=thread_id,
    )


def _build_plans_text(current_plan: str) -> str:
    def _check(plan): return " (Active)" if plan == current_plan else ""
    return (
        f"<h3>{pe('sparkle')} Kizora Plans &amp; Stars</h3>\n"
        f"<table bordered striped>\n"
        f"<tr><th>Plan</th><th>Messages / month</th><th>Images / day</th><th>Price</th></tr>\n"
        f"<tr><td><b>Free{_check('free')}</b></td><td>150</td><td>2</td><td>Free</td></tr>\n"
        f"<tr><td><b>Basic{_check('basic')}</b></td><td>300</td><td>5</td><td>50 XTR</td></tr>\n"
        f"<tr><td><b>Pro{_check('pro')}</b></td><td>1,000</td><td>20</td><td>150 XTR</td></tr>\n"
        f"<tr><td><b>Ultra{_check('ultra')}</b></td><td>5,000</td><td>50</td><td>350 XTR</td></tr>\n"
        f"</table>\n"
        f"<footer>Choose a plan below to pay securely with Telegram Stars (XTR).</footer>"
    )

@bot.message_handler(commands=["status"])
def cmd_status(msg):
    uid  = msg.from_user.id
    lang = ulang(uid)
    s    = sync_get_usage_stats(uid)
    from datetime import date
    import calendar
    today    = date.today()
    last_day = calendar.monthrange(today.year, today.month)[1]
    reset    = f"{today.year}-{today.month:02d}-{last_day}"
    kb = InlineKeyboardMarkup()
    kb.row(
        InlineKeyboardButton(" Upgrade", callback_data="menu_sub"),
        InlineKeyboardButton("Back",     callback_data="menu_back"),
    )
    bot.reply_to(msg, _build_status_text(s, reset), reply_markup=kb, parse_mode="HTML")

def _build_status_text(s: dict, reset: str) -> str:
    plan    = s["plan"]
    badge   = PLAN_BADGE.get(plan, plan)
    unlim   = s.get("unlimited", False)
    pm_bar  = _bar(s["pm_used"],  s["pm_limit"])
    grp_bar = _bar(s["grp_used"], s["grp_limit"])
    img_bar = _bar(s["img_used"], s["img_limit"])
    dl_bar  = _bar(s["dl_used"],  s["dl_limit"])
    cd_sec  = s.get("cooldown", 0)
    cd_str  = "None " if cd_sec == 0 else (f"{cd_sec//60}m {cd_sec%60}s" if cd_sec>=60 else f"{cd_sec}s")
    return (
        "\n"
        "         ᴜᴀɢᴇ ᴛᴀᴛᴜ\n"
        "\n\n"
        f" Plan         ›  <b>{badge}</b>\n\n"
        f"  PM (month)\n"
        f"    {pm_bar}  {s['pm_used']}/{s['pm_limit']}\n\n"
        f" Group (month)\n"
        f"    {grp_bar}  {s['grp_used']}/{s['grp_limit']}\n\n"
        f"  Images (day)\n"
        f"    {img_bar}  {s['img_used']}/{s['img_limit']}\n\n"
        f"  Downloads (day)\n"
        f"    {dl_bar}  {s['dl_used']}/{s['dl_limit']}\n\n"
        f"⏱  Cooldown    ›  <b>{cd_str}</b>\n"
        f"  Resets on   ›  <b>{reset}</b>"
    )

@bot.message_handler(commands=["img"])
def cmd_img(msg):
    uid    = msg.from_user.id
    lang   = ulang(uid)
    prompt = msg.text.partition(" ")[2].strip()
    if not prompt:
        bot.reply_to(msg, " Usage: <code>/img your prompt here</code>", parse_mode="HTML"); return
    if not sync_check_img_limit(uid):
        plan  = sync_get_user(uid).get("plan","free")
        limit = sync_get_config(f"{plan}_img_day")
        bot.reply_to(msg, tf("error.img_limit", lang, limit=limit)); return
    thread_id = getattr(msg, "message_thread_id", None) or None
    card = AnimatedThinkingCard(
        bot,
        msg.chat.id,
        reply_to=msg.message_id,
        message_thread_id=thread_id,
        icon_key="art",
    )
    card.start("Creating your image...", icon_key="art")
    result = api_image(prompt, uid)
    if result.get("status") == "error":
        from services.ai_router import _feature_gap_from_tool_result
        _notify_feature_gap_for_request(
            _feature_gap_from_tool_result("generate_image", result),
            current_chat_id=msg.chat.id,
        )
    if result.get("status") == "limit":
        card.stream_finish(tf("error.img_limit", lang, limit=result.get("limit", "?")))
        return
    if result.get("status") == "success":
        sync_set_last_msg(uid)
        img_bytes = result.get("bytes")
        url = result.get("image_url", "")
        caption = _telegram_media_caption(f"<b>Generated image</b>\n{html_lib.escape(prompt)}")
        if img_bytes:
            card.stream_finish("<b>Image generated.</b> See the attachment below.")
            import io as _io
            fobj = _io.BytesIO(img_bytes)
            fobj.name = result.get("filename", "kizora_image.webp")
            bot.send_photo(msg.chat.id, fobj, reply_to_message_id=msg.message_id, message_thread_id=thread_id, caption=caption, parse_mode="HTML")
        elif url.startswith("http"):
            card.stream_finish("<b>Image generated.</b> See the attachment below.")
            bot.send_photo(msg.chat.id, url, reply_to_message_id=msg.message_id, message_thread_id=thread_id, caption=caption, parse_mode="HTML")
        else:
            card.stream_finish(t("ai.no_response", lang))
    else:
        err = result.get("message", "unknown")
        card.stream_finish(
            t("error.timeout", lang)
            if err == "timeout"
            else tf("error.api_error", lang, message=err)
        )


@bot.message_handler(commands=["video"])
def cmd_video(msg):
    uid = msg.from_user.id
    prompt = msg.text.partition(" ")[2].strip()
    if not prompt:
        bot.reply_to(msg, "Usage: <code>/video your prompt here</code>", parse_mode="HTML")
        return
    thread_id = getattr(msg, "message_thread_id", None) or None
    card = AnimatedThinkingCard(
        bot,
        msg.chat.id,
        reply_to=msg.message_id,
        message_thread_id=thread_id,
        icon_key="video",
    )
    card.start("Creating your video...", icon_key="video")
    source_image = None
    source_photos = getattr(getattr(msg, "reply_to_message", None), "photo", None) or []
    try:
        if source_photos:
            source_file = bot.get_file(source_photos[-1].file_id)
            source_image = bot.download_file(source_file.file_path)
        res = generate_video_free(prompt, image_bytes=source_image)
    except Exception as exc:
        card.stream_finish(f"<b>Video generation failed.</b>\n{html_lib.escape(str(exc))}")
        return
    if res.get("status") == "error":
        from services.ai_router import _feature_gap_from_tool_result
        _notify_feature_gap_for_request(
            _feature_gap_from_tool_result("generate_video", res),
            current_chat_id=msg.chat.id,
        )
    if res.get("status") == "success":
        import io as _io
        caption = _telegram_media_caption(f"<b>Generated video</b>\n{html_lib.escape(prompt)}")
        if res.get("bytes"):
            card.stream_finish("<b>Video generated.</b> See the attachment below.")
            fobj = _io.BytesIO(res["bytes"])
            fobj.name = res.get("filename", "kizora_video.mp4")
            bot.send_video(msg.chat.id, fobj, reply_to_message_id=msg.message_id, message_thread_id=thread_id, caption=caption, parse_mode="HTML")
        elif res.get("video_url"):
            card.stream_finish("<b>Video generated.</b> See the attachment below.")
            bot.send_video(msg.chat.id, res["video_url"], reply_to_message_id=msg.message_id, message_thread_id=thread_id, caption=caption, parse_mode="HTML")
        else:
            card.stream_finish("Video generation returned empty.")
    else:
        card.stream_finish(
            f"<b>Video Error:</b> {html_lib.escape(res.get('message', 'busy'))}"
        )

@bot.message_handler(commands=["dl","download"])
def cmd_dl(msg):
    uid  = msg.from_user.id
    lang = ulang(uid)
    args = msg.text.split(maxsplit=1)
    if len(args) < 2:
        kb = InlineKeyboardMarkup()
        kb.row(InlineKeyboardButton("Back", callback_data="menu_back"))
        bot.reply_to(msg,
            " <b>Downloader</b>\n\n"
            " <b>Direct send:</b>  Instagram · TikTok · Pinterest\n"
            " <b>Link only:</b>  YouTube · Facebook · Twitter/X · Reddit\n"
            " <b>Terabox:</b>  /tb &lt;url&gt;\n\n"
            "Just send a link or: <code>/dl &lt;url&gt;</code>",
            parse_mode="HTML", reply_markup=kb); return
    handle_download(msg, args[1].strip())

@bot.message_handler(commands=["tb","terabox"])
def cmd_terabox(msg):
    uid  = msg.from_user.id
    args = msg.text.split(maxsplit=1)
    if len(args) < 2:
        bot.reply_to(msg, "Usage: <code>/tb &lt;terabox_url&gt;</code>", parse_mode="HTML"); return
    handle_download(msg, args[1].strip())

@bot.message_handler(commands=["chatbot"])
def cmd_chatbot(msg):
    uid, _, _, is_anon_admin = _effective_sender(msg)
    chat_id = msg.chat.id
    is_grp  = msg.chat.type in ("group","supergroup")
    if is_grp:
        if not is_anon_admin and not is_admin(uid):
            try:
                member = bot.get_chat_member(chat_id, uid)
                if member.status not in ("administrator","creator"):
                    bot.reply_to(msg, " Only group admins can toggle chatbot."); return
            except Exception:
                bot.reply_to(msg, " Cannot verify admin status."); return
    else:
        if not is_admin(uid):
            bot.reply_to(msg, " Only bot admins can change global chatbot setting."); return
    args = msg.text.split()
    if len(args) < 2:
        current = sync_get_chatbot_enabled(chat_id if is_grp else None)
        status  = "Enabled" if current else "Disabled"
        scope   = f"Group: {msg.chat.title}" if is_grp else "Global (PM)"
        bot.reply_to(msg, f"<b>ChatBot</b>\n {scope}\nStatus: {status}\n\nUse /chatbot on|off",
                     parse_mode="HTML",
                     reply_markup=chatbot_toggle_markup(chat_id if is_grp else None)); return
    arg = args[1].lower()
    if arg in ("on","true","enable","1","yes"):   enable = True
    elif arg in ("off","false","disable","0","no"): enable = False
    else: bot.reply_to(msg," Usage: /chatbot on | off"); return
    sync_set_chatbot_enabled(chat_id if is_grp else None, enable)
    state = "Enabled" if enable else "Disabled"
    scope = "in this group" if is_grp else "globally"
    bot.reply_to(msg, f"ChatBot {state} {scope}.", parse_mode="HTML")

@bot.message_handler(commands=["newchat","clear"])
def cmd_newchat(msg):
    uid, _, _, _ = _effective_sender(msg)
    thread_id = getattr(msg, "message_thread_id", None) or 0
    if msg.chat.type == "private":
        sync_clear_chat_history(uid, thread_id=thread_id)
    send_rich(
        bot,
        msg.chat.id,
        f"{pe('sparkle')} <b>Fresh context started!</b>\nSend any question here to continue.",
        reply_to=msg.message_id,
        message_thread_id=thread_id or None,
    )

@bot.inline_handler(func=lambda query: True)
def query_text(query):
    uid = query.from_user.id
    raw_q = (query.query or "").strip()
    prompt = _strip_kizora_mention(raw_q) or raw_q
    _, bot_uname = _get_bot_identity()
    bot_handle = bot_uname or "KizoraAi"
    inline_btn = None
    try:
        inline_btn = telebot.types.InlineQueryResultsButton(
            text="Open Full Kizora Chat",
            start_parameter="inline",
        )
    except Exception:
        inline_btn = None

    if not prompt:
        try:
            starter_items = [
                ("k_help", "Ask Kizora AI Anything", "Type any question after @KizoraAi — e.g. @KizoraAi today's TON rate", f"Hey! Ask me anything by typing <code>@{bot_handle} &lt;question&gt;</code> or open my full chat."),
                ("k_web", "Live Web Search & Analysis", "Real-time multi-source search, crypto technicals, and domain checks", f"Try typing <code>@{bot_handle} search latest AI news</code> right in any chat!"),
            ]
            results = [
                telebot.types.InlineQueryResultArticle(
                    id=item_id,
                    title=title,
                    description=desc,
                    input_message_content=telebot.types.InputTextMessageContent(body, parse_mode="HTML"),
                )
                for item_id, title, desc, body in starter_items
            ]
            kw = {"cache_time": 10}
            if inline_btn is not None:
                kw["button"] = inline_btn
            bot.answer_inline_query(query.id, results, **kw)
        except Exception as e:
            print(f"[!] Inline empty error: {e}")
        return
    try:
        first_name = _safe_display_name(query.from_user, "User")
        username = query.from_user.username or "None"
        b = sync_get_user_bundle(uid)
        result = run_agent_turn(
            query=prompt,
            uid=uid,
            first_name=first_name,
            username=username,
            history=[] if b["private_mode"] else b["chat_history"][-6:],
            model_key=b["ai_model"] if b["ai_model"].startswith("auto:") else "auto:smart",
            persona=b["persona"],
            chat_id=uid,
            private_mode_override=b["private_mode"],
        )
        if result.get("status") == "success" and result.get("response"):
            raw_html = result["response"]
            classic = to_classic_html(raw_html)[:3800]
            kb = InlineKeyboardMarkup().row(
                InlineKeyboardButton("Open Kizora AI", url=f"https://t.me/{bot_handle}")
            )
            r = telebot.types.InlineQueryResultArticle(
                id=f"k_{abs(hash(prompt)) % 999999}",
                title="Kizora AI Answer",
                description=re.sub(r"<[^>]+>", " ", classic)[:110],
                input_message_content=telebot.types.InputTextMessageContent(
                    classic,
                    parse_mode="HTML",
                    disable_web_page_preview=True,
                ),
                reply_markup=kb,
            )
            kw = {"cache_time": 3}
            if inline_btn is not None:
                kw["button"] = inline_btn
            bot.answer_inline_query(query.id, [r], **kw)
    except Exception as e:
        print(f"[!] Inline error: {e}")

@bot.message_handler(commands=["admin"])
def cmd_admin(msg):
    uid = msg.from_user.id
    if not is_admin(uid):
        bot.reply_to(msg, " <b>Admins only.</b>", parse_mode="HTML"); return
        
    bot.send_message(
        msg.chat.id,
        "\n"
        "         ᴀᴅᴍɪɴ ᴘᴀɴᴇʟ\n"
        "\n\n"
        "Select an action below:",
        parse_mode="HTML",
        reply_markup=admin_panel_markup()
    )

@bot.message_handler(commands=["cancel"])
def cmd_cancel(msg):
    uid = msg.from_user.id
    if _get_pending(uid):
        bot.reply_to(msg, "<b>Action cancelled.</b>", parse_mode="HTML")
    else:
        bot.reply_to(msg, "No active action to cancel.")

def api_vision(prompt: str, uid: int, image_b64: str, first_name: str = "", username: str = "", history: list = None) -> dict:
    persona = sync_get_user_persona(uid)
    if _use_direct_in_process():
        try:
            return run_agent_turn(
                query=prompt or "Analyze this image.",
                uid=uid,
                first_name=first_name,
                username=username,
                history=history or [],
                model_key="auto:vision",
                image_data=image_b64,
                persona=persona,
                chat_id=uid,
                enable_tools=False,
            )
        except Exception as e:
            return {"status": "error", "message": str(e)}
    try:
        r = requests.post(
            f"{API_BASE}/vision",
            json={
                "query": prompt or "Analyze this image.",
                "uid": uid,
                "image": image_b64,
                "first_name": first_name,
                "username": username,
                "history": history,
                "persona": persona
            },
            headers=_h(),
            timeout=120
        )
        if r.status_code != 200:
            return {"status": "error", "message": f"Server error: {r.status_code}"}
        return r.json()
    except Exception as e:
        return {"status": "error", "message": str(e)}

def persona_select_markup() -> InlineKeyboardMarkup:
    kb = InlineKeyboardMarkup()
    kb.row(
        InlineKeyboardButton("Default",      callback_data="set_persona_default"),
        InlineKeyboardButton("Sarcastic",    callback_data="set_persona_sarcastic"),
    )
    kb.row(
        InlineKeyboardButton("Anime Girl",   callback_data="set_persona_anime"),
        InlineKeyboardButton("Professional", callback_data="set_persona_professional"),
    )
    kb.row(
        InlineKeyboardButton("Savage",       callback_data="set_persona_toxic"),
    )
    kb.row(InlineKeyboardButton("Back", callback_data="menu_back"))
    return kb

@bot.message_handler(commands=["persona"])
def cmd_persona(msg):
    uid = msg.from_user.id
    current = sync_get_user_persona(uid)
    send_rich(
        bot,
        msg.chat.id,
        f"<h3>AI Persona</h3>\n<p>Current: <b>{current.capitalize()}</b></p>",
        reply_to=msg.message_id,
        reply_markup=persona_select_markup(),
    )

@bot.my_chat_member_handler()
def handle_my_chat_member(update):
    try:
        chat = getattr(update, "chat", None)
        new_m = getattr(update, "new_chat_member", None)
        old_m = getattr(update, "old_chat_member", None)
        if not chat or getattr(chat, "type", "") not in ("group", "supergroup"):
            return
        new_st = getattr(new_m, "status", "")
        old_st = getattr(old_m, "status", "")
        if new_st in ("member", "administrator") and old_st in ("left", "kicked", "restricted", ""):
            import html as _html
            _, bot_uname = _get_bot_identity()
            tag = f"@{bot_uname}" if bot_uname else "@KizoraAi"
            grp_title = _html.escape(getattr(chat, "title", None) or "this group")
            send_rich(
                bot,
                chat.id,
                f"{pe('sparkle')} <b>Kizora AI is ready in {grp_title}!</b>\n"
                f"<blockquote>• Mention <code>{tag}</code> or say <b>Kizora ...</b>\n"
                f"• Reply to any of my messages to continue\n"
                f"• Admins can enable <code>/chatbot on</code> for auto-reply in this group</blockquote>",
            )
    except Exception:
        pass


@bot.channel_post_handler(func=lambda m: True, content_types=["text", "photo"])
def handle_channel_post(msg):
    """Answer only explicit channel requests, without tools or user-specific memory."""
    chat = getattr(msg, "chat", None)
    chat_id = int(getattr(chat, "id", 0) or 0)
    message_id = int(getattr(msg, "message_id", 0) or 0)
    prompt = (getattr(msg, "text", None) or getattr(msg, "caption", None) or "").strip()
    sender = getattr(msg, "from_user", None)
    if not chat_id or not prompt or (sender is not None and getattr(sender, "is_bot", False)):
        return
    if not _is_kizora_addressed(msg, prompt) or not _allow_bot_interaction(msg, prompt):
        return

    query = _strip_kizora_mention(prompt)
    reply_context = _extract_reply_context(msg)
    if reply_context:
        query = f"{reply_context}\n{query}".strip()
    if not query:
        query = "Please respond to this channel post."

    image_data = None
    photos = getattr(msg, "photo", None) or []
    if photos:
        try:
            photo = photos[-1]
            file_info = bot.get_file(photo.file_id)
            image_data = base64.b64encode(bot.download_file(file_info.file_path)).decode("utf-8")
            if not _strip_kizora_mention(prompt):
                query = f"{reply_context}\nDescribe this photo.".strip()
        except Exception as exc:
            print(f"[channel_post] Photo download failed: {exc}", flush=True)
            send_rich(
                bot,
                chat_id,
                "<p>I couldn't read that photo. Please try sending it again.</p>",
                reply_to=message_id or None,
            )
            return

    theme = pick_question_theme(query)
    card = AnimatedThinkingCard(
        bot,
        chat_id,
        reply_to=message_id or None,
        icon_key=theme["icon_key"],
        enabled=should_show_thinking(query),
        minimal_mode=True,
    )
    if card.enabled:
        card.start("Working on it...", icon_key=theme["icon_key"])

    try:
        result = run_agent_turn(
            query=query,
            uid=0,
            first_name=getattr(sender, "first_name", None) or getattr(chat, "title", None) or "Channel",
            username=getattr(sender, "username", None) or getattr(
                getattr(msg, "sender_chat", None), "username", None
            ) or "None",
            history=[],
            model_key="auto:smart",
            persona="default",
            chat_id=chat_id,
            image_data=image_data,
            enable_tools=False,
            private_mode_override=True,
            speaker_uid=0,
        )
        if result.get("status") == "success" or "status" not in result:
            response = result.get("response") or "I couldn't generate a response right now."
        else:
            response = result.get("response") or "I couldn't process that request right now."
        if card.enabled:
            card.stream_finish(response)
        else:
            send_rich(bot, chat_id, response, reply_to=message_id or None)
    except Exception as exc:
        print(f"[channel_post] AI response failed: {exc}", flush=True)
        error_html = "<p>I couldn't process that request right now. Please try again.</p>"
        if card.enabled:
            card.stream_finish(error_html)
        else:
            send_rich(bot, chat_id, error_html, reply_to=message_id or None)


def _load_turn_history(bundle: dict, is_pm: bool, chat_id: int, thread_id: int) -> list:
    if bundle.get("private_mode"):
        return []
    if is_pm:
        return bundle.get("chat_history") or []
    recent_logs = sync_get_recent_chat_context(chat_id, thread_id=thread_id, limit=16, is_business=False)
    return [
        {"role": "assistant" if row.get("role") == "assistant" else "user", "content": row.get("text", "")}
        for row in recent_logs[:-1]
        if row.get("text")
    ] if recent_logs else []


@bot.message_handler(
    func=lambda m: getattr(getattr(m, "chat", None), "type", None) == "private",
    content_types=["gift", "unique_gift"],
)
def handle_received_gift(msg):
    _send_received_gift_summary(msg)


@bot.message_handler(func=lambda m: True, content_types=["text","photo","video","audio","sticker"])
def handle_text(msg):
    uid, first_name, username, is_anon_admin = _effective_sender(msg)
    if uid > 0 and not is_anon_admin:
        sync_touch_user_identity(uid, first_name=first_name, username=username)
    lang   = ulang(uid)
    is_pm  = msg.chat.type == "private"
    content_type = msg.content_type
    prompt = (msg.text or msg.caption or "").strip()
    thread_id = getattr(msg, "message_thread_id", None) or 0
    emoji_ids = extract_custom_emoji_ids(msg)
    sticker_details = extract_sticker_details(msg)

    if prompt.startswith("/"):
        return # Commands are handled by their own handlers

    if not _allow_bot_interaction(msg, prompt):
        return

    if prompt:
        sync_log_chat_message(msg.chat.id, uid, first_name, "user", prompt, thread_id=thread_id)

    is_addressed = _is_kizora_addressed(msg, prompt)
    if not is_pm and not sync_get_chatbot_enabled(msg.chat.id) and not is_addressed:
        return

    if _handle_replied_sticker_request(msg, prompt, sticker_details):
        return

    if _is_emoji_id_request(prompt, content_type, emoji_ids, has_reply=bool(getattr(msg, "reply_to_message", None))):
        react_message(bot, msg.chat.id, msg.message_id, "✨")
        details = inspect_custom_emojis(emoji_ids)
        card_html, card_kb = build_emoji_inspector_card(details)
        send_rich(
            bot,
            msg.chat.id,
            card_html,
            reply_to=msg.message_id,
            reply_markup=card_kb,
            message_thread_id=thread_id or None,
        )
        return

    if content_type == "sticker":
        return

    if sync_is_banned(uid):
        bot.reply_to(msg,
            "<b>Access Denied</b>\n\n"
            "You have been banned from using this bot.\n"
            "Contact @BotXCore if you think this is a mistake.",
            parse_mode="HTML"); return

    restricted = sync_is_restricted(uid)

    if is_pm:
        not_joined = check_fsub(uid, msg.chat.id)
        if not_joined:
            bot.reply_to(msg,
                "<b>Join Required</b>\n\n"
                "You must join our channels to use this bot.",
                reply_markup=fsub_markup(not_joined), parse_mode="HTML"); return

    pending = _peek_pending(uid) if is_pm else None

    # Log group messages for /summarize even without MTProto userbot
    if not is_pm and content_type == "text" and prompt:
        try:
            sync_log_group_message(msg.chat.id, uid, first_name, prompt)
        except Exception:
            pass
    
    # Check if this is a reply to an image
    reply_photo = None
    if msg.reply_to_message and msg.reply_to_message.photo:
        reply_photo = msg.reply_to_message.photo[-1]

    # Handle text or reply to photo
    if (content_type == "text" or (content_type == "photo" and not pending)) and not pending:
        if restricted:
             bot.reply_to(msg, "<b>Restricted</b>\n\nYour AI access is restricted.", parse_mode="HTML"); return
        thinking_card = None
        try:
            thread_id = getattr(msg, "message_thread_id", None) or 0
            send_typing(msg.chat.id, message_thread_id=thread_id or None)
            
            # Case 1: Direct photo or reply to photo
            current_photo = msg.photo[-1] if content_type == "photo" else reply_photo
            
            if current_photo:
                vision_prompt = prompt or "Analyze this image in detail. If there is text, perform OCR. If it's a puzzle, solve it."
                if not is_pm:
                    vision_prompt = _strip_kizora_mention(vision_prompt) or "Analyze this image in detail. If there is text, perform OCR. If it's a puzzle, solve it."
                is_photo_video_request = bool(prompt and _IMAGE_TO_VIDEO_RE.search(prompt))
                thinking_card = AnimatedThinkingCard(
                    bot,
                    msg.chat.id,
                    reply_to=msg.message_id,
                    message_thread_id=thread_id or None,
                    icon_key="video" if is_photo_video_request else "art",
                )
                thinking_card.start(
                    "Animating your photo..." if is_photo_video_request else "Analyzing your image...",
                    icon_key="video" if is_photo_video_request else "art",
                )
                file_info = bot.get_file(current_photo.file_id)
                downloaded_file = bot.download_file(file_info.file_path)
                image_b64 = base64.b64encode(downloaded_file).decode('utf-8')
                
                if is_photo_video_request:
                    video_result = generate_video_free(vision_prompt, image_bytes=downloaded_file)
                    if video_result.get("status") == "success":
                        thinking_card.stream_finish("<p>Animation complete. The video is attached.</p>")
                        _send_generated_media(
                            msg.chat.id,
                            {"videos": [{
                                "bytes": video_result.get("bytes"),
                                "url": video_result.get("video_url"),
                                "filename": video_result.get("filename", "kizora_video.mp4"),
                            }]},
                            thread_id=thread_id,
                            response_html="<h3>Animated video</h3><p>Created from your photo.</p>",
                            reply_to=msg.message_id,
                        )
                    else:
                        from services.ai_router import _feature_gap_from_tool_result
                        _notify_feature_gap_for_request(
                            _feature_gap_from_tool_result("generate_video", video_result),
                            current_chat_id=msg.chat.id,
                        )
                        thinking_card.stream_finish(
                            f"<b>Could not animate this photo.</b>\n<p>{html_lib.escape(video_result.get('message', 'Video generation failed.'))}</p>"
                        )
                    return
                
                # Fetch history (respect Private Mode; groups read group timeline only)
                priv_vis = is_private_mode(uid)
                if priv_vis:
                    history = []
                elif not is_pm:
                    recent_logs = sync_get_recent_chat_context(msg.chat.id, thread_id=thread_id, limit=16, is_business=False)
                    history = [
                        {"role": "assistant" if r.get("role") == "assistant" else "user", "content": r.get("text", "")}
                        for r in recent_logs[:-1]
                        if r.get("text")
                    ] if recent_logs else []
                else:
                    history = sync_get_chat_history(uid, thread_id=thread_id)
                
                result = api_vision(vision_prompt, uid, image_b64, first_name=first_name, username=username, history=history)
                
                if result.get("status") == "success":
                    response = result.get("response") or "I couldn't analyze that image right now. Please try again."
                    sync_log_chat_message(msg.chat.id, 0, "Kizora AI", "assistant", response, thread_id=thread_id)
                    if not priv_vis and is_pm:
                        sync_add_chat_history(uid, "user", f"[Image] {vision_prompt}", thread_id=thread_id)
                        sync_add_chat_history(uid, "assistant", response, thread_id=thread_id)
                    
                    thinking_card.stream_finish(response)
                    sync_set_last_msg(uid)
                else:
                    thinking_card.stream_finish(
                        f"<b>Vision Error:</b> {html_lib.escape(result.get('message', 'unknown'))}"
                    )
                return
            
            # Case 2: Regular text or caption message
            if content_type != "text" and not prompt:
                return
        except Exception as e:
            error_html = f"<b>Error:</b> {html_lib.escape(str(e))}"
            if thinking_card:
                thinking_card.stream_finish(error_html)
            else:
                bot.reply_to(msg, error_html, parse_mode="HTML")
            return

    if pending and is_admin(uid):
        action = pending["action"]

        if action == "ads_add_step1":
            if content_type != "text":
                bot.reply_to(msg, " Please send the ad type as text: photo/video/audio/text"); return
            ad_type = prompt.lower()
            if ad_type not in ("photo","video","audio","text"):
                bot.reply_to(msg, " Invalid type. Send: photo / video / audio / text"); return
            _get_pending(uid)
            _expect(uid, "ads_add_step2", ad_type=ad_type)
            if ad_type == "text":
                bot.reply_to(msg,
                    " <b>Add New Ad</b> — Step 2/3\n\n"
                    "Send the <b>ad text</b> (HTML supported).\nType /cancel to abort.")
            else:
                bot.reply_to(msg,
                    f" <b>Add New Ad</b> — Step 2/3\n\n"
                    f"Send the <b>{ad_type} file</b> (with or without caption).\n"
                    "Type /cancel to abort.", parse_mode="HTML")
            return

        elif action == "ads_add_step2":
            ad_type = pending.get("ad_type","text")
            file_id = ""
            caption = ""

            if ad_type == "text":
                if content_type != "text":
                    bot.reply_to(msg, " Please send text for a text ad."); return
                caption = prompt
            elif ad_type == "photo":
                if content_type != "photo":
                    bot.reply_to(msg, " Please send a photo."); return
                file_id = msg.photo[-1].file_id
                caption = msg.caption or ""
            elif ad_type == "video":
                if content_type != "video":
                    bot.reply_to(msg, " Please send a video."); return
                file_id = msg.video.file_id
                caption = msg.caption or ""
            elif ad_type == "audio":
                if content_type != "audio":
                    bot.reply_to(msg, " Please send an audio file."); return
                file_id = msg.audio.file_id
                caption = msg.caption or ""

            _get_pending(uid)
            _expect(uid, "ads_add_step3", ad_type=ad_type, file_id=file_id, caption=caption)
            bot.reply_to(msg,
                " <b>Add New Ad</b> — Step 3/3\n\n"
                "Add inline buttons? Send in format:\n\n"
                "<code>Button Text | https://url.com</code>\n"
                "<code>Button 2 | https://url2.com</code>\n\n"
                "One button per line. Or send <code>none</code> to skip.\n"
                "Type /cancel to abort.", parse_mode="HTML")
            return

        elif action == "ads_add_step3":
            ad_type = pending.get("ad_type","text")
            file_id = pending.get("file_id","")
            caption = pending.get("caption","")
            buttons = []

            if content_type == "text" and prompt.lower() != "none":
                for line in prompt.split("\n"):
                    line = line.strip()
                    if "|" in line:
                        parts = line.split("|", 1)
                        btn_text = parts[0].strip()
                        btn_url  = parts[1].strip()
                        if btn_text and btn_url:
                            buttons.append({"text": btn_text, "url": btn_url})

            _get_pending(uid)
            sync_set_ad(ad_type, file_id, caption, buttons)
            btn_count = len(buttons)
            bot.reply_to(msg,
                f"<b>Ad saved!</b>\n\n"
                f"Type: <b>{ad_type}</b>\n"
                f"Caption: {caption[:60] or '(none)'}\n"
                f"Inline Buttons: <b>{btn_count}</b>",
                parse_mode="HTML", reply_markup=back_markup("adm_ads"))
            return

        _get_pending(uid)

        if action == "broadcast":
            if content_type != "text":
                bot.reply_to(msg, " Broadcast supports text only."); return
            _do_broadcast(msg, prompt)
            return

        elif action in ("user_info","ban","unban","restrict","unrestrict","history","plan_uid","fsub_add"):
            if content_type != "text":
                bot.reply_to(msg, " Please send a user ID."); return
            try:
                target = int(prompt)
            except ValueError:
                bot.reply_to(msg, "Invalid user ID. Must be a number."); return

            if action == "user_info":
                u  = sync_get_user(target)
                s  = sync_get_usage_stats(target)
                from datetime import date
                joined = u.get("created")
                joined_str = joined.strftime("%d %b %Y") if joined else "Unknown"
                text = (
                    "\n"
                    "       ᴜᴇʀ ɪɴᴏ\n"
                    "\n\n"
                    f" UID        ›  <code>{target}</code>\n"
                    f" Plan       ›  <b>{PLAN_BADGE.get(u.get('plan','free'),'?')}</b>\n"
                    f" Banned     ›  <b>{'Yes' if u.get('banned') else 'No'}</b>\n"
                    f" Restricted ›  <b>{'Yes' if u.get('restricted') else 'No'}</b>\n"
                    f"  PM (month) ›  <b>{s['pm_used']}/{s['pm_limit']}</b>\n"
                    f"  DL (today) ›  <b>{s['dl_used']}/{s['dl_limit']}</b>\n"
                    f"  Joined     ›  <b>{joined_str}</b>"
                )
                bot.reply_to(msg, text, parse_mode="HTML", reply_markup=user_action_markup(target))
                return

            elif action == "ban":
                sync_ban_user(target)
                bot.reply_to(msg, f"User <code>{target}</code> banned.", parse_mode="HTML",
                             reply_markup=user_action_markup(target)); return

            elif action == "unban":
                sync_unban_user(target)
                bot.reply_to(msg, f"User <code>{target}</code> unbanned.", parse_mode="HTML",
                             reply_markup=user_action_markup(target)); return

            elif action == "restrict":
                sync_restrict_user(target)
                bot.reply_to(msg, f"User <code>{target}</code> restricted.", parse_mode="HTML",
                             reply_markup=user_action_markup(target)); return

            elif action == "unrestrict":
                sync_unrestrict_user(target)
                bot.reply_to(msg, f"User <code>{target}</code> unrestricted.", parse_mode="HTML",
                             reply_markup=user_action_markup(target)); return

            elif action == "history":
                logs = sync_get_user_history(target, 15)
                if not logs:
                    bot.reply_to(msg, f" No history for <code>{target}</code>.", parse_mode="HTML",
                                 reply_markup=back_markup("menu_admin")); return
                lines = [f"<b>History — {target}</b>\n"]
                for log in logs:
                    ts  = log["ts"].strftime("%d/%m %H:%M") if log.get("ts") else "?"
                    act = log.get("action","?")
                    det = f"  ({log['detail']})" if log.get("detail") else ""
                    lines.append(f"  <code>{ts}</code>  {act}{det}")
                bot.reply_to(msg, "\n".join(lines), parse_mode="HTML",
                             reply_markup=user_action_markup(target)); return

            elif action == "plan_uid":
                u = sync_get_user(target)
                current = u.get("plan","free")
                bot.reply_to(msg,
                    f"<b>Set Plan</b>\n\n"
                    f"User: <code>{target}</code>\n"
                    f"Current: <b>{PLAN_BADGE.get(current,current)}</b>\n\n"
                    "Select new plan:",
                    parse_mode="HTML", reply_markup=plan_select_markup(target)); return

            elif action == "fsub_add":
                try:
                    chat = bot.get_chat(target)
                except Exception:
                    bot.reply_to(msg, f"Cannot access chat <code>{target}</code>. Is the bot in it?",
                                 parse_mode="HTML"); return
                try:
                    member = bot.get_chat_member(target, uid)
                    if member.status not in ("administrator","creator"):
                        bot.reply_to(msg, " You must be admin/owner of that channel/group.", parse_mode="HTML"); return
                except Exception:
                    bot.reply_to(msg, " Cannot verify your status in that channel/group.", parse_mode="HTML"); return
                try:
                    bot_member = bot.get_chat_member(target, bot.get_me().id)
                    if bot_member.status not in ("administrator","creator"):
                        bot.reply_to(msg, " Bot must be admin in that channel/group.", parse_mode="HTML"); return
                except Exception:
                    bot.reply_to(msg, " Bot is not in that channel/group.", parse_mode="HTML"); return

                sync_add_fsub_channel(target)
                title = getattr(chat,"title",str(target))
                bot.reply_to(msg, f"Added <b>{title}</b> (<code>{target}</code>) to FSub list.",
                             parse_mode="HTML", reply_markup=back_markup("adm_fsub")); return

    if content_type != "text" and not prompt:
        return

    if not prompt: return

    if is_dl_url(prompt) or is_terabox_url(prompt):
        url = extract_url(prompt)
        if url:
            handle_download(msg, url)
            return

    if restricted:
        bot.reply_to(msg,
            "<b>Restricted</b>\n\n"
            "Your AI access is restricted. Contact @BotXCore.",
            parse_mode="HTML"); return

    ai_model = "fast"

    if not is_pm:
        is_mentioned = _is_kizora_addressed(msg, prompt)
        if not sync_get_chatbot_enabled(msg.chat.id) and not is_mentioned:
            return

    if is_pm:
        if not sync_check_pm_limit(uid):
            plan  = sync_get_user(uid).get("plan","free")
            limit = sync_get_config(f"{plan}_pm_month")
            kb = InlineKeyboardMarkup()
            kb.row(InlineKeyboardButton(" Upgrade Plan", callback_data="menu_sub"))
            bot.reply_to(msg, tf("error.pm_limit", lang, limit=limit), reply_markup=kb); return
    else:
        if not sync_check_group_limit(uid):
            plan  = sync_get_user(uid).get("plan","free")
            limit = sync_get_config(f"{plan}_group_month")
            bot.reply_to(msg, tf("error.group_limit", lang, limit=limit)); return

    if _is_capabilities_question(prompt):
        response = _build_capabilities_text(uid)
        reply_kb = _capabilities_markup(uid)
        sync_log_chat_message(msg.chat.id, 0, "Kizora AI", "assistant", response, thread_id=getattr(msg, "message_thread_id", None) or 0)
        mk = _month_key()
        sync_increment_count(uid, f"pm_{mk}" if is_pm else f"grp_{mk}")
        send_rich(
            bot,
            msg.chat.id,
            response,
            reply_to=msg.message_id,
            reply_markup=reply_kb,
            message_thread_id=getattr(msg, "message_thread_id", None) or None,
        )
        return

    thread_id  = getattr(msg, "message_thread_id", None) or 0
    bundle     = sync_get_user_bundle(uid, thread_id=thread_id)
    priv       = bundle["private_mode"]
    theme      = pick_question_theme(prompt)

    show_thinking = should_show_thinking(prompt)
    send_typing(msg.chat.id, message_thread_id=thread_id or None)
    card = AnimatedThinkingCard(
        bot,
        msg.chat.id,
        reply_to=msg.message_id,
        message_thread_id=thread_id or None,
        icon_key=theme["icon_key"],
        enabled=show_thinking,
    )
    if show_thinking:
        card.start(theme["stage"], icon_key=theme["icon_key"])

    history = _load_turn_history(bundle, is_pm, msg.chat.id, thread_id)
    chosen_model = bundle["ai_model"]
    if not chosen_model.startswith("auto:"):
        chosen_model = "auto:smart"

    reply_ctx  = _extract_reply_context(msg)
    clean_prompt = _strip_kizora_mention(prompt) if not is_pm else prompt
    if not clean_prompt:
        clean_prompt = "help with this message" if reply_ctx else ("hi" if not is_pm else prompt)
    ai_query   = f"{reply_ctx}\n{clean_prompt}".strip() if reply_ctx else clean_prompt
    if emoji_ids:
        ai_query += f"\n[CUSTOM_EMOJIS_IN_MESSAGE: {', '.join(emoji_ids)}]"

    if _use_direct_in_process():
        result = run_agent_turn(
            query=ai_query,
            uid=uid,
            first_name=first_name,
            username=username,
            history=history,
            model_key=chosen_model,
            persona=bundle["persona"],
            chat_id=msg.chat.id,
            on_status=(card.update if show_thinking else None),
            private_mode_override=priv,
            message_thread_id=thread_id or None,
        )
    else:
        result = api_chat(
            ai_query,
            uid,
            first_name=first_name,
            username=username,
            history=history,
            model=chosen_model,
            chat_id=msg.chat.id,
            message_thread_id=thread_id or None,
        )

    if "response" in result and "status" not in result:
        result = {"status": "success", "response": result["response"]}

    _notify_feature_gap_for_request(
        result.get("feature_gap"),
        current_chat_id=msg.chat.id,
    )

    if result.get("status") == "success":
        if card.was_stopped:
            return
        response = result.get("response", "")
        if not response:
            card.stream_finish(t("ai.no_response", lang))
            return

        sync_log_chat_message(msg.chat.id, 0, "Kizora AI", "assistant", response, thread_id=thread_id)
        if not priv and is_pm:
            sync_add_chat_history(uid, "user", prompt, thread_id=thread_id)
            sync_add_chat_history(uid, "assistant", response, thread_id=thread_id)

        sync_set_last_msg(uid)
        mk = _month_key()
        sync_increment_count(uid, f"pm_{mk}" if is_pm else f"grp_{mk}")

        reply_kb = buttons_from_tool_specs(result.get("ui_buttons"), include_feedback=False, uid=uid)
        has_caption_media = bool(result.get("images") or result.get("videos"))
        if has_caption_media:
            card.stream_finish("", suppress_response=True)
        else:
            card.stream_finish(response, footer_html="", reply_markup=reply_kb, effect_key=result.get("effect"))
        if result.get("reaction"):
            react_message(bot, msg.chat.id, msg.message_id, result["reaction"])

        if result.get("trigger_widget"):
            fresh_b = sync_get_user_bundle(uid, thread_id=thread_id)
            fresh_ml = MODEL_CATALOG.get(fresh_b["ai_model"], MODEL_CATALOG["auto:smart"])["label"]
            w_html = build_kizora_hub_widget(first_name, fresh_b["plan"], fresh_ml, fresh_b["credits"], fresh_b["private_mode"])
            send_widget(
                bot,
                msg.chat.id,
                w_html,
                height=270,
                caption=f"{pe('sparkle')} <b>Kizora Live Hub</b>",
                reply_markup=main_menu_markup(uid),
                fallback_rich_html=response,
                message_thread_id=thread_id or None,
            )

        _send_generated_media(
            msg.chat.id,
            result,
            thread_id=thread_id,
            response_html=response if has_caption_media else "",
            reply_markup=reply_kb if has_caption_media else None,
            reply_to=msg.message_id if has_caption_media else None,
        )
    else:
        err = result.get("message", "unknown")
        card.stream_finish(t("error.timeout", lang) if err == "timeout" else tf("error.api_error", lang, message=err))


if __name__ == "__main__":
    sync_ensure_config()
    print("")
    print("                   ᴋɪᴢᴏʀᴀ  ᴀɪ")
    print("")
    mira_scheduler.start(bot)
    print("[+] Kizora AI running...")
    try:
        bot.delete_webhook(drop_pending_updates=True)
    except Exception:
        pass
    bot.infinity_polling(
        timeout=60,
        long_polling_timeout=30,
        skip_pending=True,
        allowed_updates=list(TELEGRAM_ALLOWED_UPDATES),
    )
