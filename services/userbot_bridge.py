"""Official Telegram Account Connect (MTProto Userbot via Telethon) & Chat/Channel Scraper."""

import asyncio
import threading
from datetime import datetime, timezone
from typing import Optional

from telethon import TelegramClient, events
from telethon.errors import SessionPasswordNeededError
from telethon.sessions import StringSession

import config
from models.db import (
    sync_get_tg_account,
    sync_save_tg_account,
    sync_update_tg_account,
    sync_delete_tg_account,
    sync_get_group_messages,
    sync_list_active_userbots,
)
from services.crypto_utils import decrypt_secret, encrypt_secret

_PENDING_LOGINS: dict[int, dict] = {}
_LOGIN_LOCK = threading.Lock()


def _resolve_api_creds(uid: int, api_id: int = 0, api_hash: str = "") -> tuple[int, str]:
    if api_id and api_hash:
        return int(api_id), api_hash.strip()
    acct = sync_get_tg_account(uid) or {}
    stored_id = int(acct.get("api_id") or 0)
    stored_hash = decrypt_secret(acct.get("api_hash_enc", "")) if acct.get("api_hash_enc") else ""
    final_id = stored_id or int(config.TG_API_ID or 0)
    final_hash = stored_hash or (config.TG_API_HASH or "").strip()
    return final_id, final_hash


def _run_coro(coro):
    """Run an async Telethon coroutine safely from synchronous bot/FastAPI worker threads."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None

    if loop and loop.is_running():
        result_box = {}
        err_box = {}

        def _runner():
            new_loop = asyncio.new_event_loop()
            asyncio.set_event_loop(new_loop)
            try:
                result_box["val"] = new_loop.run_until_complete(coro)
            except Exception as ex:
                err_box["err"] = ex
            finally:
                new_loop.close()

        t = threading.Thread(target=_runner, daemon=True)
        t.start()
        t.join(timeout=60)
        if "err" in err_box:
            raise err_box["err"]
        return result_box.get("val")

    return asyncio.run(coro)


async def _async_start_login(uid: int, phone: str, api_id: int, api_hash: str) -> dict:
    loop = asyncio.new_event_loop()
    client = TelegramClient(StringSession(), api_id, api_hash, loop=loop)
    await client.connect()
    sent = await client.send_code_request(phone)
    with _LOGIN_LOCK:
        old = _PENDING_LOGINS.get(uid)
        if old and old.get("client"):
            try:
                await old["client"].disconnect()
            except Exception:
                pass
        _PENDING_LOGINS[uid] = {
            "client": client,
            "loop": loop,
            "phone": phone,
            "api_id": api_id,
            "api_hash": api_hash,
            "phone_code_hash": sent.phone_code_hash,
        }
    return {"status": "code_sent", "phone": phone}


def start_phone_login(uid: int, phone: str, api_id: int = 0, api_hash: str = "") -> dict:
    """Start MTProto login by sending a Telegram OTP to the user's phone."""
    final_id, final_hash = _resolve_api_creds(uid, api_id, api_hash)
    if not final_id or not final_hash:
        return {
            "status": "error",
            "message": "TG_API_ID and TG_API_HASH are required (get free keys at https://my.telegram.org).",
        }

    # Store user's API creds if provided
    if api_id and api_hash:
        sync_update_tg_account(uid, {"api_id": int(api_id), "api_hash_enc": encrypt_secret(api_hash.strip())})

    try:
        # Keep the same loop alive across send_code_request -> sign_in
        result = {}
        err = {}

        def _bg():
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            client = TelegramClient(StringSession(), final_id, final_hash, loop=loop)
            try:
                loop.run_until_complete(client.connect())
                sent = loop.run_until_complete(client.send_code_request(phone))
                with _LOGIN_LOCK:
                    _PENDING_LOGINS[uid] = {
                        "client": client,
                        "loop": loop,
                        "phone": phone,
                        "api_id": final_id,
                        "api_hash": final_hash,
                        "phone_code_hash": sent.phone_code_hash,
                    }
                result["data"] = {"status": "code_sent", "phone": phone}
            except Exception as ex:
                err["ex"] = ex
                try:
                    loop.run_until_complete(client.disconnect())
                except Exception:
                    pass
                loop.close()

        t = threading.Thread(target=_bg, daemon=True)
        t.start()
        t.join(timeout=30)
        if "ex" in err:
            return {"status": "error", "message": str(err["ex"])}
        return result.get("data", {"status": "error", "message": "Timed out connecting to Telegram."})
    except Exception as e:
        return {"status": "error", "message": str(e)}


