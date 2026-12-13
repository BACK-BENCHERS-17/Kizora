"""
╔══════════════════════════╗
                   ᴋɪᴢᴏʀᴀ
╚══════════════════════════╝

     @API—File (Upgraded with Mira Agent API & Telegram Mini App)

  Read @licence File  And @README.md

  Dev: https://t.me/xD3VS
  Updates: https://t.me/BotXCore
  Support: https://t.me/BotXCore
  Donate: https://t.me/BotXCore
"""

import asyncio
import hashlib
import hmac
import json
import os
import subprocess
import threading
import time
import urllib.parse
from contextlib import asynccontextmanager

import config

from bs4 import BeautifulSoup
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

from models.db import (
    _day_key,
    async_check_img_limit,
    async_ensure_config,
    async_get_all_config,
    async_get_all_users_stats,
    async_get_config,
    async_get_user,
    async_increment_count,
    async_set_config,
    async_set_user_plan,
    sync_ensure_config,
    sync_get_chat_history,
    sync_get_credits,
    sync_get_user,
    sync_get_user_model,
    sync_get_user_persona,
    sync_set_user_model,
    sync_add_chat_history,
    sync_update_tg_account,
    sync_get_tg_account,
)
from services.ai_router import generate_image_free, run_agent_turn
from services.integrations import connect_app, list_connected_apps
from services.memory_service import (
    add_memory,
    clear_memories,
    delete_memory,
    is_private_mode,
    list_memories,
    set_private_mode,
)
from services.scheduler_service import (
    cancel_user_schedule,
    list_user_schedules,
    schedule_from_text,
)
from services.userbot_bridge import (
    complete_code_login,
    disconnect_account,
    fetch_chat_messages_for_summary,
    get_account_status,
    start_phone_login,
    userbot_manager,
)
from services.wallet_service import get_wallet_summary, switch_wallet_network

WEBAPP_HTML_PATH = os.path.join(os.path.dirname(__file__), "webapp", "index.html")
try:
    with open(WEBAPP_HTML_PATH, "r", encoding="utf-8") as _f:
        _WEBAPP_HTML_CACHE = _f.read()
except Exception:
    _WEBAPP_HTML_CACHE = ""

_bot_module_cache = None
_config_booted = False


def _get_bot_module():
    global _bot_module_cache, _config_booted
    if not _config_booted:
        try:
            sync_ensure_config()
        except Exception:
            pass
        _config_booted = True
    if _bot_module_cache is None:
        import bot as _bot_mod
        _bot_module_cache = _bot_mod
    return _bot_module_cache


async def require_bot_secret(x_bot_secret: str = Header(default=None)):
    secret = await async_get_config("api_secret")
    if not x_bot_secret or x_bot_secret != secret:
        raise HTTPException(
            status_code=403,
            detail="Access denied. This Endpoint Only Accessible Via Kizora Bot — @BotXCore.",
        )


def verify_telegram_init_data(init_data: str, bot_token: str) -> dict | None:
    """Validate Telegram Mini App WebApp initData using HMAC-SHA256."""
    if not init_data or not bot_token:
        return None
    try:
        parsed = dict(urllib.parse.parse_qsl(init_data, keep_blank_values=True))
        received_hash = parsed.pop("hash", "")
        if not received_hash:
            return None
        data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(parsed.items()))
        secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
        expected_hash = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected_hash, received_hash):
            return None
        user_json = parsed.get("user")
        return json.loads(user_json) if user_json else {}
    except Exception:
        return None


def _resolve_miniapp_uid(
    x_telegram_init_data: str = Header(default=""),
    x_dev_uid: str = Header(default="0"),
) -> int:
    if x_telegram_init_data:
        user_obj = verify_telegram_init_data(x_telegram_init_data, config.BOT_TOKEN)
        if user_obj and user_obj.get("id"):
            return int(user_obj["id"])
        raise HTTPException(status_code=401, detail="Invalid Telegram Mini App signature")
    try:
        uid = int(x_dev_uid or 0)
        if uid > 0:
            return uid
    except ValueError:
        pass
    # Fallback default dev UID for local browser inspection when not inside Telegram
    return int((config.ADMIN_IDS or [0])[0])


