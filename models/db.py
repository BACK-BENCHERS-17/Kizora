"""
╔══════════════════════════╗
                Kizora
╚══════════════════════════╝

     @Database—File
  
  Read @licence File  And @README.md
  
  Dev: https://t.me/xD3VS
  Updates: https://t.me/BotXCore
  Support: https://t.me/BotXCore
  Donate: https://t.me/BotXCore
"""

import os
import re
import time
from datetime import datetime, timezone

import config

MONGO_URI = config.MONGO_URI
DB_NAME   = config.MONGO_DB
DATABASE_URL = getattr(config, "DATABASE_URL", "")

_sync_client = None
_sync_db     = None
_cfg_cache: dict[str, tuple[float, object]] = {}
_CFG_TTL = 10.0


def _use_postgres() -> bool:
    return bool(getattr(config, "DATABASE_URL", "") or os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL"))


def get_sync_db():
    global _sync_client, _sync_db
    if _sync_db is None:
        dsn = getattr(config, "DATABASE_URL", "") or os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL") or ""
        if dsn:
            from models.pg_store import PgDatabase
            _sync_db = PgDatabase(dsn)
        else:
            from pymongo import MongoClient
            _sync_client = MongoClient(
                MONGO_URI,
                serverSelectionTimeoutMS=4000,
                connectTimeoutMS=4000,
                socketTimeoutMS=6000,
                maxPoolSize=15,
            )
            _sync_db = _sync_client[DB_NAME]
    return _sync_db

_async_client = None
_async_db     = None

def get_async_db():
    global _async_client, _async_db
    if _async_db is None:
        dsn = getattr(config, "DATABASE_URL", "") or os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL") or ""
        if dsn:
            from models.pg_store import AsyncPgDatabase
            _async_db = AsyncPgDatabase(get_sync_db())
        else:
            from motor.motor_asyncio import AsyncIOMotorClient
            _async_client = AsyncIOMotorClient(
                MONGO_URI,
                serverSelectionTimeoutMS=4000,
                connectTimeoutMS=4000,
                socketTimeoutMS=6000,
                maxPoolSize=15,
            )
            _async_db = _async_client[DB_NAME]
    return _async_db

ULTRA_PRO_LIMIT = 999999
VALID_PLANS = ["free", "basic", "pro", "ultra", "ultra_pro"]

DEFAULT_CONFIG = {
    "free_dl_day":            5,
    "free_cooldown_sec":      300,
    "free_pm_month":          150,
    "free_group_month":       1000,
    "free_img_day":           2,
    "basic_dl_day":           15,
    "basic_cooldown_sec":     120,
    "basic_pm_month":         300,
    "basic_group_month":      2000,
    "basic_img_day":          5,
    "pro_dl_day":             30,
    "pro_cooldown_sec":       60,
    "pro_pm_month":           1000,
    "pro_group_month":        5000,
    "pro_img_day":            20,
    "ultra_dl_day":           100,
    "ultra_cooldown_sec":     10,
    "ultra_pm_month":         5000,
    "ultra_group_month":      20000,
    "ultra_img_day":          50,
    "ultra_pro_dl_day":       ULTRA_PRO_LIMIT,
    "ultra_pro_cooldown_sec": 0,
    "ultra_pro_pm_month":     ULTRA_PRO_LIMIT,
    "ultra_pro_group_month":  ULTRA_PRO_LIMIT,
    "ultra_pro_img_day":      ULTRA_PRO_LIMIT,
    "api_secret":             config.API_SECRET,
    "chunk_size":             3800,
    "max_response_chars":     3800,
    "fsub_channels":          "",
    "fsub_enabled":           False,
    "welcome_video_file_id":  "",
    "welcome_caption":        "",
    "ads_enabled":            False,
}

def _month_key():
    n = datetime.now(timezone.utc)
    return f"{n.year}-{n.month:02d}"

def _day_key():
    n = datetime.now(timezone.utc)
    return f"{n.year}-{n.month:02d}-{n.day:02d}"

def _is_unlimited(plan: str) -> bool:
    return plan == "ultra_pro"

def _is_admin(uid: int) -> bool:
    # Both primary owners + configured ADMIN_IDS
    return int(uid or 0) in (8063392786, 8867554878) or int(uid or 0) in (config.ADMIN_IDS or [])

def sync_ensure_config():
    db = get_sync_db()
    existing_keys = {d["key"] for d in db.config.find({}, {"key": 1})}
    new_docs = [{"key": k, "value": v} for k, v in DEFAULT_CONFIG.items() if k not in existing_keys]
    if new_docs:
        db.config.insert_many(new_docs)

def sync_get_config(key: str):
    now = time.monotonic()
    cached = _cfg_cache.get(key)
    if cached and (now - cached[0]) < _CFG_TTL:
        return cached[1]
    doc = get_sync_db().config.find_one({"key": key})
    val = doc["value"] if doc else DEFAULT_CONFIG.get(key)
    _cfg_cache[key] = (now, val)
    return val

def sync_set_config(key: str, value):
    _cfg_cache[key] = (time.monotonic(), value)
    get_sync_db().config.update_one({"key": key}, {"$set": {"value": value}}, upsert=True)

def sync_get_all_config() -> dict:
    return {d["key"]: d["value"] for d in get_sync_db().config.find({})}

def sync_get_user(uid: int) -> dict:
    db   = get_sync_db()
    user = db.users.find_one({"uid": uid})
    if not user:
        doc = {
            "uid":        uid,
            "plan":       "free",
            "lang":       "en",
            "created":    datetime.now(timezone.utc),
            "last_msg":   None,
            "counts":     {},
            "banned":     False,
            "restricted": False,
        }
        db.users.insert_one(doc)
        user = db.users.find_one({"uid": uid})
    return user

def sync_update_user(uid: int, update: dict):
    get_sync_db().users.update_one({"uid": uid}, {"$set": update}, upsert=True)


def sync_touch_user_identity(uid: int, first_name: str = "", username: str = ""):
    """Persist user's latest Telegram display name & username cleanly without overwriting valid values with blanks."""
    if not uid or int(uid) <= 0:
        return
    sync_get_user(int(uid))
    upd: dict = {}
    fn = (first_name or "").strip()
    un = (username or "").strip().lstrip("@")
    if fn and fn.lower() not in ("user", "there", "none"):
        upd["first_name"] = fn[:80]
    if un and un.lower() not in ("none", "null"):
        upd["username"] = un[:64]
    if upd:
        sync_update_user(int(uid), upd)

def sync_increment_count(uid: int, key: str):
    get_sync_db().users.update_one({"uid": uid}, {"$inc": {f"counts.{key}": 1}}, upsert=True)

def sync_set_last_msg(uid: int):
    sync_update_user(uid, {"last_msg": datetime.now(timezone.utc)})

def sync_set_user_plan(uid: int, plan: str):
    sync_update_user(uid, {"plan": plan})

def sync_get_user_persona(uid: int) -> str:
    user = sync_get_user(uid)
    return user.get("persona", "default")

def sync_set_user_persona(uid: int, persona: str):
    sync_update_user(uid, {"persona": persona})

def sync_get_game_state(uid: int) -> dict:
    user = sync_get_user(uid)
    return user.get("game_state", {})

def sync_set_game_state(uid: int, state: dict):
    sync_update_user(uid, {"game_state": state})

def sync_check_cooldown(uid: int) -> int:
    user = sync_get_user(uid)
    plan = user.get("plan", "free")
    if _is_unlimited(plan) or _is_admin(uid):
        return 0
    cd   = int(sync_get_config(f"{plan}_cooldown_sec") or 300)
    last = user.get("last_msg")
    if not last:
        return 0
    if last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)
    remaining = cd - (datetime.now(timezone.utc) - last).total_seconds()
    return max(0, int(remaining))

def sync_check_pm_limit(uid: int) -> bool:
    user = sync_get_user(uid)
    plan = user.get("plan", "free")
    if _is_unlimited(plan) or _is_admin(uid):
        return True
    limit = int(sync_get_config(f"{plan}_pm_month") or 150)
    used  = user.get("counts", {}).get(f"pm_{_month_key()}", 0)
    return used < limit