def complete_code_login(uid: int, code: str = "", password: str = "") -> dict:
    """Complete MTProto login with OTP code (and optional 2FA password)."""
    with _LOGIN_LOCK:
        pending = _PENDING_LOGINS.get(uid)
    if not pending:
        return {"status": "error", "message": "No pending login session. Start with /connect first."}

    client: TelegramClient = pending["client"]
    loop = pending["loop"]
    phone = pending["phone"]
    phone_code_hash = pending["phone_code_hash"]

    async def _finish():
        if password and not code:
            await client.sign_in(password=password)
        else:
            try:
                await client.sign_in(phone=phone, code=code.strip(), phone_code_hash=phone_code_hash)
            except SessionPasswordNeededError:
                if password:
                    await client.sign_in(password=password)
                else:
                    return {"status": "2fa_required", "message": "Two-step verification password required."}
        me = await client.get_me()
        session_str = client.session.save()
        await client.disconnect()
        return {
            "status": "connected",
            "session": session_str,
            "username": getattr(me, "username", "") or "",
            "first_name": getattr(me, "first_name", "") or "",
        }

    try:
        res = loop.run_until_complete(_finish())
        if res.get("status") == "connected":
            enc = encrypt_secret(res["session"])
            sync_save_tg_account(
                uid,
                encrypted_session=enc,
                phone=phone,
                username=res.get("username", ""),
                auto_reply=False,
            )
            with _LOGIN_LOCK:
                _PENDING_LOGINS.pop(uid, None)
            loop.close()
            return {
                "status": "connected",
                "username": res.get("username", ""),
                "first_name": res.get("first_name", ""),
            }
        return res
    except Exception as e:
        return {"status": "error", "message": str(e)}


def import_session_string(uid: int, session_str: str, api_id: int = 0, api_hash: str = "") -> dict:
    """Save a pre-generated Telethon StringSession securely encrypted."""
    final_id, final_hash = _resolve_api_creds(uid, api_id, api_hash)
    if not session_str or len(session_str.strip()) < 20:
        return {"status": "error", "message": "Invalid Telethon StringSession."}
    if api_id and api_hash:
        sync_update_tg_account(uid, {"api_id": int(api_id), "api_hash_enc": encrypt_secret(api_hash.strip())})

    async def _verify():
        client = TelegramClient(StringSession(session_str.strip()), final_id, final_hash)
        await client.connect()
        if not await client.is_user_authorized():
            await client.disconnect()
            return {"status": "error", "message": "Session is not authorized."}
        me = await client.get_me()
        await client.disconnect()
        return {
            "status": "connected",
            "username": getattr(me, "username", "") or "",
            "phone": getattr(me, "phone", "") or "",
        }

    if final_id and final_hash:
        try:
            info = _run_coro(_verify())
            if info.get("status") != "connected":
                return info
            sync_save_tg_account(
                uid,
                encrypted_session=encrypt_secret(session_str.strip()),
                phone=info.get("phone", ""),
                username=info.get("username", ""),
            )
            return info
        except Exception as e:
            return {"status": "error", "message": str(e)}

    # Allow storing even before API_ID/HASH are set
    sync_save_tg_account(uid, encrypted_session=encrypt_secret(session_str.strip()))
    return {"status": "connected", "username": "", "note": "Saved session. Configure TG_API_ID/TG_API_HASH to activate."}


