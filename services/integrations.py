"""Free external app integrations: GitHub, Notion, Gmail (IMAP/SMTP), Google Calendar (ICS), Webhooks."""

import email
import imaplib
import json
import re
import smtplib
from datetime import datetime, timezone
from email.message import EmailMessage

import httpx

from models.db import (
    sync_delete_integration,
    sync_get_integration,
    sync_list_integrations,
    sync_save_integration,
)
from services.crypto_utils import decrypt_secret, encrypt_secret

SUPPORTED_PROVIDERS = ("github", "notion", "gmail", "calendar", "webhook")


def connect_app(uid: int, provider: str, credentials: dict, label: str = "") -> dict:
    provider = provider.strip().lower()
    if provider not in SUPPORTED_PROVIDERS:
        return {"status": "error", "message": f"Unsupported provider. Choose from: {', '.join(SUPPORTED_PROVIDERS)}"}
    enc = encrypt_secret(json.dumps(credentials))
    sync_save_integration(uid, provider, enc, label=label or provider.title())
    return {"status": "connected", "provider": provider, "label": label or provider.title()}


def disconnect_app(uid: int, provider: str) -> bool:
    return sync_delete_integration(uid, provider.lower())


def list_connected_apps(uid: int) -> list[dict]:
    connected = {x["provider"]: x for x in sync_list_integrations(uid)}
    out = []
    for p in SUPPORTED_PROVIDERS:
        info = connected.get(p, {})
        out.append({
            "provider": p,
            "connected": bool(info.get("connected")),
            "label": info.get("label", p.title()),
            "updated": info.get("updated", ""),
        })
    return out


def _get_creds(uid: int, provider: str) -> dict | None:
    doc = sync_get_integration(uid, provider.lower())
    if not doc or not doc.get("payload"):
        return None
    raw = decrypt_secret(doc["payload"])
    if not raw:
        return None
    try:
        return json.loads(raw)
    except Exception:
        return None


def _github_action(creds: dict, action: str, params: dict) -> dict:
    token = creds.get("token", "").strip()
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if action == "list_repos":
        r = httpx.get("https://api.github.com/user/repos?sort=updated&per_page=8", headers=headers, timeout=15)
        if r.status_code != 200:
            return {"error": f"GitHub API {r.status_code}: {r.text[:200]}"}
        return {"repos": [{"name": x["full_name"], "stars": x["stargazers_count"], "url": x["html_url"]} for x in r.json()]}

    if action == "list_issues":
        repo = params.get("repo", "")
        url = f"https://api.github.com/repos/{repo}/issues?per_page=8" if repo else "https://api.github.com/issues?per_page=8"
        r = httpx.get(url, headers=headers, timeout=15)
        if r.status_code != 200:
            return {"error": f"GitHub API {r.status_code}: {r.text[:200]}"}
        return {"issues": [{"number": x["number"], "title": x["title"], "state": x["state"], "url": x["html_url"]} for x in r.json()]}

    if action == "create_issue":
        repo = params.get("repo", "")
        title = params.get("title", "Issue from Kizora AI")
        body = params.get("body", "")
        if not repo:
            return {"error": "params.repo (owner/repo) is required"}
        r = httpx.post(f"https://api.github.com/repos/{repo}/issues", headers=headers, json={"title": title, "body": body}, timeout=15)
        if r.status_code not in (200, 201):
            return {"error": f"GitHub API {r.status_code}: {r.text[:200]}"}
        d = r.json()
        return {"created": True, "number": d["number"], "url": d["html_url"]}

    return {"error": f"Unknown GitHub action: {action}"}


def _notion_action(creds: dict, action: str, params: dict) -> dict:
    token = creds.get("token", "").strip()
    headers = {
        "Authorization": f"Bearer {token}",
        "Notion-Version": "2022-06-28",
        "Content-Type": "application/json",
    }
    if action == "search":
        q = params.get("query", "")
        r = httpx.post("https://api.notion.com/v1/search", headers=headers, json={"query": q, "page_size": 8}, timeout=15)
        if r.status_code != 200:
            return {"error": f"Notion API {r.status_code}: {r.text[:200]}"}
        pages = []
        for item in r.json().get("results", []):
            title = "Untitled"
            props = item.get("properties") or {}
            for v in props.values():
                if v.get("type") == "title" and v.get("title"):
                    title = "".join(t.get("plain_text", "") for t in v["title"])
                    break
            pages.append({"id": item.get("id"), "title": title, "url": item.get("url", "")})
        return {"pages": pages}

    if action == "create_page":
        parent_id = params.get("database_id") or creds.get("database_id", "")
        title = params.get("title", "Kizora Note")
        content = params.get("content", "")
        if not parent_id:
            return {"error": "Notion database_id is required"}
        payload = {
            "parent": {"database_id": parent_id},
            "properties": {"Name": {"title": [{"text": {"content": title}}]}},
            "children": [
                {"object": "block", "type": "paragraph", "paragraph": {"rich_text": [{"type": "text", "text": {"content": content[:1800]}}]}}
            ] if content else [],
        }
        r = httpx.post("https://api.notion.com/v1/pages", headers=headers, json=payload, timeout=15)
        if r.status_code not in (200, 201):
            return {"error": f"Notion API {r.status_code}: {r.text[:200]}"}
        return {"created": True, "url": r.json().get("url", "")}

    return {"error": f"Unknown Notion action: {action}"}


