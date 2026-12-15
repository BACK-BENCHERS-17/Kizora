"""
╔══════════════════════════╗
                   ᴋɪᴢᴏʀᴀ
╚══════════════════════════╝

     Config File (Vercel Serverless Fast-Boot + Env + BatBin)

  Read @licence File  Adm @README.md

  Dev: https://t.me/xD3VS
  Updates: https://t.me/BotXCore
  Support: https://t.me/BotXCore
  Donate: https://t.me/BotXCore
"""

import os
import threading
import requests

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass


def _env_int(name: str, default: int = 0) -> int:
    val = os.getenv(name, "").strip()
    if not val:
        return default
    try:
        return int(val)
    except ValueError:
        return default


def _env_bool(name: str, default: bool = False) -> bool:
    val = os.getenv(name, "").strip().lower()
    if not val:
        return default
    return val in ("1", "true", "yes", "on")


def _env_int_list(name: str, default: list[int]) -> list[int]:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    out = []
    for part in raw.split(","):
        part = part.strip()
        if part:
            try:
                out.append(int(part))
            except ValueError:
                pass
    return out or default


BATBIN_API_URL = "https://batbin.me/api/paste/{paste_id}"

# Platform Detection
IS_VERCEL = bool(os.getenv("VERCEL") or os.getenv("VERCEL_ENV"))

# Bot & Database
BOT_TOKEN      = os.getenv("BOT_TOKEN", "8685695637:AAGBorrKEnfBAmM_JoiC-mqMpmgQ0slvs1o")
API_SECRET     = os.getenv("API_SECRET", "Kizora")
CRON_SECRET    = os.getenv("CRON_SECRET", "")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "")
OWNER_IDS      = (8063392786, 8867554878)
ADMIN_IDS      = list(dict.fromkeys(_env_int_list("ADMIN_IDS", list(OWNER_IDS)) + list(OWNER_IDS)))

MONGO_URI = os.getenv("MONGO_URI", "mongodb+srv://bb:bb@cluster0.wzkrfkh.mongodb.net/appName=Cluster0")
MONGO_DB  = os.getenv("MONGO_DB", "kizora_db")
DATABASE_URL = (
    os.getenv("DATABASE_URL")
    or os.getenv("POSTGRES_URL")
    or os.getenv("POSTGRES_URL_NON_POOLING")
    or os.getenv("NEON_DATABASE_URL")
    or ""
).strip()

# Internal & Public URLs
API_BASE = os.getenv("API_BASE", "http://localhost:8000")
_vercel_url = os.getenv("VERCEL_PROJECT_PRODUCTION_URL") or os.getenv("VERCEL_URL") or ""
PUBLIC_BASE_URL = os.getenv(
    "PUBLIC_BASE_URL",
    f"https://{_vercel_url}" if _vercel_url else API_BASE,
).rstrip("/")
WEBAPP_URL = ""

# Optional OAuth App Credentials (for 1-click OAuth redirect; fallback HTTPS connect page always works)
GITHUB_CLIENT_ID     = os.getenv("GITHUB_CLIENT_ID", "")
GITHUB_CLIENT_SECRET = os.getenv("GITHUB_CLIENT_SECRET", "")
GOOGLE_CLIENT_ID     = os.getenv("GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "")
NOTION_CLIENT_ID     = os.getenv("NOTION_CLIENT_ID", "")
NOTION_CLIENT_SECRET = os.getenv("NOTION_CLIENT_SECRET", "")

# Downloader API
DL_API_BASE = os.getenv("DL_API_BASE", "https://aio.isdev.eu.cc")
DL_API_KEY  = os.getenv("DL_API_KEY", "")

# Free Multi-Model AI Config
GROQ_MODEL         = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
OPENROUTER_MODEL   = os.getenv("OPENROUTER_MODEL", "meta-llama/llama-3.3-70b-instruct:free")
FREELLMAPI_URL     = os.getenv("FREELLMAPI_URL", "" if IS_VERCEL else "http://127.0.0.1:31415")
OLLAMA_URL         = os.getenv("OLLAMA_URL", "" if IS_VERCEL else "http://127.0.0.1:11434")
HF_TOKEN           = os.getenv("HF_TOKEN", "")
POLLINATIONS_TEXT  = os.getenv("POLLINATIONS_TEXT_URL", "https://text.pollinations.ai/openai")
POLLINATIONS_IMAGE = os.getenv("POLLINATIONS_IMAGE_URL", "https://image.pollinations.ai/prompt")
START_SELENIUM_ON_BOOT = _env_bool("START_SELENIUM_ON_BOOT", False)

# Telegram MTProto Userbot
TG_API_ID      = _env_int("TG_API_ID", 0)
TG_API_HASH    = os.getenv("TG_API_HASH", "")
ENCRYPTION_KEY = os.getenv("ENCRYPTION_KEY", "")
CLIENT_MEMORY_HARD_MAX_FACTS = 25
CLIENT_MEMORY_MAX_FACTS = _env_int("KIZORA_CLIENT_MEMORY_MAX_FACTS", CLIENT_MEMORY_HARD_MAX_FACTS)
if not 1 <= CLIENT_MEMORY_MAX_FACTS <= CLIENT_MEMORY_HARD_MAX_FACTS:
    raise RuntimeError("KIZORA_CLIENT_MEMORY_MAX_FACTS must be between 1 and 25.")

# TON Blockchain
TON_NETWORK = os.getenv("TON_NETWORK", "testnet")
TON_API_KEY = os.getenv("TON_API_KEY", "")

# Groq Key Loader (non-blocking at import for ultra-fast cold start)
BATBIN_URL = os.getenv("BATBIN_URL", "https://batbin.me/desegregated")
_keys_lock = threading.Lock()
_keys_loaded = False

env_keys = os.getenv("GROQ_API_KEYS", "").strip()
GROQ_API_KEYS: list[str] = [k.strip() for k in env_keys.split(",") if k.strip()] if env_keys else []
if GROQ_API_KEYS:
    _keys_loaded = True


def get_groq_keys() -> list[str]:
    """Return Groq API keys, lazily loading from BatBin once if not set in env."""
    global _keys_loaded, GROQ_API_KEYS
    if _keys_loaded:
        return GROQ_API_KEYS
    with _keys_lock:
        if _keys_loaded:
            return GROQ_API_KEYS
        _keys_loaded = True
        url = BATBIN_URL.strip()
        if not url:
            return GROQ_API_KEYS
        paste_id = url.rstrip("/").split("/")[-1]
        content = None
        try:
            r = requests.get(BATBIN_API_URL.format(paste_id=paste_id), timeout=3)
            if r.status_code == 200:
                data = r.json()
                content = (
                    data.get("content")
                    or (data.get("paste") or {}).get("content")
                    or (data.get("data") or {}).get("content")
                )
        except Exception:
            pass
        if not content:
            try:
                r2 = requests.get(f"https://batbin.me/raw/{paste_id}", timeout=3)
                if r2.status_code == 200:
                    content = r2.text
            except Exception:
                pass
        if content:
            GROQ_API_KEYS = [
                line.strip()
                for line in content.splitlines()
                if line.strip() and not line.strip().startswith("#")
            ]
        return GROQ_API_KEYS