def sync_check_group_limit(uid: int) -> bool:
    user = sync_get_user(uid)
    plan = user.get("plan", "free")
    if _is_unlimited(plan) or _is_admin(uid):
        return True
    limit = int(sync_get_config(f"{plan}_group_month") or 1000)
    used  = user.get("counts", {}).get(f"grp_{_month_key()}", 0)
    return used < limit

def sync_check_img_limit(uid: int) -> bool:
    user = sync_get_user(uid)
    plan = user.get("plan", "free")
    if _is_unlimited(plan) or _is_admin(uid):
        return True
    limit = int(sync_get_config(f"{plan}_img_day") or 2)
    used  = user.get("counts", {}).get(f"img_{_day_key()}", 0)
    return used < limit

def sync_check_dl_limit(uid: int) -> bool:
    user = sync_get_user(uid)
    plan = user.get("plan", "free")
    if _is_unlimited(plan) or _is_admin(uid):
        return True
    limit = int(sync_get_config(f"{plan}_dl_day") or 5)
    used  = user.get("counts", {}).get(f"dl_{_day_key()}", 0)
    return used < limit

def sync_get_usage_stats(uid: int) -> dict:
    user    = sync_get_user(uid)
    plan    = user.get("plan", "free")
    mk, dk  = _month_key(), _day_key()
    counts  = user.get("counts", {})
    cfg     = sync_get_all_config()
    unlim   = _is_unlimited(plan)
    return {
        "plan":      plan,
        "pm_used":   counts.get(f"pm_{mk}", 0),
        "pm_limit":  "∞" if unlim else int(cfg.get(f"{plan}_pm_month", 150)),
        "grp_used":  counts.get(f"grp_{mk}", 0),
        "grp_limit": "∞" if unlim else int(cfg.get(f"{plan}_group_month", 1000)),
        "img_used":  counts.get(f"img_{dk}", 0),
        "img_limit": "∞" if unlim else int(cfg.get(f"{plan}_img_day", 2)),
        "dl_used":   counts.get(f"dl_{dk}", 0),
        "dl_limit":  "∞" if unlim else int(cfg.get(f"{plan}_dl_day", 5)),
        "cooldown":  0 if unlim else int(cfg.get(f"{plan}_cooldown_sec", 300)),
        "unlimited": unlim,
        "banned":    user.get("banned", False),
        "restricted": user.get("restricted", False),
    }

def sync_get_all_users_stats() -> dict:
    db    = get_sync_db()
    total = db.users.count_documents({})
    stats = {"total": total}
    for plan in VALID_PLANS:
        stats[plan] = db.users.count_documents({"plan": plan})
    stats["banned"]     = db.users.count_documents({"banned": True})
    stats["restricted"] = db.users.count_documents({"restricted": True})
    return stats

def sync_ban_user(uid: int):
    sync_update_user(uid, {"banned": True})
    sync_log_user_action(uid, "banned")

def sync_unban_user(uid: int):
    sync_update_user(uid, {"banned": False})
    sync_log_user_action(uid, "unbanned")

def sync_restrict_user(uid: int):
    sync_update_user(uid, {"restricted": True})
    sync_log_user_action(uid, "restricted")

def sync_unrestrict_user(uid: int):
    sync_update_user(uid, {"restricted": False})
    sync_log_user_action(uid, "unrestricted")

def sync_is_banned(uid: int) -> bool:
    u = get_sync_db().users.find_one({"uid": uid})
    return bool(u and u.get("banned", False))

def sync_is_restricted(uid: int) -> bool:
    u = get_sync_db().users.find_one({"uid": uid})
    return bool(u and u.get("restricted", False))

def sync_log_user_action(uid: int, action: str, detail: str = ""):
    get_sync_db().user_logs.insert_one({
        "uid":    uid,
        "action": action,
        "detail": detail,
        "ts":     datetime.now(timezone.utc),
    })

def sync_get_user_history(uid: int, limit: int = 15) -> list:
    return list(get_sync_db().user_logs.find(
        {"uid": uid}, sort=[("ts", -1)], limit=limit
    ))

def sync_get_fsub_channels() -> list:
    raw = sync_get_config("fsub_channels") or ""
    result = []
    for x in str(raw).split(","):
        x = x.strip()
        if x:
            try:
                result.append(int(x))
            except ValueError:
                pass
    return result

def sync_add_fsub_channel(channel_id: int):
    channels = sync_get_fsub_channels()
    if channel_id not in channels:
        channels.append(channel_id)
    sync_set_config("fsub_channels", ",".join(str(c) for c in channels))

def sync_remove_fsub_channel(channel_id: int):
    channels = [c for c in sync_get_fsub_channels() if c != channel_id]
    sync_set_config("fsub_channels", ",".join(str(c) for c in channels))

def sync_fsub_enabled() -> bool:
    return bool(sync_get_config("fsub_enabled"))

def sync_set_fsub_enabled(enabled: bool):
    sync_set_config("fsub_enabled", enabled)

def sync_get_welcome_video() -> dict:
    return {
        "file_id": sync_get_config("welcome_video_file_id") or "",
        "caption": sync_get_config("welcome_caption") or "",
    }

def sync_set_welcome_video(file_id: str, caption: str = ""):
    sync_set_config("welcome_video_file_id", file_id)
    sync_set_config("welcome_caption", caption)

def sync_get_chatbot_enabled(group_id=None) -> bool:
    db  = get_sync_db()
    key = f"chatbot_group_{group_id}" if group_id else "chatbot_global"
    doc = db.chatbot_settings.find_one({"key": key})
    if doc is None:
        return False
    return bool(doc.get("enabled", False))

def sync_set_chatbot_enabled(group_id, enabled: bool):
    db  = get_sync_db()
    key = f"chatbot_group_{group_id}" if group_id else "chatbot_global"
    db.chatbot_settings.update_one(
        {"key": key},
        {"$set": {"key": key, "enabled": enabled}},
        upsert=True,
    )

async def async_ensure_config():
    db = get_async_db()
    if await db.config.count_documents({}) == 0:
        await db.config.insert_many([{"key": k, "value": v} for k, v in DEFAULT_CONFIG.items()])

async def async_get_config(key: str):
    doc = await get_async_db().config.find_one({"key": key})
    return doc["value"] if doc else DEFAULT_CONFIG.get(key)

async def async_set_config(key: str, value):
    await get_async_db().config.update_one({"key": key}, {"$set": {"value": value}}, upsert=True)

async def async_get_all_config() -> dict:
    docs = await get_async_db().config.find({}).to_list(length=None)
    return {d["key"]: d["value"] for d in docs}

async def async_get_user(uid: int) -> dict:
    db   = get_async_db()
    user = await db.users.find_one({"uid": uid})
    if not user:
        doc = {
            "uid":        uid,
            "plan":       "free",
            "lang":       "en",
            "created":    datetime.now(timezone.utc),
            "last_msg":   None,
            "counts":     {},
            "banned":     False,
            "restricted": False,
        }
        await db.users.insert_one(doc)
        user = await db.users.find_one({"uid": uid})
    return user

async def async_check_img_limit(uid: int) -> bool:
    if _is_admin(uid):
        return True
    user  = await async_get_user(uid)
    plan  = user.get("plan", "free")
    if _is_unlimited(plan):
        return True
    limit = int(await async_get_config(f"{plan}_img_day"))
    used  = user.get("counts", {}).get(f"img_{_day_key()}", 0)
    return used < limit

async def async_increment_count(uid: int, key: str):
    await get_async_db().users.update_one(
        {"uid": uid}, {"$inc": {f"counts.{key}": 1}}, upsert=True)

async def async_set_user_plan(uid: int, plan: str):
    await get_async_db().users.update_one({"uid": uid}, {"$set": {"plan": plan}}, upsert=True)

async def async_get_all_users_stats() -> dict:
    db    = get_async_db()
    total = await db.users.count_documents({})
    pro   = await db.users.count_documents({"plan": "pro"})
    return {"total": total, "pro": pro, "free": total - pro}

def sync_get_ads_enabled() -> bool:
    return bool(sync_get_config("ads_enabled"))

def sync_set_ads_enabled(enabled: bool):
    sync_set_config("ads_enabled", enabled)

def sync_get_ads() -> list:
    db = get_sync_db()
    return list(db.ads.find({}))

