"""
╔══════════════════════════╗
                   ᴋɪᴢᴏʀᴀ
╚══════════════════════════╝

     Kizora AI FastAPI Server (Vercel Fluid Compute + Webhook + OAuth Auth Links)
"""

import asyncio
import json
import time
import urllib.parse
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel

import config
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
)
from services.ai_router import generate_image_free, run_agent_turn
from services.auth_links import (
    exchange_oauth_code,
    get_oauth_redirect_url,
    render_auth_page,
    verify_auth_token,
)
from services.integrations import connect_app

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
            detail="Access denied. Authorized Kizora internal requests only.",
        )


_image_cache: dict[str, str] = {}


def generate_image(prompt: str) -> dict:
    if prompt in _image_cache:
        return {"status": "success", "image_url": _image_cache[prompt], "cached": True}
    res = generate_image_free(prompt)
    if res.get("status") == "success" and res.get("image_url"):
        _image_cache[prompt] = res["image_url"]
    return {**res, "cached": False}


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        await async_ensure_config()
    except Exception as e:
        print(f"[!] DB ensure_config warning: {e}")
    yield


app = FastAPI(title="Kizora AI API", lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=500)


@app.get("/home")
async def home():
    return {
        "name": "Kizora AI API",
        "platform": "vercel" if config.IS_VERCEL else "standalone",
        "routes": {
            "chat": "POST /api/kizora/chat",
            "telegram_webhook": "POST /api/telegram/webhook",
            "set_webhook": "POST /api/telegram/set-webhook",
            "cron_tick": "GET /api/cron/tick",
            "auth_links": "GET /auth/{provider}?t=...",
        },
    }


@app.get("/ping")
async def ping():
    db_kind = "vercel-neon-postgres" if getattr(config, "DATABASE_URL", "") else "mongodb"
    return {"status": "alive", "vercel": config.IS_VERCEL, "db": db_kind, "time": int(time.time())}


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
    import json as _json
    import telebot
    raw_text = raw_bytes.decode("utf-8")
    bot_mod = _get_bot_module()
    try:
        payload_dict = _json.loads(raw_text)
    except Exception:
        payload_dict = {}
    upd_id = payload_dict.get("update_id") if isinstance(payload_dict, dict) else None
    if isinstance(payload_dict, dict) and payload_dict.get("stopped_message_generation"):
        try:
            from services.tg_ui import mark_draft_stopped
            sg = payload_dict["stopped_message_generation"] or {}
            mark_draft_stopped(int((sg.get("chat") or {}).get("id") or 0), int(sg.get("draft_id") or 0))
        except Exception:
            pass
        return {"ok": True}
    if isinstance(payload_dict, dict) and payload_dict.get("guest_message") and upd_id:
        from models.db import sync_claim_webhook_update
        if not sync_claim_webhook_update(upd_id):
            return {"ok": True, "dedup": True}
        try:
            await asyncio.to_thread(bot_mod.handle_guest_message, payload_dict["guest_message"])
        except Exception as e:
            print(f"[webhook] Guest message error {upd_id}: {e}", flush=True)
        return {"ok": True}
    update = telebot.types.Update.de_json(raw_text)
    if update:
        from models.db import sync_claim_webhook_update
        if not sync_claim_webhook_update(getattr(update, "update_id", 0)):
            return {"ok": True, "dedup": True}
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
            "message", "edited_message", "inline_query", "chosen_inline_result", "callback_query",
            "pre_checkout_query", "business_connection", "business_message", "edited_business_message",
            "guest_message", "my_chat_member", "stopped_message_generation",
        ],
    }
    if config.WEBHOOK_SECRET:
        kwargs["secret_token"] = config.WEBHOOK_SECRET
    ok = await asyncio.to_thread(bot_mod.bot.set_webhook, **kwargs)
    try:
        if hasattr(bot_mod, "register_scoped_commands"):
            await asyncio.to_thread(bot_mod.register_scoped_commands)
        else:
            from telebot.types import BotCommand
            await asyncio.to_thread(bot_mod.bot.set_my_commands, [BotCommand("start", "Open Kizora AI")])
    except Exception:
        pass
    return {"ok": bool(ok), "webhook_url": webhook_url, "scoped_commands": True}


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


# ───────────────── One-Click HTTPS OAuth Auth Links ─────────────────

def _base_url_from_request(request: Request) -> str:
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or ""
    proto = request.headers.get("x-forwarded-proto") or "https"
    return f"{proto}://{host}" if host else config.PUBLIC_BASE_URL


def _notify_user_connected(uid: int, provider: str):
    try:
        bot_mod = _get_bot_module()
        from services.tg_ui import send_rich, pe
        send_rich(
            bot_mod.bot,
            uid,
            f"{pe('check')} <h3>{provider.title()} Connected</h3><p>Authorized securely via Auth Link. You can now ask Kizora to use {provider.title()} anytime.</p>",
        )
    except Exception:
        pass


