"""Reminders, recurring daily briefings, and scheduled channel/group posts."""

import re
from datetime import datetime, timedelta, timezone
from apscheduler.schedulers.background import BackgroundScheduler

from models.db import (
    sync_create_reminder,
    sync_delete_reminder,
    sync_get_due_reminders,
    sync_list_reminders,
    sync_mark_reminder_done,
)
from services.tg_ui import pe, send_rich


def parse_when_expression(when_str: str, now: datetime = None) -> tuple[datetime, str]:
    """Parse human time expressions into (run_at_utc, cron_expr)."""
    now = now or datetime.now(timezone.utc)
    raw = (when_str or "").strip().lower()

    # Daily recurring: "daily 08:30" or "every day 20:00"
    m_daily = re.search(r"(?:daily|every\s+day)\s+(\d{1,2}):(\d{2})", raw)
    if m_daily:
        hh, mm = int(m_daily.group(1)) % 24, int(m_daily.group(2)) % 60
        candidate = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if candidate <= now:
            candidate += timedelta(days=1)
        return candidate, f"daily {hh:02d}:{mm:02d}"

    # Relative: "in 10m", "10 min", "2 hours", "30s", "1d"
    m_rel = re.search(r"(?:in\s+)?(\d+)\s*(s|sec|secs|second|seconds|m|min|mins|minute|minutes|h|hr|hrs|hour|hours|d|day|days)\b", raw)
    if m_rel:
        qty = int(m_rel.group(1))
        unit = m_rel.group(2)[0]
        delta = {
            "s": timedelta(seconds=qty),
            "m": timedelta(minutes=qty),
            "h": timedelta(hours=qty),
            "d": timedelta(days=qty),
        }[unit]
        return now + delta, ""

    # "tomorrow HH:MM"
    m_tom = re.search(r"tomorrow\s+(\d{1,2}):(\d{2})", raw)
    if m_tom:
        hh, mm = int(m_tom.group(1)) % 24, int(m_tom.group(2)) % 60
        return (now + timedelta(days=1)).replace(hour=hh, minute=mm, second=0, microsecond=0), ""

    # "today HH:MM" or bare "HH:MM"
    m_hhmm = re.search(r"\b(\d{1,2}):(\d{2})\b", raw)
    if m_hhmm:
        hh, mm = int(m_hhmm.group(1)) % 24, int(m_hhmm.group(2)) % 60
        candidate = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if candidate <= now:
            candidate += timedelta(days=1)
        return candidate, ""

    # ISO timestamp fallback
    try:
        dt = datetime.fromisoformat(raw.replace("z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt, ""
    except Exception:
        pass

    return now + timedelta(minutes=10), ""


def schedule_from_text(
    uid: int,
    chat_id: int,
    when_str: str,
    task: str,
    kind: str = "reminder",
    target_chat: str = "",
) -> dict:
    run_dt, cron_expr = parse_when_expression(when_str)
    run_iso = run_dt.astimezone(timezone.utc).isoformat()
    rid = sync_create_reminder(
        uid=uid,
        chat_id=chat_id,
        text=task.strip(),
        run_at_iso=run_iso,
        kind=kind,
        cron_expr=cron_expr,
        target_chat=target_chat,
    )
    return {
        "status": "scheduled",
        "id": rid,
        "run_at": run_iso,
        "recurring": cron_expr or "once",
        "task": task.strip(),
    }


def list_user_schedules(uid: int) -> list[dict]:
    return sync_list_reminders(uid)


def cancel_user_schedule(uid: int, schedule_id: str) -> bool:
    return sync_delete_reminder(uid, schedule_id)


class MiraScheduler:
    def __init__(self):
        self._scheduler = BackgroundScheduler(timezone="UTC")
        self._bot = None
        self._started = False

    def start(self, bot):
        self._bot = bot
        if self._started:
            return
        self._scheduler.add_job(self._tick, "interval", seconds=20, id="mira_due_tick", replace_existing=True)
        self._scheduler.start()
        self._started = True
        print("[+] Mira Scheduler started (reminders, briefings, scheduled posts).")

    def stop(self):
        if self._started:
            self._scheduler.shutdown(wait=False)
            self._started = False

    def run_due_once(self, bot) -> int:
        self._bot = bot
        return self._tick()

    def _tick(self) -> int:
        if not self._bot:
            return 0
        now = datetime.now(timezone.utc)
        due = sync_get_due_reminders(now.isoformat())
        processed = 0
        for item in due:
            rid = item["id"]
            uid = int(item["uid"])
            chat_id = int(item["chat_id"])
            kind = item.get("kind", "reminder")
            text = item.get("text", "")
            cron = item.get("cron_expr", "")
            target_chat = item.get("target_chat", "")

            try:
                if kind == "briefing":
                    from services.ai_router import run_agent_turn
                    res = run_agent_turn(
                        f"Generate a crisp daily briefing for the user covering: {text or 'priorities, reminders, and focus areas'}.",
                        uid=uid,
                        model_key="auto:fast",
                        enable_tools=False,
                    )
                    msg_html = f"{pe('sparkle')} <h3>Daily Kizora Briefing</h3>\n\n{res.get('response', text)}"
                    send_rich(self._bot, chat_id, msg_html)

                elif kind == "scheduled_post" and target_chat:
                    from services.userbot_bridge import send_as_user
                    sent = send_as_user(uid, target_chat, text)
                    if sent.get("status") != "success":
                        dest = int(target_chat) if str(target_chat).lstrip("-").isdigit() else target_chat
                        send_rich(self._bot, dest, text)
                    send_rich(self._bot, chat_id, f"{pe('check')} <b>Scheduled post published</b> to <code>{target_chat}</code>")

                else:
                    msg_html = f"{pe('bell')} <h3>Kizora Reminder</h3>\n\n<p>{text}</p>"
                    send_rich(self._bot, chat_id, msg_html)
                processed += 1
            except Exception as e:
                print(f"[scheduler] Delivery error for {rid}: {e}")

            if cron.startswith("daily "):
                next_dt = now + timedelta(days=1)
                sync_mark_reminder_done(rid, next_run_iso=next_dt.isoformat())
            else:
                sync_mark_reminder_done(rid)
        return processed


mira_scheduler = MiraScheduler()