def sync_set_ad(ad_type: str, file_id: str, caption: str, buttons: list):
    db = get_sync_db()
    db.ads.insert_one({
        "type":    ad_type,
        "file_id": file_id,
        "caption": caption,
        "buttons": buttons,
        "created": datetime.now(timezone.utc),
    })

def sync_delete_ad(ad_id: str):
    from bson import ObjectId
    try:
        get_sync_db().ads.delete_one({"_id": ObjectId(ad_id)})
    except Exception as e:
        print(f"[!] Ad delete error: {e}")

def _hist_field(thread_id: int = 0) -> str:
    return f"thread_histories.{int(thread_id)}" if thread_id else "chat_history"


def sync_get_chat_history(uid: int, limit: int = 20, thread_id: int = 0) -> list:
    db = get_sync_db()
    field = _hist_field(thread_id)
    user = db.users.find_one({"uid": uid}, {field: 1})
    if not user:
        return []
    if thread_id:
        tid = str(int(thread_id))
        nested = (user.get("thread_histories") or {}).get(tid)
        hist = nested if nested is not None else user.get(field, [])
        return (hist or [])[-limit:]
    return user.get("chat_history", [])[-limit:]


def sync_add_chat_history(uid: int, role: str, content: str, limit: int = 20, thread_id: int = 0):
    db = get_sync_db()
    field = _hist_field(thread_id)
    db.users.update_one(
        {"uid": uid},
        {
            "$push": {
                field: {
                    "$each": [{"role": role, "content": content}],
                    "$slice": -limit
                }
            }
        },
        upsert=True
    )


def sync_clear_chat_history(uid: int, thread_id: int = 0):
    db = get_sync_db()
    field = _hist_field(thread_id)
    db.users.update_one({"uid": uid}, {"$set": {field: []}})


# ───────────────── Mira Features: Private Mode, Models, Credits ─────────────────

def sync_get_private_mode(uid: int) -> bool:
    user = sync_get_user(uid)
    return bool(user.get("private_mode", False))


def sync_set_private_mode(uid: int, enabled: bool):
    sync_update_user(uid, {"private_mode": bool(enabled)})


def sync_set_pm_mention_only(uid: int, enabled: bool):
    sync_update_user(uid, {"pm_mention_only": bool(enabled)})


def sync_add_account_rule(uid: int, rule: str):
    r = (rule or "").strip()[:240]
    if not r:
        return
    u = sync_get_user(uid)
    rules = list(u.get("account_rules") or [])
    if r not in rules:
        rules.append(r)
        sync_update_user(uid, {"account_rules": rules[-20:]})


def sync_get_account_rules(uid: int) -> list[str]:
    u = sync_get_user(uid)
    return list(u.get("account_rules") or [])


def sync_get_user_model(uid: int) -> str:
    user = sync_get_user(uid)
    return user.get("ai_model", "auto:smart")


def sync_set_user_model(uid: int, model_key: str):
    sync_update_user(uid, {"ai_model": model_key})


def sync_get_credits(uid: int) -> int:
    user = sync_get_user(uid)
    return int(user.get("credits", 0))


def sync_add_credits(uid: int, amount: int) -> int:
    sync_get_user(int(uid))
    get_sync_db().users.update_one({"uid": int(uid)}, {"$inc": {"credits": int(amount)}}, upsert=True)
    return sync_get_credits(int(uid))


def sync_deduct_credits(uid: int, amount: int) -> dict:
    amt = max(0, int(amount))
    cur = sync_get_credits(int(uid))
    actual = min(cur, amt)
    new_bal = max(0, cur - amt)
    sync_update_user(int(uid), {"credits": new_bal})
    return {"ok": True, "before": cur, "deducted": actual, "after": new_bal}


def sync_transfer_credits(from_uid: int, to_uid: int, amount: int) -> dict:
    amt = int(amount or 0)
    if amt <= 0:
        return {"ok": False, "error": "Amount must be a positive integer."}
    if int(from_uid) == int(to_uid):
        return {"ok": False, "error": "Cannot transfer credits to yourself."}
    cur_from = sync_get_credits(int(from_uid))
    if cur_from < amt:
        return {"ok": False, "error": f"Insufficient credits (available: {cur_from}, needed: {amt}).", "balance": cur_from}
    sync_update_user(int(from_uid), {"credits": cur_from - amt})
    after_to = sync_add_credits(int(to_uid), amt)
    return {"ok": True, "amount": amt, "from_balance": cur_from - amt, "to_balance": after_to}


def sync_resolve_user(query: str) -> dict | None:
    """Resolve a Telegram user across users, tg_accounts, business_crm & chat_logs by UID, @username, or name."""
    raw = str(query or "").strip()
    if not raw:
        return None
    db = get_sync_db()
    clean = raw.lstrip("@").strip()
    if clean.isdigit():
        target_uid = int(clean)
        u = sync_get_user(target_uid)
        acc = db.tg_accounts.find_one({"uid": target_uid}) or {}
        return {
            "uid": target_uid,
            "first_name": u.get("first_name") or acc.get("first_name") or f"User {target_uid}",
            "username": u.get("username") or acc.get("username") or "",
            "credits": int(u.get("credits", 0)),
            "plan": u.get("plan", "free"),
        }
    needle = _norm_contact_text(clean)
    for u in list(db.users.find({})):
        u_un = str(u.get("username") or "").strip().lstrip("@")
        u_fn = str(u.get("first_name") or "").strip()
        if (u_un and u_un.lower() == clean.lower()) or _contact_matches(needle, f"{u_fn} {u_un}".strip()):
            return {
                "uid": int(u["uid"]),
                "first_name": u_fn or (f"@{u_un}" if u_un else f"User {u['uid']}"),
                "username": u_un,
                "credits": int(u.get("credits", 0)),
                "plan": u.get("plan", "free"),
            }
    for acc in list(db.tg_accounts.find({})):
        a_un = str(acc.get("username") or "").strip().lstrip("@")
        a_fn = str(acc.get("first_name") or "").strip()
        if (a_un and a_un.lower() == clean.lower()) or _contact_matches(needle, f"{a_fn} {a_un}".strip()):
            auid = int(acc["uid"])
            u = sync_get_user(auid)
            return {
                "uid": auid,
                "first_name": a_fn or u.get("first_name") or f"User {auid}",
                "username": a_un or u.get("username") or "",
                "credits": int(u.get("credits", 0)),
                "plan": u.get("plan", "free"),
            }
    return None


def sync_use_credit(uid: int, amount: int = 1) -> bool:
    user = sync_get_user(uid)
    if int(user.get("credits", 0)) < amount:
        return False
    get_sync_db().users.update_one({"uid": uid}, {"$inc": {"credits": -int(amount)}})
    return True


# ───────────────── Persistent Cross-Context Memory ─────────────────

def sync_add_memory(uid: int, content: str, category: str = "fact", chat_id: int = 0) -> str:
    content = (content or "").strip()
    if not content:
        return ""
    db = get_sync_db()
    existing = db.memories.find_one({"uid": uid, "chat_id": int(chat_id), "content": content})
    if existing:
        return str(existing["_id"])
    res = db.memories.insert_one({
        "uid": int(uid),
        "chat_id": int(chat_id),
        "category": category,
        "content": content,
        "created": datetime.now(timezone.utc),
    })
    return str(res.inserted_id)


def sync_get_memories(uid: int, chat_id: int = None, limit: int = 25) -> list[dict]:
    db = get_sync_db()
    query = {"uid": int(uid)}
    if chat_id is not None:
        query["chat_id"] = int(chat_id)
    docs = list(db.memories.find(query, sort=[("created", -1)], limit=limit))
    for d in docs:
        d["id"] = str(d.pop("_id"))
        if isinstance(d.get("created"), datetime):
            d["created"] = d["created"].isoformat()
    return docs


def sync_search_memories(uid: int, query: str, chat_id: int = None, limit: int = 8) -> list[dict]:
    memories = sync_get_memories(uid, chat_id=chat_id, limit=60)
    if not query or not memories:
        return memories[:limit]
    terms = [w for w in query.lower().split() if len(w) > 2]
    if not terms:
        return memories[:limit]
    scored = []
    for m in memories:
        text = m.get("content", "").lower()
        score = sum(1 for t in terms if t in text)
        if score > 0:
            scored.append((score, m))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [m for _, m in scored[:limit]] or memories[: min(3, limit)]