def get_account_status(uid: int) -> dict:
    acct = sync_get_tg_account(uid)
    if not acct:
        return {"connected": False, "business_connected": False, "auto_reply": False}
    return {
        "connected": bool(acct.get("session")),
        "business_connected": bool(acct.get("business_conn_id")),
        "username": acct.get("username", ""),
        "phone_masked": (acct.get("phone", "")[:4] + "****") if acct.get("phone") else "",
        "auto_reply": bool(acct.get("auto_reply", False)),
        "updated": acct.get("updated", ""),
    }


def disconnect_account(uid: int) -> bool:
    return sync_delete_tg_account(uid)


def scrape_chat_history(uid: int, chat_target: str, limit: int = 50) -> dict:
    """Scrape messages from any Telegram chat, group, or channel using connected MTProto session."""
    acct = sync_get_tg_account(uid)
    if not acct or not acct.get("session"):
        return {"status": "error", "message": "No connected Telegram account. Use /connect first."}

    final_id, final_hash = _resolve_api_creds(uid)
    if not final_id or not final_hash:
        return {"status": "error", "message": "TG_API_ID and TG_API_HASH missing."}

    session_str = decrypt_secret(acct["session"])
    if not session_str:
        return {"status": "error", "message": "Could not decrypt stored session."}

    target: object = chat_target.strip()
    if target.lstrip("-").isdigit():
        target = int(target)

    async def _scrape():
        client = TelegramClient(StringSession(session_str), final_id, final_hash)
        await client.connect()
        try:
            entity = await client.get_entity(target)
            title = getattr(entity, "title", None) or getattr(entity, "username", None) or str(target)
            rows = []
            async for msg in client.iter_messages(entity, limit=min(max(limit, 1), 200)):
                if not (msg.message or msg.text):
                    continue
                sender = await msg.get_sender()
                sname = (
                    getattr(sender, "first_name", None)
                    or getattr(sender, "title", None)
                    or getattr(sender, "username", None)
                    or "User"
                )
                rows.append({
                    "id": msg.id,
                    "sender": sname,
                    "text": (msg.message or msg.text)[:1500],
                    "date": msg.date.isoformat() if msg.date else "",
                    "views": getattr(msg, "views", None),
                })
            rows.reverse()
            return {"status": "success", "title": title, "count": len(rows), "messages": rows}
        finally:
            await client.disconnect()

    try:
        return _run_coro(_scrape())
    except Exception as e:
        return {"status": "error", "message": str(e)}


def list_user_dialogs(uid: int, limit: int = 20) -> dict:
    """List recent Telegram chats/channels from connected personal account."""
    acct = sync_get_tg_account(uid)
    if not acct or not acct.get("session"):
        return {"status": "error", "message": "No connected Telegram account."}
    final_id, final_hash = _resolve_api_creds(uid)
    if not final_id or not final_hash:
        return {"status": "error", "message": "TG_API_ID and TG_API_HASH missing."}
    session_str = decrypt_secret(acct["session"])

    async def _dialogs():
        client = TelegramClient(StringSession(session_str), final_id, final_hash)
        await client.connect()
        try:
            items = []
            async for d in client.iter_dialogs(limit=min(limit, 40)):
                items.append({
                    "id": d.id,
                    "name": d.name,
                    "unread": d.unread_count,
                    "is_group": d.is_group,
                    "is_channel": d.is_channel,
                })
            return {"status": "success", "dialogs": items}
        finally:
            await client.disconnect()

    try:
        return _run_coro(_dialogs())
    except Exception as e:
        return {"status": "error", "message": str(e)}


