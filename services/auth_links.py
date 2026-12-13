"""Signed one-click HTTPS Auth Links & OAuth2 handlers for external app connections."""

import base64
import hashlib
import hmac
import json
import time
import urllib.parse

import httpx

import config
from services.integrations import connect_app

_AUTH_HTTP = httpx.Client(timeout=15.0, follow_redirects=True)


def _signing_key() -> bytes:
    raw = (config.ENCRYPTION_KEY or config.API_SECRET or "kizora-auth-secret").encode("utf-8")
    return hashlib.sha256(b"kizora-auth-link:" + raw).digest()


def make_auth_token(uid: int, provider: str, ttl_seconds: int = 900) -> str:
    payload = {
        "uid": int(uid),
        "provider": provider.lower().strip(),
        "exp": int(time.time()) + ttl_seconds,
    }
    b64 = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8")).decode("ascii").rstrip("=")
    sig = hmac.new(_signing_key(), b64.encode("ascii"), hashlib.sha256).hexdigest()[:24]
    return f"{b64}.{sig}"


def verify_auth_token(token: str) -> dict | None:
    if not token or "." not in token:
        return None
    try:
        b64, sig = token.split(".", 1)
        expected = hmac.new(_signing_key(), b64.encode("ascii"), hashlib.sha256).hexdigest()[:24]
        if not hmac.compare_digest(sig, expected):
            return None
        pad = "=" * (-len(b64) % 4)
        data = json.loads(base64.urlsafe_b64decode(b64 + pad).decode("utf-8"))
        if int(data.get("exp", 0)) < int(time.time()):
            return None
        return data
    except Exception:
        return None


def build_auth_url(uid: int, provider: str, base_url: str = None) -> str:
    base = (base_url or config.PUBLIC_BASE_URL or "https://kizoraai.vercel.app").rstrip("/")
    tok = make_auth_token(uid, provider.lower())
    return f"{base}/auth/{provider.lower()}?t={urllib.parse.quote(tok)}"


def get_oauth_redirect_url(provider: str, token: str, base_url: str) -> str | None:
    """Return official OAuth authorize URL if client credentials are configured, else None."""
    provider = provider.lower()
    cb = f"{base_url.rstrip('/')}/auth/{provider}/callback"

    if provider == "github" and config.GITHUB_CLIENT_ID and config.GITHUB_CLIENT_SECRET:
        qs = urllib.parse.urlencode({
            "client_id": config.GITHUB_CLIENT_ID,
            "redirect_uri": cb,
            "scope": "repo read:user",
            "state": token,
        })
        return f"https://github.com/login/oauth/authorize?{qs}"

    if provider in ("google", "gmail", "calendar") and config.GOOGLE_CLIENT_ID and config.GOOGLE_CLIENT_SECRET:
        qs = urllib.parse.urlencode({
            "client_id": config.GOOGLE_CLIENT_ID,
            "redirect_uri": f"{base_url.rstrip('/')}/auth/google/callback",
            "response_type": "code",
            "scope": "https://www.googleapis.com/auth/gmail.readonly https://www.googleapis.com/auth/gmail.send https://www.googleapis.com/auth/calendar.readonly",
            "access_type": "offline",
            "prompt": "consent",
            "state": token,
        })
        return f"https://accounts.google.com/o/oauth2/v2/auth?{qs}"

    if provider == "notion" and config.NOTION_CLIENT_ID and config.NOTION_CLIENT_SECRET:
        qs = urllib.parse.urlencode({
            "client_id": config.NOTION_CLIENT_ID,
            "redirect_uri": cb,
            "response_type": "code",
            "owner": "user",
            "state": token,
        })
        return f"https://api.notion.com/v1/oauth/authorize?{qs}"

    return None


def exchange_oauth_code(provider: str, code: str, uid: int, base_url: str) -> dict:
    provider = provider.lower()
    cb = f"{base_url.rstrip('/')}/auth/{provider}/callback"

    if provider == "github":
        r = _AUTH_HTTP.post(
            "https://github.com/login/oauth/access_token",
            headers={"Accept": "application/json"},
            data={
                "client_id": config.GITHUB_CLIENT_ID,
                "client_secret": config.GITHUB_CLIENT_SECRET,
                "code": code,
                "redirect_uri": cb,
            },
        )
        tok = r.json().get("access_token")
        if not tok:
            return {"status": "error", "message": "GitHub OAuth failed"}
        return connect_app(uid, "github", {"token": tok}, label="GitHub OAuth")

    if provider in ("google", "gmail", "calendar"):
        r = _AUTH_HTTP.post(
            "https://oauth2.googleapis.com/token",
            data={
                "client_id": config.GOOGLE_CLIENT_ID,
                "client_secret": config.GOOGLE_CLIENT_SECRET,
                "code": code,
                "grant_type": "authorization_code",
                "redirect_uri": f"{base_url.rstrip('/')}/auth/google/callback",
            },
        )
        d = r.json()
        if not d.get("access_token"):
            return {"status": "error", "message": "Google OAuth failed"}
        creds = {
            "access_token": d.get("access_token", ""),
            "refresh_token": d.get("refresh_token", ""),
        }
        connect_app(uid, "gmail", creds, label="Google OAuth")
        return connect_app(uid, "calendar", creds, label="Google OAuth")

    if provider == "notion":
        basic = base64.b64encode(f"{config.NOTION_CLIENT_ID}:{config.NOTION_CLIENT_SECRET}".encode()).decode()
        r = _AUTH_HTTP.post(
            "https://api.notion.com/v1/oauth/token",
            headers={"Authorization": f"Basic {basic}", "Content-Type": "application/json"},
            json={"grant_type": "authorization_code", "code": code, "redirect_uri": cb},
        )
        tok = r.json().get("access_token")
        if not tok:
            return {"status": "error", "message": "Notion OAuth failed"}
        return connect_app(uid, "notion", {"token": tok}, label="Notion OAuth")

    return {"status": "error", "message": "Unsupported OAuth provider"}