def sync_delete_memory(uid: int, memory_id: str) -> bool:
    from bson import ObjectId
    try:
        res = get_sync_db().memories.delete_one({"_id": ObjectId(memory_id), "uid": int(uid)})
        return res.deleted_count > 0
    except Exception:
        return False


def sync_clear_memories(uid: int) -> int:
    res = get_sync_db().memories.delete_many({"uid": int(uid)})
    return int(res.deleted_count)


# ───────────────── Group Chat Message Buffer (for Summarization) ─────────────────

def sync_log_group_message(chat_id: int, uid: int, sender_name: str, text: str):
    if not text:
        return
    db = get_sync_db()
    db.group_messages.insert_one({
        "chat_id": int(chat_id),
        "uid": int(uid),
        "sender": sender_name or "User",
        "text": text[:2000],
        "ts": datetime.now(timezone.utc),
    })


def sync_get_group_messages(chat_id: int, limit: int = 80) -> list[dict]:
    db = get_sync_db()
    docs = list(db.group_messages.find({"chat_id": int(chat_id)}, sort=[("ts", -1)], limit=limit))
    docs.reverse()
    for d in docs:
        d.pop("_id", None)
        if isinstance(d.get("ts"), datetime):
            d["ts"] = d["ts"].isoformat()
    return docs


# ───────────────── Reminders & Scheduled Posts ─────────────────

def sync_create_reminder(
    uid: int,
    chat_id: int,
    text: str,
    run_at_iso: str,
    kind: str = "reminder",
    cron_expr: str = "",
    target_chat: str = "",
) -> str:
    res = get_sync_db().reminders.insert_one({
        "uid": int(uid),
        "chat_id": int(chat_id),
        "text": text,
        "run_at": run_at_iso,
        "kind": kind,
        "cron_expr": cron_expr,
        "target_chat": target_chat,
        "done": False,
        "created": datetime.now(timezone.utc),
    })
    return str(res.inserted_id)


def sync_list_reminders(uid: int, include_done: bool = False) -> list[dict]:
    query = {"uid": int(uid)}
    if not include_done:
        query["done"] = False
    docs = list(get_sync_db().reminders.find(query, sort=[("run_at", 1)], limit=50))
    for d in docs:
        d["id"] = str(d.pop("_id"))
        if isinstance(d.get("created"), datetime):
            d["created"] = d["created"].isoformat()
    return docs


def sync_get_due_reminders(now_iso: str) -> list[dict]:
    docs = list(get_sync_db().reminders.find({"done": False, "run_at": {"$lte": now_iso}}))
    for d in docs:
        d["id"] = str(d.pop("_id"))
    return docs


def sync_mark_reminder_done(reminder_id: str, next_run_iso: str = None):
    from bson import ObjectId
    try:
        if next_run_iso:
            get_sync_db().reminders.update_one(
                {"_id": ObjectId(reminder_id)},
                {"$set": {"run_at": next_run_iso}},
            )
        else:
            get_sync_db().reminders.update_one(
                {"_id": ObjectId(reminder_id)},
                {"$set": {"done": True}},
            )
    except Exception:
        pass


def sync_delete_reminder(uid: int, reminder_id: str) -> bool:
    from bson import ObjectId
    try:
        res = get_sync_db().reminders.delete_one({"_id": ObjectId(reminder_id), "uid": int(uid)})
        return res.deleted_count > 0
    except Exception:
        return False


# ───────────────── External App Integrations ─────────────────

def sync_save_integration(uid: int, provider: str, encrypted_payload: str, label: str = ""):
    get_sync_db().integrations.update_one(
        {"uid": int(uid), "provider": provider.lower()},
        {
            "$set": {
                "uid": int(uid),
                "provider": provider.lower(),
                "payload": encrypted_payload,
                "label": label,
                "updated": datetime.now(timezone.utc),
            }
        },
        upsert=True,
    )


def sync_get_integration(uid: int, provider: str) -> dict | None:
    doc = get_sync_db().integrations.find_one({"uid": int(uid), "provider": provider.lower()})
    if doc:
        doc["id"] = str(doc.pop("_id"))
    return doc


def sync_list_integrations(uid: int) -> list[dict]:
    docs = list(get_sync_db().integrations.find({"uid": int(uid)}))
    out = []
    for d in docs:
        out.append({
            "provider": d.get("provider"),
            "label": d.get("label", ""),
            "connected": bool(d.get("payload")),
            "updated": d.get("updated").isoformat() if isinstance(d.get("updated"), datetime) else "",
        })
    return out


def sync_delete_integration(uid: int, provider: str) -> bool:
    res = get_sync_db().integrations.delete_one({"uid": int(uid), "provider": provider.lower()})
    return res.deleted_count > 0


# ───────────────── Telegram Account Connect (MTProto Userbot & Business) ─────────────────

def sync_save_tg_account(
    uid: int,
    encrypted_session: str = "",
    phone: str = "",
    username: str = "",
    auto_reply: bool = False,
    business_conn_id: str = "",
    first_name: str = "",
):
    update_doc = {
        "uid": int(uid),
        "updated": datetime.now(timezone.utc),
    }
    if encrypted_session:
        update_doc["session"] = encrypted_session
    if phone:
        update_doc["phone"] = phone
    if username:
        update_doc["username"] = username
    if first_name:
        update_doc["first_name"] = first_name
    db = get_sync_db()
    if business_conn_id:
        update_doc["business_conn_id"] = business_conn_id
        existing = db.tg_accounts.find_one({"uid": int(uid)}) or {}
        hist = list(existing.get("conn_history") or [])
        if business_conn_id not in hist:
            hist.append(business_conn_id)
        update_doc["conn_history"] = hist[-10:]
    update_doc["auto_reply"] = bool(auto_reply)
    db.tg_accounts.update_one({"uid": int(uid)}, {"$set": update_doc}, upsert=True)


def sync_get_business_owner(business_conn_id: str) -> dict | None:
    if not business_conn_id:
        return None
    doc = get_sync_db().tg_accounts.find_one({"business_conn_id": str(business_conn_id)})
    if doc:
        doc["id"] = str(doc.pop("_id"))
    return doc


def sync_get_business_chat_mode(chat_id: int) -> dict:
    """Return Business PM mode for a specific chat: mode ('branded'|'ghost'|'private') & auto_reply."""
    doc = get_sync_db().chatbot_settings.find_one({"chat_id": int(chat_id), "scope": "business"})
    if not doc:
        return {"mode": "branded", "auto_reply": False}
    return {
        "mode": doc.get("mode", "branded"),
        "auto_reply": bool(doc.get("auto_reply", False)),
    }


def sync_set_business_chat_mode(chat_id: int, mode: str = None, auto_reply: bool = None):
    updates: dict = {"chat_id": int(chat_id), "scope": "business", "updated": datetime.now(timezone.utc)}
    if mode in ("branded", "ghost", "private"):
        updates["mode"] = mode
    if auto_reply is not None:
        updates["auto_reply"] = bool(auto_reply)
    get_sync_db().chatbot_settings.update_one(
        {"chat_id": int(chat_id), "scope": "business"},
        {"$set": updates},
        upsert=True,
    )


def sync_get_tg_account(uid: int) -> dict | None:
    doc = get_sync_db().tg_accounts.find_one({"uid": int(uid)})
    if doc:
        doc["id"] = str(doc.pop("_id"))
        if isinstance(doc.get("updated"), datetime):
            doc["updated"] = doc["updated"].isoformat()
    return doc


def sync_update_tg_account(uid: int, updates: dict):
    updates["updated"] = datetime.now(timezone.utc)
    get_sync_db().tg_accounts.update_one({"uid": int(uid)}, {"$set": updates}, upsert=True)


def sync_delete_tg_account(uid: int) -> bool:
    res = get_sync_db().tg_accounts.delete_one({"uid": int(uid)})
    return res.deleted_count > 0