def _gmail_action(creds: dict, action: str, params: dict) -> dict:
    # Support Google OAuth access_token if connected via OAuth
    oauth_tok = creds.get("access_token", "").strip()
    if oauth_tok:
        headers = {"Authorization": f"Bearer {oauth_tok}"}
        if action == "unread":
            r = httpx.get("https://gmail.googleapis.com/gmail/v1/users/me/messages?q=is:unread&maxResults=5", headers=headers, timeout=10)
            if r.status_code == 200:
                msgs = r.json().get("messages", [])
                return {"unread_count": len(msgs), "message_ids": [m["id"] for m in msgs]}
            return {"error": f"Gmail OAuth {r.status_code} — re-authorize via /apps"}

    addr = creds.get("email", "").strip()
    app_pw = creds.get("app_password", "").strip()
    if not addr or not app_pw:
        return {"error": "Gmail not authorized. Tap Connect in /apps to authorize via Auth Link."}

    if action == "unread":
        mail = imaplib.IMAP4_SSL("imap.gmail.com")
        try:
            mail.login(addr, app_pw)
            mail.select("INBOX")
            _, data = mail.search(None, "UNSEEN")
            ids = (data[0] or b"").split()[-8:]
            items = []
            for eid in reversed(ids):
                _, msg_data = mail.fetch(eid, "(RFC822.HEADER)")
                raw = msg_data[0][1]
                msg = email.message_from_bytes(raw)
                items.append({
                    "from": msg.get("From", ""),
                    "subject": msg.get("Subject", "(no subject)"),
                    "date": msg.get("Date", ""),
                })
            return {"unread_count": len(ids), "emails": items}
        finally:
            try:
                mail.logout()
            except Exception:
                pass

    if action == "send_email":
        to = params.get("to", "")
        subject = params.get("subject", "Message from Kizora AI")
        body = params.get("body", "")
        if not to:
            return {"error": "Recipient 'to' is required."}
        em = EmailMessage()
        em["From"] = addr
        em["To"] = to
        em["Subject"] = subject
        em.set_content(body)
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
            smtp.login(addr, app_pw)
            smtp.send_message(em)
        return {"sent": True, "to": to, "subject": subject}

    return {"error": f"Unknown Gmail action: {action}"}


def _calendar_action(creds: dict, action: str, params: dict) -> dict:
    oauth_tok = creds.get("access_token", "").strip()
    if oauth_tok:
        now_iso = datetime.now(timezone.utc).isoformat()
        r = httpx.get(
            "https://www.googleapis.com/calendar/v3/calendars/primary/events",
            params={"timeMin": now_iso, "maxResults": 8, "singleEvents": "true", "orderBy": "startTime"},
            headers={"Authorization": f"Bearer {oauth_tok}"},
            timeout=10,
        )
        if r.status_code == 200:
            items = [
                {"summary": e.get("summary", "(No title)"), "start": (e.get("start") or {}).get("dateTime") or (e.get("start") or {}).get("date", "")}
                for e in r.json().get("items", [])
            ]
            return {"upcoming_events": items}
        return {"error": f"Google Calendar OAuth {r.status_code} — re-authorize via /apps"}

    ics_url = creds.get("ics_url", "").strip()
    if not ics_url:
        return {"error": "Calendar not connected. Tap Connect in /apps to authorize via Auth Link."}
    r = httpx.get(ics_url, timeout=15)
    if r.status_code != 200:
        return {"error": f"Could not fetch calendar feed ({r.status_code})"}
    events = []
    blocks = r.text.split("BEGIN:VEVENT")[1:]
    for blk in blocks:
        end_idx = blk.find("END:VEVENT")
        chunk = blk[:end_idx] if end_idx != -1 else blk
        summary_m = re.search(r"SUMMARY:(.*)", chunk)
        start_m = re.search(r"DTSTART[^:]*:(\S+)", chunk)
        if summary_m and start_m:
            events.append({
                "summary": summary_m.group(1).strip(),
                "start": start_m.group(1).strip(),
            })
    events.sort(key=lambda e: e["start"])
    today_prefix = datetime.now(timezone.utc).strftime("%Y%m%d")
    upcoming = [e for e in events if e["start"][:8] >= today_prefix][:10]
    return {"upcoming_events": upcoming or events[-8:]}


def _webhook_action(creds: dict, action: str, params: dict) -> dict:
    url = creds.get("url", "").strip()
    if not url:
        return {"error": "Webhook URL is required."}
    r = httpx.post(url, json={"action": action, "params": params}, timeout=15)
    return {"status_code": r.status_code, "response": r.text[:400]}


def execute_app_action(uid: int, provider: str, action: str, params: dict = None) -> dict:
    provider = provider.strip().lower()
    creds = _get_creds(uid, provider)
    if not creds:
        return {
            "error": f"{provider.title()} is not connected yet. Connect it in the Mini App -> Apps tab or via /apps."
        }
    params = params or {}
    if provider == "github":
        return _github_action(creds, action, params)
    if provider == "notion":
        return _notion_action(creds, action, params)
    if provider == "gmail":
        return _gmail_action(creds, action, params)
    if provider == "calendar":
        return _calendar_action(creds, action, params)
    if provider == "webhook":
        return _webhook_action(creds, action, params)
    return {"error": f"Unknown provider: {provider}"}