@app.get("/auth/{provider}", response_class=HTMLResponse)
async def auth_link_start(request: Request, provider: str, t: str = Query(default="")):
    data = verify_auth_token(t)
    if not data or data.get("provider") != provider.lower():
        return HTMLResponse(render_auth_page(provider, "", error_msg="Invalid or expired Auth Link. Request a fresh link in Telegram (/apps)."), status_code=400)

    base = _base_url_from_request(request)
    oauth_url = get_oauth_redirect_url(provider, t, base)
    if oauth_url:
        return RedirectResponse(oauth_url)
    return HTMLResponse(render_auth_page(provider, t))


@app.post("/auth/{provider}", response_class=HTMLResponse)
async def auth_link_submit(request: Request, provider: str):
    raw = (await request.body()).decode("utf-8", errors="ignore")
    ct = (request.headers.get("content-type") or "").lower()
    if "application/json" in ct:
        body = json.loads(raw or "{}")
        t = str(body.get("t", ""))
        s1 = str(body.get("secret1", "")).strip()
        s2 = str(body.get("secret2", "")).strip()
    else:
        parsed = urllib.parse.parse_qs(raw, keep_blank_values=True)
        t = (parsed.get("t") or [""])[0]
        s1 = ((parsed.get("secret1") or [""])[0]).strip()
        s2 = ((parsed.get("secret2") or [""])[0]).strip()

    data = verify_auth_token(t)
    if not data or data.get("provider") != provider.lower():
        return HTMLResponse(render_auth_page(provider, "", error_msg="Auth Link expired. Generate a new link via /apps."), status_code=400)

    uid = int(data["uid"])
    p = provider.lower()
    if not s1:
        return HTMLResponse(render_auth_page(provider, t, error_msg="Credential cannot be empty."), status_code=400)

    if p == "github":
        await asyncio.to_thread(connect_app, uid, "github", {"token": s1})
    elif p == "notion":
        await asyncio.to_thread(connect_app, uid, "notion", {"token": s1, "database_id": s2})
    elif p in ("google", "gmail"):
        await asyncio.to_thread(connect_app, uid, "gmail", {"email": s1, "app_password": s2})
    elif p == "calendar":
        await asyncio.to_thread(connect_app, uid, "calendar", {"ics_url": s1})
    elif p == "webhook":
        await asyncio.to_thread(connect_app, uid, "webhook", {"url": s1})
    else:
        return HTMLResponse(render_auth_page(provider, t, error_msg="Unsupported provider."), status_code=400)

    await asyncio.to_thread(_notify_user_connected, uid, p)
    return HTMLResponse(render_auth_page(provider, t, status_msg=f"{p.title()} connected successfully!"))


@app.get("/auth/{provider}/callback", response_class=HTMLResponse)
async def auth_oauth_callback(
    request: Request,
    provider: str,
    code: str = Query(default=""),
    state: str = Query(default=""),
):
    data = verify_auth_token(state)
    if not data or not code:
        return HTMLResponse(render_auth_page(provider, "", error_msg="OAuth authorization cancelled or expired."), status_code=400)
    uid = int(data["uid"])
    base = _base_url_from_request(request)
    res = await asyncio.to_thread(exchange_oauth_code, provider, code, uid, base)
    if res.get("status") == "connected":
        await asyncio.to_thread(_notify_user_connected, uid, provider)
        return HTMLResponse(render_auth_page(provider, state, status_msg=f"{provider.title()} authorized via OAuth!"))
    return HTMLResponse(render_auth_page(provider, state, error_msg=res.get("message", "OAuth failed.")), status_code=400)


# ───────────────── Legacy & Internal Endpoints ─────────────────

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
    if not (i or c or g) and not x_bot_secret:
        return JSONResponse({
            "name": "Kizora AI API",
            "status": "online",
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


class AgentChatRequest(BaseModel):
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
async def kizora_agent_chat(req: AgentChatRequest):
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
    res = dict(res)
    if res.get("pdfs"):
        import base64
        res["pdfs"] = [
            {
                "filename": p.get("filename"),
                "title": p.get("title"),
                "size": len(p["bytes"]) if isinstance(p.get("bytes"), (bytes, bytearray)) else p.get("size", 0),
                "base64": base64.b64encode(p["bytes"]).decode("ascii") if isinstance(p.get("bytes"), (bytes, bytearray)) else "",
            }
            for p in res["pdfs"]
        ]
    if res.get("images"):
        res["images"] = [
            {
                "url": im.get("url", ""),
                "filename": im.get("filename", "kizora_image.webp"),
                "size": len(im["bytes"]) if isinstance(im.get("bytes"), (bytes, bytearray)) else 0,
            }
            if isinstance(im, dict)
            else im
            for im in res["images"]
        ]
    if res.get("videos"):
        res["videos"] = [
            {
                "url": v.get("url", ""),
                "filename": v.get("filename", "kizora_video.mp4"),
                "size": len(v["bytes"]) if isinstance(v.get("bytes"), (bytes, bytearray)) else 0,
            }
            if isinstance(v, dict)
            else v
            for v in res["videos"]
        ]
    return res


@app.post("/vision", dependencies=[Depends(require_bot_secret)])
async def vision_endpoint(request: Request):
    body = await request.json()
    return await asyncio.to_thread(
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