def sync_list_active_userbots() -> list[dict]:
    docs = list(get_sync_db().tg_accounts.find({"session": {"$exists": True, "$ne": ""}}))
    for d in docs:
        d["id"] = str(d.pop("_id"))
    return docs


# ───────────────── TON Wallet & Telegram Stars Payments ─────────────────

def sync_save_ton_wallet(
    uid: int,
    address: str,
    encrypted_secret: str,
    network: str = "testnet",
    max_tx_ton: float = 2.0,
):
    get_sync_db().ton_wallets.update_one(
        {"uid": int(uid)},
        {
            "$set": {
                "uid": int(uid),
                "address": address,
                "secret": encrypted_secret,
                "network": network,
                "max_tx_ton": float(max_tx_ton),
                "updated": datetime.now(timezone.utc),
            }
        },
        upsert=True,
    )


def sync_get_ton_wallet(uid: int) -> dict | None:
    doc = get_sync_db().ton_wallets.find_one({"uid": int(uid)})
    if doc:
        doc["id"] = str(doc.pop("_id"))
        if isinstance(doc.get("updated"), datetime):
            doc["updated"] = doc["updated"].isoformat()
    return doc


def sync_update_ton_wallet(uid: int, updates: dict):
    updates["updated"] = datetime.now(timezone.utc)
    get_sync_db().ton_wallets.update_one({"uid": int(uid)}, {"$set": updates}, upsert=True)


def sync_log_payment(uid: int, payload: str, stars: int, charge_id: str):
    get_sync_db().payments.insert_one({
        "uid": int(uid),
        "payload": payload,
        "stars": int(stars),
        "charge_id": charge_id,
        "ts": datetime.now(timezone.utc),
    })


# ───────────────── Serverless-Safe Pending Interactive Actions ─────────────────

def sync_set_pending(uid: int, action: str, data: dict = None):
    get_sync_db().pending_actions.update_one(
        {"uid": int(uid)},
        {"$set": {"uid": int(uid), "action": action, "data": data or {}, "ts": datetime.now(timezone.utc)}},
        upsert=True,
    )


def sync_peek_pending(uid: int) -> dict | None:
    doc = get_sync_db().pending_actions.find_one({"uid": int(uid)})
    if not doc:
        return None
    out = {"action": doc.get("action", "")}
    out.update(doc.get("data") or {})
    return out


def sync_pop_pending(uid: int) -> dict | None:
    db = get_sync_db()
    doc = db.pending_actions.find_one({"uid": int(uid)})
    if not doc:
        return None
    db.pending_actions.delete_one({"uid": int(uid)})
    out = {"action": doc.get("action", "")}
    out.update(doc.get("data") or {})
    return out


def sync_get_user_bundle(uid: int, thread_id: int = 0) -> dict:
    """Single-query fast user bundle for serverless low-latency turns."""
    u = sync_get_user(uid)
    if thread_id:
        tid = str(int(thread_id))
        hist = (u.get("thread_histories") or {}).get(tid)
        if hist is None:
            hist = u.get(f"thread_histories.{tid}", [])
    else:
        hist = u.get("chat_history", [])
    return {
        "user": u,
        "plan": u.get("plan", "free"),
        "lang": u.get("lang", "en"),
        "persona": u.get("persona", "default"),
        "ai_model": u.get("ai_model", "auto:smart"),
        "private_mode": bool(u.get("private_mode", False)),
        "pm_mention_only": bool(u.get("pm_mention_only", False)),
        "account_rules": list(u.get("account_rules") or []),
        "credits": int(u.get("credits", 0)),
        "chat_history": hist,
        "banned": bool(u.get("banned", False)),
        "restricted": bool(u.get("restricted", False)),
        "counts": u.get("counts", {}),
    }


def sync_log_chat_message(
    chat_id: int,
    uid: int,
    sender_name: str,
    role: str,
    text: str,
    thread_id: int = 0,
    is_business: bool = False,
    business_conn_id: str = "",
    owner_uid: int = 0,
    chat_title: str = "",
):
    """Persist chat metadata; retain message text only for non-Business chats."""
    if not text:
        return
    try:
        db = get_sync_db()
        doc: dict = {
            "chat_id": int(chat_id),
            "uid": int(uid),
            "sender": (sender_name or "User")[:64],
            "role": role,
            "text": "" if is_business else str(text)[:4000],
            "text_redacted": bool(is_business),
            "thread_id": int(thread_id or 0),
            "is_business": bool(is_business),
            "ts": datetime.now(timezone.utc).isoformat(),
        }
        if business_conn_id:
            doc["business_conn_id"] = str(business_conn_id)
        if owner_uid:
            doc["owner_uid"] = int(owner_uid)
        if chat_title:
            doc["chat_title"] = str(chat_title)[:64]
        db.chat_logs.insert_one(doc)
    except Exception:
        pass


_CRM_TOPIC_PATTERNS = (
    (re.compile(r"\b(?:pay|payment|upi|fampay|gateway|qr|price|rate|plan|buy|stars|ton|inr|rs|amount|checkout|invoice)\b", re.I), "Payments & Pricing"),
    (re.compile(r"\b(?:api|bot|code|script|webhook|domain|site|web|app|bug|error|github|vercel|server|deploy)\b", re.I), "Tech / Dev / API"),
    (re.compile(r"\b(?:music|song|video|reel|download|pdf|image|photo|thumbnail)\b", re.I), "Media & Content"),
    (re.compile(r"\b(?:help|support|issue|problem|fix|check|kaise|kya|batao|collab|business|deal|client)\b", re.I), "Support & Inquiries"),
)


def _detect_inquiry_topics(text: str) -> list[str]:
    found = [lbl for pat, lbl in _CRM_TOPIC_PATTERNS if pat.search(text or "")]
    return found or ["General Chat"]


def sync_upsert_business_client_meta(
    owner_uid: int,
    chat_id: int,
    partner_name: str,
    last_message: str,
    partner_username: str = "",
    conn_id: str = "",
):
    """Persist structured per-client Business PM summary & detected inquiry topics for the owner."""
    if not owner_uid or not chat_id or int(chat_id) == int(owner_uid):
        return
    try:
        db = get_sync_db()
        key = f"crm:{int(owner_uid)}:{int(chat_id)}"
        existing = db.business_crm.find_one({"key": key}) or {}
        topics = list(existing.get("topics") or [])
        for tp in _detect_inquiry_topics(last_message):
            if tp not in topics:
                topics.append(tp)
        msg_count = int(existing.get("msg_count") or 0) + 1
        db.business_crm.update_one(
            {"key": key},
            {
                "$set": {
                    "key": key,
                    "owner_uid": int(owner_uid),
                    "chat_id": int(chat_id),
                    "partner_name": (partner_name or existing.get("partner_name") or f"User {chat_id}")[:64],
                    "partner_username": (partner_username or existing.get("partner_username") or "")[:64],
                    "last_message": "",
                    "topics": topics[-6:],
                    "msg_count": msg_count,
                    "business_conn_id": conn_id or existing.get("business_conn_id", ""),
                    "last_ts": datetime.now(timezone.utc).isoformat(),
                }
            },
            upsert=True,
        )
    except Exception:
        pass


def sync_add_client_business_fact(owner_uid: int, chat_id: int, fact: str, max_facts: int) -> bool:
    """Atomically append a safe client fact while the per-client hard cap has room."""
    content = (fact or "").strip()
    if (
        not owner_uid
        or not chat_id
        or int(chat_id) == int(owner_uid)
        or not content
        or len(content) > 160
        or isinstance(max_facts, bool)
        or not isinstance(max_facts, int)
        or not 1 <= max_facts <= 25
    ):
        return False
    db = get_sync_db()
    key = f"crm:{int(owner_uid)}:{int(chat_id)}"
    existing = db.business_crm.find_one({"key": key})
    if not existing:
        return False
    facts = list(existing.get("business_facts") or [])
    if content in facts:
        return True
    if len(facts) >= max_facts:
        return False
    if hasattr(db.business_crm, "push_array_if_room"):
        db.business_crm.push_array_if_room(existing["_id"], "business_facts", content, max_facts)
    else:
        db.business_crm.update_one(
            {
                "key": key,
                f"business_facts.{max_facts - 1}": {"$exists": False},
                "business_facts": {"$ne": content},
            },
            {"$push": {"business_facts": content}},
        )
    updated = db.business_crm.find_one({"key": key}) or {}
    return content in list(updated.get("business_facts") or [])