_xvfb = None


def start_xvfb():
    global _xvfb
    try:
        _xvfb = subprocess.Popen(
            ["Xvfb", ":99", "-screen", "0", "1280x720x24", "-ac"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        os.environ["DISPLAY"] = ":99"
        time.sleep(2)
        print("[+] Xvfb started on :99")
    except FileNotFoundError:
        print("[!] Xvfb not found — headless mode")
    except Exception as e:
        print(f"[!] Xvfb failed: {e}")


def stop_xvfb():
    global _xvfb
    if _xvfb:
        _xvfb.terminate()
        _xvfb = None


_driver = None
_lock = threading.Lock()


def get_driver():
    global _driver
    with _lock:
        if _driver is None:
            from seleniumbase import Driver
            has_display = bool(os.environ.get("DISPLAY"))
            _driver = Driver(
                uc=True,
                headless=not has_display,
                incognito=True,
                no_sandbox=True,
                disable_gpu=True,
                chromium_arg="--disable-dev-shm-usage,--no-sandbox",
            )
            print(f"[+] Driver: {'headful (Xvfb)' if has_display else 'headless'}")
        return _driver


def quit_driver():
    global _driver
    with _lock:
        if _driver:
            try:
                _driver.quit()
            except Exception:
                pass
            _driver = None


_image_cache: dict[str, str] = {}


def generate_image(prompt: str) -> dict:
    if prompt in _image_cache:
        return {"status": "success", "image_url": _image_cache[prompt], "cached": True}

    # Primary: Free instant Pollinations.ai image generator
    free_res = generate_image_free(prompt)
    if free_res.get("status") == "success" and free_res.get("image_url"):
        _image_cache[prompt] = free_res["image_url"]
        return {**free_res, "cached": False}

    # Optional fallback: SeleniumBase DeepAI
    driver = get_driver()
    try:
        driver.get("https://deepai.org/machine-learning-model/text2img")
        time.sleep(6)
        input_box = driver.find_element("css selector", "textarea, input[type='text']")
        safe_prompt = "".join(c for c in prompt if ord(c) <= 0xFFFF)
        input_box.clear()
        input_box.send_keys(safe_prompt or prompt[:200])
        try:
            driver.find_element("css selector", "button[type='submit']").click()
        except Exception:
            input_box.send_keys("\n")
        time.sleep(12)
        img_link = ""
        try:
            img_link = driver.find_element("css selector", "#main-image").get_attribute("src")
        except Exception:
            pass
        if not img_link:
            return {"status": "error", "message": "Image not found"}
        _image_cache[prompt] = img_link
        return {"status": "success", "image_url": img_link, "cached": False}
    except Exception as e:
        quit_driver()
        return {"status": "error", "message": str(e)}


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        await async_ensure_config()
    except Exception as e:
        print(f"[!] DB ensure_config warning: {e}")
    if config.START_SELENIUM_ON_BOOT:
        start_xvfb()
        try:
            get_driver()
        except Exception as e:
            print(f"[!] Driver init failed: {e}")
    yield
    quit_driver()
    stop_xvfb()


app = FastAPI(title="Kizora AI API", lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=500)


@app.get("/home")
async def home():
    return {
        "name": "Kizora AI API",
        "platform": "vercel" if config.IS_VERCEL else "standalone",
        "routes": {
            "chat_fast": "/?g=prompt (Kizora AI)",
            "kizora_agent": "POST /api/kizora/chat",
            "mini_app": "/app",
            "telegram_webhook": "POST /api/telegram/webhook",
            "set_webhook": "POST /api/telegram/set-webhook",
            "cron_tick": "GET /api/cron/tick",
            "image": "/?i=prompt",
        },
    }


@app.get("/ping")
async def ping():
    db_kind = "vercel-neon-postgres" if getattr(config, "DATABASE_URL", "") else "mongodb"
    return {"status": "alive", "vercel": config.IS_VERCEL, "db": db_kind, "time": int(time.time())}


@app.get("/app", response_class=HTMLResponse)
async def serve_mini_app():
    if _WEBAPP_HTML_CACHE:
        return HTMLResponse(_WEBAPP_HTML_CACHE, headers={"Cache-Control": "public, max-age=60"})
    if not os.path.exists(WEBAPP_HTML_PATH):
        raise HTTPException(status_code=404, detail="Mini App UI not found")
    with open(WEBAPP_HTML_PATH, "r", encoding="utf-8") as f:
        return HTMLResponse(f.read(), headers={"Cache-Control": "public, max-age=60"})


@app.post("/api/telegram/webhook")
async def telegram_webhook(
    request: Request,
    x_telegram_bot_api_secret_token: str = Header(default=""),
):
    if config.WEBHOOK_SECRET and x_telegram_bot_api_secret_token != config.WEBHOOK_SECRET:
        raise HTTPException(status_code=403, detail="Invalid webhook secret")
    raw_bytes = await request.body()
    if not raw_bytes:
        return {"ok": True}
    import telebot
    bot_mod = _get_bot_module()
    update = telebot.types.Update.de_json(raw_bytes.decode("utf-8"))
    if update:
        print(f"[webhook] update_id={update.update_id}", flush=True)
        try:
            await asyncio.to_thread(bot_mod.bot.process_new_updates, [update])
        except Exception as e:
            import traceback
            print(f"[webhook] Error processing update {update.update_id}: {e}", flush=True)
            traceback.print_exc()
    return {"ok": True}


@app.api_route("/api/telegram/set-webhook", methods=["GET", "POST"])
async def telegram_set_webhook(
    request: Request,
    secret: str = "",
    x_bot_secret: str = Header(default=""),
):
    expected = config.API_SECRET
    if secret != expected and x_bot_secret != expected:
        raise HTTPException(status_code=403, detail="Forbidden")
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or ""
    proto = request.headers.get("x-forwarded-proto") or "https"
    webhook_url = f"{proto}://{host}/api/telegram/webhook"
    bot_mod = _get_bot_module()
    kwargs = {
        "url": webhook_url,
        "drop_pending_updates": False,
        "allowed_updates": [
            "message", "edited_message", "callback_query", "inline_query",
            "pre_checkout_query", "business_connection", "business_message", "edited_business_message",
        ],
    }
    if config.WEBHOOK_SECRET:
        kwargs["secret_token"] = config.WEBHOOK_SECRET
    ok = await asyncio.to_thread(bot_mod.bot.set_webhook, **kwargs)
    return {"ok": bool(ok), "webhook_url": webhook_url}


@app.get("/api/cron/tick")
async def cron_tick(
    authorization: str = Header(default=""),
    x_bot_secret: str = Header(default=""),
):
    if config.CRON_SECRET:
        if authorization != f"Bearer {config.CRON_SECRET}" and x_bot_secret != config.API_SECRET:
            raise HTTPException(status_code=401, detail="Unauthorized cron request")
    elif x_bot_secret and x_bot_secret != config.API_SECRET:
        raise HTTPException(status_code=401, detail="Unauthorized")
    from services.scheduler_service import mira_scheduler
    bot_mod = _get_bot_module()
    processed = await asyncio.to_thread(mira_scheduler.run_due_once, bot_mod.bot)
    return {"ok": True, "processed": processed}


@app.get("/")
async def main(
    i: str = None,
    c: str = None,
    g: str = None,
    uid: int = None,
    first_name: str = "User",
    username: str = "None",
    history: str = None,
    persona: str = "default",
    model: str = "auto:smart",
    x_bot_secret: str = Header(default=None),
):
    # Public browser landing when no bot query params are passed
    if not (i or c or g) and not x_bot_secret:
        return JSONResponse({
            "name": "Kizora AI API",
            "status": "online",
            "mini_app": "/app",
            "health": "/ping",
            "webhook": "/api/telegram/webhook",
        })

    await require_bot_secret(x_bot_secret)
    if not uid:
        raise HTTPException(status_code=400, detail="uid required")

    max_chars = int(await async_get_config("max_response_chars") or 3800)

    if i:
        if not await async_check_img_limit(uid):
            user = await async_get_user(uid)
            plan = user.get("plan", "free")
            limit = int(await async_get_config(f"{plan}_img_day") or 2)
            return {"status": "limit", "type": "img", "limit": limit}
        result = await asyncio.to_thread(generate_image, i)
        if result.get("status") == "success":
            await async_increment_count(uid, f"img_{_day_key()}")
        return result

    query = g or c
    if query:
        parsed_history = []
        if history:
            try:
                parsed_history = json.loads(history)
            except Exception:
                pass
        res = await asyncio.to_thread(
            run_agent_turn,
            query,
            uid,
            first_name,
            username,
            parsed_history,
            model if model.startswith("auto:") else "auto:smart",
            None,
            persona,
            uid,
            True,
        )
        return {
            "status": "success",
            "response": (res.get("response") or "")[:max_chars],
            "provider": res.get("provider", ""),
            "tools_used": res.get("tools_used", []),
            "images": res.get("images", []),
        }

    raise HTTPException(status_code=400, detail="Use ?c= or ?i= or ?g=")


class MiraChatRequest(BaseModel):
    query: str
    uid: int
    first_name: str = "User"
    username: str = "None"
    history: list = []
    model: str = "auto:smart"
    persona: str = "default"
    chat_id: int = 0
    image_data: str | None = None


@app.post("/api/kizora/chat", dependencies=[Depends(require_bot_secret)])
@app.post("/api/mira/chat", dependencies=[Depends(require_bot_secret)])
async def kizora_agent_chat(req: MiraChatRequest):
    res = await asyncio.to_thread(
        run_agent_turn,
        req.query,
        req.uid,
        req.first_name,
        req.username,
        req.history,
        req.model,
        req.image_data,
        req.persona,
        req.chat_id or req.uid,
        True,
    )
    return res


@app.post("/vision", dependencies=[Depends(require_bot_secret)])
async def vision_endpoint(request: Request):
    body = await request.json()
    res = await asyncio.to_thread(
        run_agent_turn,
        body.get("query") or "Analyze this image.",
        int(body.get("uid") or 0),
        body.get("first_name") or "User",
        body.get("username") or "None",
        body.get("history") or [],
        "auto:vision",
        body.get("image"),
        body.get("persona") or "default",
        int(body.get("uid") or 0),
        False,
    )
    return res


# ───────────────── Telegram Mini App Endpoints ─────────────────

@app.get("/api/miniapp/state")
async def miniapp_state(uid: int = Depends(_resolve_miniapp_uid)):
    user = await asyncio.to_thread(sync_get_user, uid)
    return {
        "uid": uid,
        "plan": user.get("plan", "free"),
        "credits": await asyncio.to_thread(sync_get_credits, uid),
        "private_mode": await asyncio.to_thread(is_private_mode, uid),
        "model": await asyncio.to_thread(sync_get_user_model, uid),
        "memories": await asyncio.to_thread(list_memories, uid),
        "reminders": await asyncio.to_thread(list_user_schedules, uid),
        "telegram": await asyncio.to_thread(get_account_status, uid),
        "apps": await asyncio.to_thread(list_connected_apps, uid),
        "wallet": await asyncio.to_thread(get_wallet_summary, uid),
    }


@app.post("/api/miniapp/chat")
async def miniapp_chat(request: Request, uid: int = Depends(_resolve_miniapp_uid)):
    body = await request.json()
    query = (body.get("query") or "").strip()
    if not query:
        raise HTTPException(status_code=400, detail="query required")
    model = body.get("model") or await asyncio.to_thread(sync_get_user_model, uid)
    persona = await asyncio.to_thread(sync_get_user_persona, uid)
    history = await asyncio.to_thread(sync_get_chat_history, uid)
    res = await asyncio.to_thread(
        run_agent_turn,
        query,
        uid,
        "User",
        "None",
        history,
        model,
        None,
        persona,
        uid,
        True,
    )
    if not res.get("private_mode") and res.get("response"):
        await asyncio.to_thread(sync_add_chat_history, uid, "user", query)
        await asyncio.to_thread(sync_add_chat_history, uid, "assistant", res["response"])
    return res


@app.post("/api/miniapp/private")
async def miniapp_private(request: Request, uid: int = Depends(_resolve_miniapp_uid)):
    body = await request.json()
    enabled = bool(body.get("enabled", False))
    await asyncio.to_thread(set_private_mode, uid, enabled)
    return {"private_mode": enabled}


@app.post("/api/miniapp/model")
async def miniapp_model(request: Request, uid: int = Depends(_resolve_miniapp_uid)):
    body = await request.json()
    m = body.get("model", "auto:smart")
    await asyncio.to_thread(sync_set_user_model, uid, m)
    return {"model": m}


@app.post("/api/miniapp/memory")
async def miniapp_add_memory(request: Request, uid: int = Depends(_resolve_miniapp_uid)):
    body = await request.json()
    content = (body.get("content") or "").strip()
    mid = await asyncio.to_thread(add_memory, uid, content, body.get("category", "fact"), uid)
    return {"id": mid, "saved": bool(mid)}


@app.delete("/api/miniapp/memory/{memory_id}")
async def miniapp_del_memory(memory_id: str, uid: int = Depends(_resolve_miniapp_uid)):
    ok = await asyncio.to_thread(delete_memory, uid, memory_id)
    return {"deleted": ok}


@app.delete("/api/miniapp/memory")
async def miniapp_clear_memory(uid: int = Depends(_resolve_miniapp_uid)):
    count = await asyncio.to_thread(clear_memories, uid)
    return {"cleared": count}


@app.post("/api/miniapp/reminders")
async def miniapp_add_reminder(request: Request, uid: int = Depends(_resolve_miniapp_uid)):
    body = await request.json()
    when = (body.get("when") or "in 10m").strip()
    task = (body.get("task") or "Reminder").strip()
    return await asyncio.to_thread(schedule_from_text, uid, uid, when, task)


@app.delete("/api/miniapp/reminders/{reminder_id}")
async def miniapp_del_reminder(reminder_id: str, uid: int = Depends(_resolve_miniapp_uid)):
    ok = await asyncio.to_thread(cancel_user_schedule, uid, reminder_id)
    return {"deleted": ok}


@app.post("/api/miniapp/scrape")
async def miniapp_scrape(request: Request, uid: int = Depends(_resolve_miniapp_uid)):
    body = await request.json()
    target = (body.get("target") or "").strip()
    limit = int(body.get("limit") or 40)
    msgs = await asyncio.to_thread(fetch_chat_messages_for_summary, uid, uid, target, limit)
    if not msgs:
        return {"status": "empty", "message": "No messages found. Connect your Telegram account first or pick a valid chat."}
    transcript = "\n".join(f"{m.get('sender', 'User')}: {m.get('text', '')}" for m in msgs[-40:])
    res = await asyncio.to_thread(
        run_agent_turn,
        f"Summarize these {len(msgs)} Telegram messages into key topics, decisions, and action items:\n\n{transcript}",
        uid,
        "User",
        "None",
        None,
        "auto:fast",
        None,
        "professional",
        uid,
        False,
    )
    return {"status": "success", "count": len(msgs), "summary": res.get("response", "")}


@app.post("/api/miniapp/tg/start")
async def miniapp_tg_start(request: Request, uid: int = Depends(_resolve_miniapp_uid)):
    body = await request.json()
    return await asyncio.to_thread(
        start_phone_login,
        uid,
        (body.get("phone") or "").strip(),
        int(body.get("api_id") or 0),
        (body.get("api_hash") or "").strip(),
    )


@app.post("/api/miniapp/tg/verify")
async def miniapp_tg_verify(request: Request, uid: int = Depends(_resolve_miniapp_uid)):
    body = await request.json()
    return await asyncio.to_thread(
        complete_code_login,
        uid,
        (body.get("code") or "").strip(),
        body.get("password") or "",
    )


@app.post("/api/miniapp/tg/disconnect")
async def miniapp_tg_disconnect(uid: int = Depends(_resolve_miniapp_uid)):
    userbot_manager.stop_for_user(uid)
    return {"disconnected": await asyncio.to_thread(disconnect_account, uid)}


@app.post("/api/miniapp/tg/autoreply")
async def miniapp_tg_autoreply(uid: int = Depends(_resolve_miniapp_uid)):
    acct = await asyncio.to_thread(sync_get_tg_account, uid)
    if not acct:
        return {"auto_reply": False}
    new_val = not bool(acct.get("auto_reply", False))
    await asyncio.to_thread(sync_update_tg_account, uid, {"auto_reply": new_val})
    if new_val:
        userbot_manager.start_for_user(uid)
    else:
        userbot_manager.stop_for_user(uid)
    return {"auto_reply": new_val}


@app.post("/api/miniapp/apps")
async def miniapp_connect_app(request: Request, uid: int = Depends(_resolve_miniapp_uid)):
    body = await request.json()
    return await asyncio.to_thread(
        connect_app,
        uid,
        body.get("provider", ""),
        body.get("credentials") or {},
        body.get("label", ""),
    )


@app.post("/api/miniapp/wallet/network")
async def miniapp_wallet_network(request: Request, uid: int = Depends(_resolve_miniapp_uid)):
    body = await request.json()
    return await asyncio.to_thread(switch_wallet_network, uid, body.get("network", "testnet"))


@app.get("/cache", dependencies=[Depends(require_bot_secret)])
async def view_cache():
    return {"status": "success", "total": len(_image_cache), "entries": list(_image_cache.keys())}


@app.delete("/cache", dependencies=[Depends(require_bot_secret)])
async def clear_cache():
    _image_cache.clear()
    return {"status": "success", "message": "Cache cleared"}


@app.get("/admin/config", dependencies=[Depends(require_bot_secret)])
async def admin_get_config():
    return {"status": "success", "config": await async_get_all_config()}


@app.post("/admin/config", dependencies=[Depends(require_bot_secret)])
async def admin_set_config(key: str, value: str):
    try:
        value = int(value)
    except ValueError:
        pass
    await async_set_config(key, value)
    return {"status": "success", "key": key, "value": value}


@app.post("/admin/grant_pro", dependencies=[Depends(require_bot_secret)])
async def admin_grant_pro(uid: int):
    await async_set_user_plan(uid, "pro")
    return {"status": "success", "uid": uid, "plan": "pro"}


@app.post("/admin/revoke_pro", dependencies=[Depends(require_bot_secret)])
async def admin_revoke_pro(uid: int):
    await async_set_user_plan(uid, "free")
    return {"status": "success", "uid": uid, "plan": "free"}


@app.get("/admin/stats", dependencies=[Depends(require_bot_secret)])
async def admin_stats():
    return {"status": "success", **await async_get_all_users_stats()}


@app.get("/admin/user", dependencies=[Depends(require_bot_secret)])
async def admin_user_info(uid: int):
    user = await async_get_user(uid)
    return {"status": "success", "user": {k: v for k, v in user.items() if k != "_id"}}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