def render_auth_page(provider: str, token: str, status_msg: str = "", error_msg: str = "") -> str:
    """Render a sleek iOS-style one-step HTTPS Auth Link page (never requires pasting secrets in Telegram chat)."""
    provider = provider.lower()
    titles = {
        "github": ("Connect GitHub", "Authorize Kizora AI to check repos, issues & PRs.", "https://github.com/settings/tokens/new?scopes=repo&description=Kizora%20AI", "Personal Access Token"),
        "google": ("Connect Google (Gmail & Calendar)", "Authorize Kizora AI for unread emails & upcoming calendar events.", "https://myaccount.google.com/apppasswords", "Gmail Address"),
        "gmail": ("Connect Gmail", "Authorize Kizora AI to read & send emails securely.", "https://myaccount.google.com/apppasswords", "Gmail Address"),
        "calendar": ("Connect Google Calendar", "Link your Google Calendar private iCal (.ics) feed.", "https://calendar.google.com/calendar/u/0/r/settings", "Private iCal (.ics) URL"),
        "notion": ("Connect Notion", "Authorize Kizora AI to search & create Notion pages.", "https://www.notion.so/profile/integrations", "Notion Integration Secret"),
        "webhook": ("Connect Webhook", "Connect n8n, Zapier, Make, or any custom webhook.", "", "Webhook HTTPS URL"),
    }
    title, desc, helper_url, field1_label = titles.get(provider, ("Connect App", "Authorize Kizora AI integration.", "", "Access Token / URL"))

    extra_field = ""
    if provider in ("google", "gmail"):
        extra_field = '<input name="secret2" type="password" placeholder="Google App Password (16 chars)" required />'
    elif provider == "notion":
        extra_field = '<input name="secret2" placeholder="Optional Default Database ID" />'

    helper_btn = f'<a class="link" href="{helper_url}" target="_blank">Get {field1_label} ↗</a>' if helper_url else ""
    alert_html = ""
    if status_msg:
        alert_html = f'<div class="ok">✅ {status_msg}<br/><small>You can return to Telegram now.</small></div>'
    elif error_msg:
        alert_html = f'<div class="err">⚠️ {error_msg}</div>'

    form_html = "" if status_msg else f"""
      {helper_btn}
      <form method="POST" action="/auth/{provider}">
        <input type="hidden" name="t" value="{token}" />
        <input name="secret1" placeholder="{field1_label}" required />
        {extra_field}
        <button type="submit">Authorize &amp; Connect</button>
      </form>
    """

    return f"""<!doctype html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} — Kizora AI</title>
<style>
*{{box-sizing:border-box;margin:0;padding:0;font-family:-apple-system,SF Pro Display,Inter,sans-serif}}
body{{background:#000;color:#f5f5f7;min-height:100vh;display:grid;place-items:center;padding:20px}}
.card{{width:100%;max-width:410px;background:rgba(28,28,30,.85);border:1px solid rgba(255,255,255,.12);border-radius:24px;padding:24px;box-shadow:0 24px 60px rgba(0,0,0,.6)}}
.orb{{width:44px;height:44px;border-radius:13px;background:linear-gradient(135deg,#0a84ff,#5e5ce6);display:grid;place-items:center;font-weight:800;font-size:20px;margin-bottom:14px}}
h1{{font-size:20px;font-weight:700;margin-bottom:6px;letter-spacing:-.3px}}
p{{font-size:13px;color:#98989f;line-height:1.45;margin-bottom:16px}}
.link{{display:inline-block;margin-bottom:14px;font-size:12px;color:#64d2ff;text-decoration:none;font-weight:600}}
input{{width:100%;padding:12px 13px;border-radius:12px;border:1px solid rgba(255,255,255,.14);background:#0c0c0e;color:#fff;font-size:13px;margin-bottom:10px;outline:none}}
input:focus{{border-color:#0a84ff}}
button{{width:100%;padding:12px;border:none;border-radius:13px;background:linear-gradient(135deg,#0a84ff,#5e5ce6);color:#fff;font-weight:700;font-size:14px;cursor:pointer}}
.ok{{padding:14px;border-radius:14px;background:rgba(48,209,88,.15);border:1px solid rgba(48,209,88,.4);color:#b7f7c9;font-size:13px;line-height:1.5}}
.err{{padding:12px;border-radius:12px;background:rgba(255,55,95,.15);border:1px solid rgba(255,55,95,.4);color:#ffd3dc;font-size:12px;margin-bottom:12px}}
</style></head><body><div class="card">
<div class="orb">K</div>
<h1>{title}</h1>
<p>{desc}</p>
{alert_html}
{form_html}
</div></body></html>"""