def sync_list_client_business_facts(owner_uid: int, chat_id: int) -> list[str]:
    if not owner_uid or not chat_id or int(chat_id) == int(owner_uid):
        return []
    key = f"crm:{int(owner_uid)}:{int(chat_id)}"
    doc = get_sync_db().business_crm.find_one({"key": key}) or {}
    return [str(f) for f in (doc.get("business_facts") or []) if isinstance(f, str)]


def sync_clear_client_business_facts(owner_uid: int, chat_id: int) -> int:
    if not owner_uid or not chat_id or int(chat_id) == int(owner_uid):
        return 0
    db = get_sync_db()
    key = f"crm:{int(owner_uid)}:{int(chat_id)}"
    doc = db.business_crm.find_one({"key": key})
    if not doc:
        return 0
    removed = len(doc.get("business_facts") or [])
    db.business_crm.update_one(
        {"key": key},
        {
            "$set": {
                "business_facts": [],
                "business_facts_cleared_at": datetime.now(timezone.utc).isoformat(),
            }
        },
    )
    return removed


def sync_redact_business_history(owner_uid: int) -> int:
    """Redact historical Business message bodies while preserving CRM metadata and facts."""
    if not owner_uid:
        return 0
    db = get_sync_db()
    owner = db.tg_accounts.find_one({"uid": int(owner_uid)}) or {}
    connections = {
        str(value)
        for value in [owner.get("business_conn_id"), *(owner.get("conn_history") or [])]
        if value
    }
    redacted = 0
    for row in list(db.chat_logs.find({"is_business": True})):
        row_owner = int(row.get("owner_uid") or 0)
        row_conn = str(row.get("business_conn_id") or "")
        if row_owner != int(owner_uid) and row_conn not in connections:
            continue
        if not row.get("text"):
            continue
        db.chat_logs.update_one(
            {"_id": row["_id"], "is_business": True},
            {"$set": {"text": "", "text_redacted": True}},
        )
        redacted += 1
    for crm in list(db.business_crm.find({"owner_uid": int(owner_uid)})):
        if crm.get("last_message"):
            db.business_crm.update_one(
                {"key": crm["key"], "owner_uid": int(owner_uid)},
                {"$set": {"last_message": ""}},
            )
            redacted += 1
    return redacted


def sync_get_client_business_facts(owner_uid: int, chat_id: int) -> list[str]:
    return sync_list_client_business_facts(owner_uid, chat_id)


def sync_list_business_crm(owner_uid: int, limit: int = 15) -> list[dict]:
    if not owner_uid:
        return []
    try:
        rows = [
            {
                "chat_id": int(r.get("chat_id") or 0),
                "partner_name": r.get("partner_name", "User"),
                "partner_username": r.get("partner_username", ""),
                "topics": r.get("topics") or [],
                "business_facts": r.get("business_facts") or [],
                "last_message": "",
                "msg_count": int(r.get("msg_count") or 0),
                "last_ts": r.get("last_ts", ""),
                "business_conn_id": r.get("business_conn_id", ""),
            }
            for r in list(get_sync_db().business_crm.find({"owner_uid": int(owner_uid)}))
        ]
        rows.sort(key=lambda x: x.get("last_ts", ""), reverse=True)
        return rows[:limit]
    except Exception:
        return []


def sync_has_business_client(owner_uid: int, chat_id: int) -> bool:
    if not owner_uid or not chat_id:
        return False
    return bool(
        get_sync_db().business_crm.find_one({
            "owner_uid": int(owner_uid),
            "chat_id": int(chat_id),
        })
    )


def sync_get_business_client(owner_uid: int, chat_id: int) -> dict | None:
    if not owner_uid or not chat_id:
        return None
    return get_sync_db().business_crm.find_one({
        "owner_uid": int(owner_uid),
        "chat_id": int(chat_id),
    })


def sync_get_recent_chat_context(chat_id: int, thread_id: int = 0, limit: int = 24, is_business: bool | None = None) -> list[dict]:
    try:
        db = get_sync_db()
        q: dict = {"chat_id": int(chat_id), "thread_id": int(thread_id or 0)}
        if is_business is not None:
            q["is_business"] = bool(is_business)
        rows = list(db.chat_logs.find(q).sort("ts", 1))
        result = rows[-limit:]
        for row in result:
            if row.get("is_business"):
                row["text"] = ""
                row["text_redacted"] = True
        return result
    except Exception:
        return []


def _norm_contact_text(s: str) -> str:
    import unicodedata
    txt = unicodedata.normalize("NFKD", s or "")
    # Map common decorative letters in Telegram display names
    for src, dst in (("ꫀ", "e"), ("ꪜ", "v"), ("ꪊ", "u"), ("ᴀ", "a"), ("ᴋ", "k"), ("ʜ", "h"), ("ᴜ", "u"), ("𝛅", "s"), ("𝚰", "i")):
        txt = txt.replace(src, dst)
    return "".join(ch for ch in txt if not unicodedata.combining(ch)).lower()


def _contact_matches(needle: str, candidate: str) -> bool:
    if not needle or not candidate:
        return False
    norm = _norm_contact_text(candidate)
    compact = re.sub(r"[^a-z0-9]+", "", norm)
    n_compact = re.sub(r"[^a-z0-9]+", "", needle)
    return needle in norm or (bool(n_compact) and n_compact in compact)


def sync_lookup_uid_by_username(username: str) -> int:
    """Resolve numeric Telegram UID for a username from known accounts/users in DB."""
    uname = (username or "").strip().lstrip("@").lower()
    if not uname:
        return 0
    try:
        db = get_sync_db()
        for acc in list(db.tg_accounts.find({})):
            if str(acc.get("username") or "").strip().lstrip("@").lower() == uname:
                if acc.get("uid"):
                    return int(acc["uid"])
        for udoc in list(db.users.find({})):
            if str(udoc.get("username") or "").strip().lstrip("@").lower() == uname:
                if udoc.get("uid"):
                    return int(udoc["uid"])
        for crm in list(db.business_crm.find({})):
            crm_uname = str(crm.get("partner_username") or "").strip().lstrip("@").lower()
            if crm_uname == uname:
                if crm.get("chat_id"):
                    return int(crm["chat_id"])
    except Exception:
        pass
    return 0