def send_as_user(uid: int, chat_target: str, text: str) -> dict:
    """Send a message or channel post from the user's connected Telegram account."""
    acct = sync_get_tg_account(uid)
    if not acct or not acct.get("session"):
        return {"status": "error", "message": "No connected Telegram account."}
    final_id, final_hash = _resolve_api_creds(uid)
    if not final_id or not final_hash:
        return {"status": "error", "message": "TG_API_ID and TG_API_HASH missing."}
    session_str = decrypt_secret(acct["session"])
    target: object = chat_target.strip()
    if target.lstrip("-").isdigit():
        target = int(target)

    async def _send():
        client = TelegramClient(StringSession(session_str), final_id, final_hash)
        await client.connect()
        try:
            sent = await client.send_message(target, text, parse_mode="html")
            return {"status": "success", "message_id": sent.id}
        finally:
            await client.disconnect()

    try:
        return _run_coro(_send())
    except Exception as e:
        return {"status": "error", "message": str(e)}


def fetch_chat_messages_for_summary(uid: int, current_chat_id: int, target: str = "current", limit: int = 50) -> list[dict]:
    """Unified message fetcher: uses connected MTProto scraper if available, else bot's group buffer."""
    acct = sync_get_tg_account(uid)
    chat_ref = str(current_chat_id) if target == "current" else target
    if acct and acct.get("session") and chat_ref:
        res = scrape_chat_history(uid, chat_ref, limit=limit)
        if res.get("status") == "success":
            return res.get("messages", [])
    if current_chat_id:
        return sync_get_group_messages(current_chat_id, limit=limit)
    return []


class UserbotDaemonManager:
    """Optional background daemon running active auto_reply userbot listeners."""

    def __init__(self):
        self._threads: dict[int, threading.Thread] = {}
        self._stop_events: dict[int, threading.Event] = {}

    def start_for_user(self, uid: int):
        if uid in self._threads and self._threads[uid].is_alive():
            return
        acct = sync_get_tg_account(uid)
        if not acct or not acct.get("session") or not acct.get("auto_reply"):
            return
        final_id, final_hash = _resolve_api_creds(uid)
        if not final_id or not final_hash:
            return
        session_str = decrypt_secret(acct["session"])
        if not session_str:
            return

        stop_evt = threading.Event()
        self._stop_events[uid] = stop_evt

        def _worker():
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            client = TelegramClient(StringSession(session_str), final_id, final_hash, loop=loop)

            @client.on(events.NewMessage(incoming=True))
            async def _on_incoming(event):
                if stop_evt.is_set() or not event.is_private:
                    return
                sender = await event.get_sender()
                if getattr(sender, "bot", False):
                    return
                acct_now = sync_get_tg_account(uid)
                if not acct_now or not acct_now.get("auto_reply"):
                    return
                txt = (event.raw_text or "").strip()
                if not txt:
                    return
                from services.ai_router import run_agent_turn
                res = await asyncio.to_thread(
                    run_agent_turn,
                    txt,
                    uid,
                    getattr(sender, "first_name", "User") or "User",
                    getattr(sender, "username", "None") or "None",
                    None,
                    "auto:fast",
                    None,
                    "professional",
                    event.chat_id or uid,
                    True,
                )
                reply_html = res.get("response", "")
                if reply_html:
                    await event.reply(reply_html[:4000], parse_mode="html")

            async def _run():
                await client.connect()
                if not await client.is_user_authorized():
                    return
                while not stop_evt.is_set():
                    await asyncio.sleep(2)
                await client.disconnect()

            try:
                loop.run_until_complete(_run())
            except Exception as e:
                print(f"[userbot] Listener stopped for {uid}: {e}")
            finally:
                loop.close()

        t = threading.Thread(target=_worker, daemon=True)
        self._threads[uid] = t
        t.start()

    def stop_for_user(self, uid: int):
        evt = self._stop_events.get(uid)
        if evt:
            evt.set()

    def boot_all(self):
        for acct in sync_list_active_userbots():
            if acct.get("auto_reply"):
                self.start_for_user(int(acct["uid"]))


userbot_manager = UserbotDaemonManager()