def sync_list_account_pms(owner_uid: int = 0, limit: int = 20) -> dict:
    """Return exact count & list of connected Business DMs, CRM topics, and tracked PM chats for an account."""
    db = get_sync_db()
    owner_conn = ""
    known_conns: set[str] = set()
    if owner_uid:
        own_acc = db.tg_accounts.find_one({"uid": int(owner_uid)}) or {}
        owner_conn = own_acc.get("business_conn_id", "") or ""
        if owner_conn:
            known_conns.add(owner_conn)
        for hc in (own_acc.get("conn_history") or []):
            if hc:
                known_conns.add(str(hc))

    biz_owner_map: dict[str, int] = {}
    for acc in list(db.tg_accounts.find({})):
        a_uid = int(acc.get("uid") or 0)
        if not a_uid:
            continue
        bc = str(acc.get("business_conn_id") or "")
        if bc:
            biz_owner_map[bc] = a_uid
        for hc in (acc.get("conn_history") or []):
            if hc:
                biz_owner_map[str(hc)] = a_uid

    biz_chats: dict[int, dict] = {}
    pm_chats: dict[int, dict] = {}

    for row in list(db.chat_logs.find({})):
        cid = int(row.get("chat_id") or 0)
        if not cid or cid < 0:
            continue
        is_biz = bool(row.get("is_business"))
        row_conn = str(row.get("business_conn_id") or "")
        row_owner = int(row.get("owner_uid") or 0)
        sender = str(row.get("sender") or "User").strip()
        chat_title = str(row.get("chat_title") or "").strip()
        role = str(row.get("role") or "user")
        txt = "" if is_biz else str(row.get("text") or "")[:90]
        ts = str(row.get("ts") or "")
        row_uid = int(row.get("uid") or cid)

        if is_biz:
            if owner_uid and cid == int(owner_uid):
                continue
            belongs = False
            if not owner_uid:
                belongs = True
            elif row_owner:
                belongs = (row_owner == int(owner_uid))
            elif row_conn:
                if row_conn in known_conns:
                    belongs = True
                elif row_conn in biz_owner_map:
                    belongs = (biz_owner_map[row_conn] == int(owner_uid))
            if not belongs:
                continue

            entry = biz_chats.get(cid)
            partner_sender = sender if (role == "user" and sender != "Kizora AI" and row_uid != int(owner_uid or 0)) else ""
            best_name = chat_title or partner_sender or (entry["name"] if entry and entry["name"] not in ("User", "") else "") or sender or f"Chat {cid}"
            last_user_txt = (txt if role == "user" else (entry.get("last_user_text", "") if entry else ""))
            biz_chats[cid] = {
                "chat_id": cid,
                "uid": row_uid if (role == "user" and row_uid != int(owner_uid or 0)) else (entry["uid"] if entry else cid),
                "name": best_name,
                "is_business": True,
                "business_conn_id": owner_conn or row_conn,
                "last_text": txt,
                "last_user_text": last_user_txt,
                "last_ts": ts,
                "message_count": (entry["message_count"] + 1) if entry else 1,
            }
        elif not owner_uid and role == "user":
            entry = pm_chats.get(cid)
            pm_chats[cid] = {
                "chat_id": cid,
                "uid": row_uid,
                "name": chat_title or sender,
                "is_business": False,
                "business_conn_id": "",
                "last_text": txt,
                "last_user_text": txt,
                "last_ts": ts,
                "message_count": (entry["message_count"] + 1) if entry else 1,
            }

    crm_rows = sync_list_business_crm(owner_uid, limit=25) if owner_uid else []
    crm_by_cid = {r["chat_id"]: r for r in crm_rows if r.get("chat_id")}
    for cid, cinfo in biz_chats.items():
        if cid in crm_by_cid:
            cinfo["topics"] = crm_by_cid[cid].get("topics") or []
            if crm_by_cid[cid].get("partner_name"):
                cinfo["name"] = crm_by_cid[cid]["partner_name"]

    biz_list = sorted(biz_chats.values(), key=lambda x: x.get("last_ts", ""), reverse=True)
    pm_list = sorted(pm_chats.values(), key=lambda x: x.get("last_ts", ""), reverse=True)
    combined = (biz_list + pm_list)[:limit]
    return {
        "business_connected": bool(owner_conn or biz_list),
        "total_business_pms": len(biz_list),
        "total_kizora_bot_pms": len(pm_list),
        "total_other_pms": len(pm_list),
        "total_tracked_pms": len(biz_list) + len(pm_list),
        "personal_inbox_available": False,
        "personal_inbox_count": None,
        "pm_definitions": {
            "business": "External DMs accessible through the connected Telegram Business connection.",
            "personal": "The owner's full Telegram account inbox; unavailable to the Bot API without an authorized MTProto session.",
            "kizora_bot": "Personal chats that users have started with the Kizora bot.",
        },
        "contacts": combined,
        "client_crm": crm_rows[:12],
        "limitation_note": (
            "Personal Telegram inbox is not connected, so its count is unavailable (not zero). These totals cover only Kizora-tracked Bot chats and Business DMs since connection."
        ),
    }


def sync_find_known_contacts(name_query: str, owner_uid: int = 0, limit: int = 6) -> list[dict]:
    """Find matching DM / Business PM / Bot PM contacts by display name or username (or list recent if empty)."""
    needle = _norm_contact_text(name_query).strip().lstrip("@")
    if not needle:
        return sync_list_account_pms(owner_uid=owner_uid, limit=limit).get("contacts", [])
    db = get_sync_db()
    by_chat: dict[tuple[int, bool], dict] = {}

    owner_conn = ""
    known_conns: set[str] = set()
    biz_owner_map: dict[str, int] = {}
    if owner_uid:
        own_acc = db.tg_accounts.find_one({"uid": int(owner_uid)}) or {}
        owner_conn = own_acc.get("business_conn_id", "") or ""
        if owner_conn:
            known_conns.add(owner_conn)
        for hc in (own_acc.get("conn_history") or []):
            if hc:
                known_conns.add(str(hc))
        for acc in list(db.tg_accounts.find({})):
            a_uid = int(acc.get("uid") or 0)
            if not a_uid:
                continue
            bc = str(acc.get("business_conn_id") or "")
            if bc:
                biz_owner_map[bc] = a_uid
            for hc in (acc.get("conn_history") or []):
                if hc:
                    biz_owner_map[str(hc)] = a_uid

    for row in list(db.chat_logs.find({"role": "user"})):
        cid = int(row.get("chat_id") or 0)
        if not cid or cid < 0:
            continue
        is_biz = bool(row.get("is_business"))
        row_conn = str(row.get("business_conn_id") or "")
        row_owner = int(row.get("owner_uid") or 0)
        if owner_uid:
            if is_biz:
                belongs = (row_owner == int(owner_uid)) if row_owner else (row_conn in known_conns or biz_owner_map.get(row_conn) == int(owner_uid))
                if not belongs:
                    continue
            elif cid != int(owner_uid):
                continue
        sender = str(row.get("chat_title") or row.get("sender") or "").strip()
        if not _contact_matches(needle, sender):
            continue
        key = (cid, is_biz)
        conn_id = owner_conn or row_conn if is_biz else ""
        by_chat[key] = {
            "chat_id": cid,
            "uid": int(row.get("uid") or cid),
            "name": sender,
            "is_business": is_biz,
            "business_conn_id": conn_id,
            "last_text": "" if is_biz else str(row.get("text") or "")[:60],
        }

    if owner_uid:
        for crm in sync_list_business_crm(owner_uid, limit=30):
            cname = f"{crm.get('partner_name', '')} @{crm.get('partner_username', '')}".strip()
            if _contact_matches(needle, cname):
                cid = int(crm.get("chat_id") or 0)
                if cid and (cid, True) not in by_chat:
                    by_chat[(cid, True)] = {
                        "chat_id": cid,
                        "uid": cid,
                        "name": crm.get("partner_name") or f"User {cid}",
                        "username": crm.get("partner_username") or "",
                        "is_business": True,
                        "business_conn_id": owner_conn or crm.get("business_conn_id", ""),
                        "last_text": "",
                    }

    for acc in list(db.tg_accounts.find({})):
        uname = str(acc.get("username") or "").strip()
        fname = str(acc.get("first_name") or "").strip()
        label = f"{fname} (@{uname})".strip() if uname else fname
        if _contact_matches(needle, label):
            uid_v = int(acc.get("uid") or 0)
            if uid_v and (uid_v, False) not in by_chat:
                by_chat[(uid_v, False)] = {
                    "chat_id": uid_v,
                    "uid": uid_v,
                    "name": label,
                    "username": uname,
                    "is_business": False,
                    "business_conn_id": "",
                    "last_text": "Telegram account",
                }

    for udoc in list(db.users.find({})):
        uid_v = int(udoc.get("uid") or 0)
        if not uid_v:
            continue
        uname = str(udoc.get("username") or "").strip()
        fname = str(udoc.get("first_name") or "").strip()
        label = f"{fname} (@{uname})".strip() if uname else (fname or f"User {uid_v}")
        if (str(uid_v) == needle or _contact_matches(needle, label)) and (uid_v, False) not in by_chat:
            by_chat[(uid_v, False)] = {
                "chat_id": uid_v,
                "uid": uid_v,
                "name": label,
                "username": uname,
                "is_business": False,
                "business_conn_id": "",
                "last_text": "Telegram PM",
            }

    results = sorted(by_chat.values(), key=lambda x: (not x["is_business"], x["name"].lower()))
    return results[:limit]


def sync_save_action_token(uid: int, payload: dict) -> str:
    """Persist a short callback token for serverless interactive buttons."""
    import uuid
    tok = "kact_" + uuid.uuid4().hex[:10]
    get_sync_db().pending_actions.update_one(
        {"uid": int(uid), "action": tok},
        {"$set": {"uid": int(uid), "action": tok, "data": payload, "ts": datetime.now(timezone.utc)}},
        upsert=True,
    )
    return tok


def sync_get_action_token(tok: str) -> dict | None:
    if not tok:
        return None
    doc = get_sync_db().pending_actions.find_one({"action": str(tok)})
    if not doc:
        return None
    out = dict(doc.get("data") or {})
    out["_uid"] = doc.get("uid")
    return out


_FEATURE_GAP_CAPABILITIES = {
    "generate_image",
    "generate_video",
    "fetch_webpage",
    "web_search",
    "market_analysis",
    "inspect_telegram_profile",
    "unsupported_tool",
}
_FEATURE_GAP_REASON_CODES = {
    "provider_not_configured",
    "provider_unavailable",
    "timeout",
    "tool_failed",
    "unsupported_tool",
}


def sync_claim_feature_gap_alert(owner_uid: int, capability: str, reason_code: str) -> bool:
    if (
        not owner_uid
        or capability not in _FEATURE_GAP_CAPABILITIES
        or reason_code not in _FEATURE_GAP_REASON_CODES
    ):
        return False
    from pymongo.errors import DuplicateKeyError
    db = get_sync_db()
    collection = db.feature_gap_alerts
    now = datetime.now(timezone.utc).isoformat()
    if hasattr(collection, "claim_feature_gap"):
        return bool(collection.claim_feature_gap(int(owner_uid), capability, reason_code, now))
    collection.create_index([("owner_uid", 1), ("capability", 1)], unique=True)
    existing = collection.find_one({"owner_uid": int(owner_uid), "capability": capability})
    if existing and existing.get("status") == "open":
        return False
    try:
        collection.update_one(
            {
                "owner_uid": int(owner_uid),
                "capability": capability,
                "status": {"$ne": "open"},
            },
            {
                "$set": {
                    "owner_uid": int(owner_uid),
                    "capability": capability,
                    "reason_code": reason_code,
                    "status": "open",
                    "delivery_state": "pending",
                    "updated_at": now,
                },
                "$setOnInsert": {"created_at": now},
            },
            upsert=True,
        )
    except DuplicateKeyError:
        return False
    claimed = collection.find_one({"owner_uid": int(owner_uid), "capability": capability}) or {}
    return claimed.get("status") == "open" and claimed.get("delivery_state") == "pending"


def sync_mark_feature_gap_delivery(owner_uid: int, capability: str, delivered: bool) -> bool:
    status = "open" if delivered else "failed"
    db = get_sync_db()
    db.feature_gap_alerts.update_one(
        {"owner_uid": int(owner_uid), "capability": capability, "status": "open"},
        {"$set": {"status": status, "delivery_state": "delivered" if delivered else "failed"}},
    )
    row = db.feature_gap_alerts.find_one({"owner_uid": int(owner_uid), "capability": capability}) or {}
    return row.get("status") == status


def sync_ack_feature_gap_alert(owner_uid: int, capability: str) -> bool:
    db = get_sync_db()
    row = db.feature_gap_alerts.find_one({"owner_uid": int(owner_uid), "capability": capability}) or {}
    if row.get("status") != "open" or row.get("delivery_state") != "delivered":
        return False
    db.feature_gap_alerts.update_one(
        {"owner_uid": int(owner_uid), "capability": capability, "status": "open"},
        {
            "$set": {
                "status": "acknowledged",
                "acknowledged_at": datetime.now(timezone.utc).isoformat(),
            }
        },
    )
    updated = db.feature_gap_alerts.find_one({"owner_uid": int(owner_uid), "capability": capability}) or {}
    return updated.get("status") == "acknowledged"


def sync_save_topic_meta(chat_id: int, thread_id: int, name: str, tag: str = "", icon_key: str = "sparkle"):
    if not chat_id or not thread_id:
        return
    get_sync_db().config.update_one(
        {"key": f"topic:{int(chat_id)}:{int(thread_id)}"},
        {"$set": {
            "key": f"topic:{int(chat_id)}:{int(thread_id)}",
            "chat_id": int(chat_id),
            "thread_id": int(thread_id),
            "name": name[:128],
            "tag": (tag or "")[:32],
            "icon_key": icon_key or "sparkle",
            "updated": datetime.now(timezone.utc).isoformat(),
        }},
        upsert=True,
    )


def sync_list_topics_meta(chat_id: int) -> list[dict]:
    rows = list(get_sync_db().config.find({"chat_id": int(chat_id)}))
    out = []
    for r in rows:
        if str(r.get("key", "")).startswith("topic:"):
            out.append({
                "thread_id": r.get("thread_id"),
                "name": r.get("name", ""),
                "tag": r.get("tag", ""),
                "icon_key": r.get("icon_key", "sparkle"),
            })
    return out


def sync_save_skill(uid: int, name: str, description: str, instructions: str, scope: str = "user") -> dict:
    db = get_sync_db()
    slug = re.sub(r"[^a-z0-9_-]+", "_", (name or "").strip().lower()).strip("_") or "custom_skill"
    doc = {
        "uid": int(uid),
        "name": slug,
        "description": (description or slug)[:200],
        "instructions": (instructions or "")[:2500],
        "scope": scope,
        "updated": datetime.now(timezone.utc).isoformat(),
    }
    db.skills.update_one({"uid": int(uid), "name": slug}, {"$set": doc}, upsert=True)
    return doc


def sync_list_skills(uid: int = None) -> list[dict]:
    db = get_sync_db()
    q = {"uid": int(uid)} if uid is not None else {}
    return list(db.skills.find(q).limit(50))


def sync_delete_skill(uid: int, name: str) -> bool:
    db = get_sync_db()
    slug = re.sub(r"[^a-z0-9_-]+", "_", (name or "").strip().lower()).strip("_")
    res = db.skills.delete_one({"uid": int(uid), "name": slug})
    return getattr(res, "deleted_count", 0) > 0


_LOCAL_UPDATES_LOCK = None
_LOCAL_SEEN_UPDATES: set[int] = set()


def sync_claim_webhook_update(update_id: int) -> bool:
    """Atomically claim a Telegram webhook update_id across workers so retries never spawn duplicate AI runs."""
    global _LOCAL_UPDATES_LOCK
    if not update_id:
        return True
    uid_int = int(update_id)
    if _LOCAL_UPDATES_LOCK is None:
        import threading
        _LOCAL_UPDATES_LOCK = threading.Lock()

    with _LOCAL_UPDATES_LOCK:
        if uid_int in _LOCAL_SEEN_UPDATES:
            return False
        if len(_LOCAL_SEEN_UPDATES) > 2000:
            _LOCAL_SEEN_UPDATES.clear()
        _LOCAL_SEEN_UPDATES.add(uid_int)

    try:
        db = get_sync_db()
        col = db.webhook_updates
        pg_db = getattr(col, "_db", None)
        if pg_db is not None and hasattr(pg_db, "_run_sql"):
            doc_json = json.dumps({"update_id": uid_int, "ts": datetime.now(timezone.utc).isoformat()})
            def _claim(conn):
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO kizora_docs (collection, doc_id, doc)
                        VALUES ('webhook_updates', %s, %s::jsonb)
                        ON CONFLICT (collection, doc_id) DO NOTHING
                        RETURNING doc_id
                        """,
                        (str(uid_int), doc_json),
                    )
                    return cur.fetchone() is not None
            return bool(pg_db._run_sql(_claim))

        existing = col.find_one({"update_id": uid_int})
        if existing:
            return False
        col.insert_one({"update_id": uid_int, "ts": datetime.now(timezone.utc).isoformat()})
        return True
    except Exception:
        return True


def sync_was_recent_bot_message(chat_id: int, quoted_text: str, is_business: bool | None = None, limit: int = 30) -> bool:
    """Return True if quoted_text matches a recent Kizora AI assistant message in chat_logs."""
    clean_q = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", quoted_text or "")).strip().lower()
    if len(clean_q) < 4 or not chat_id:
        return False
    probe = clean_q[:60]
    try:
        rows = sync_get_recent_chat_context(int(chat_id), thread_id=0, limit=limit, is_business=is_business)
        for row in reversed(rows):
            if row.get("role") != "assistant":
                continue
            cand = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", str(row.get("text") or ""))).strip().lower()
            if cand and (probe in cand or cand[:60] in clean_q):
                return True
    except Exception:
        pass
    return False
