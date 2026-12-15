"""Comprehensive unit and API tests for Kizora x Mira features."""

import hashlib
import hmac
import importlib
import json
import os
import sys
import urllib.parse
from datetime import datetime, timezone
from unittest.mock import patch

import pytest
from bson import ObjectId
from fastapi.testclient import TestClient

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import config
import models.db as db_mod


class _FakeInsertResult:
    def __init__(self, inserted_id):
        self.inserted_id = inserted_id


class _FakeDeleteResult:
    def __init__(self, count):
        self.deleted_count = count


class _FakeCursor(list):
    def sort(self, key, direction=1):
        field = key[0][0] if isinstance(key, list) else key
        d = key[0][1] if isinstance(key, list) else direction
        items = list(self)
        items.sort(key=lambda x: str(x.get(field, "")), reverse=(d < 0))
        return _FakeCursor(items)

    def limit(self, n):
        return _FakeCursor(self[:n])


class _FakeCollection:
    def __init__(self):
        self.docs = []

    def create_index(self, *args, **kwargs):
        return "fake_index"

    @staticmethod
    def _lookup(doc, key):
        value = doc
        for part in key.split("."):
            if isinstance(value, dict) and part in value:
                value = value[part]
            elif isinstance(value, list) and part.isdigit() and int(part) < len(value):
                value = value[int(part)]
            else:
                return False, None
        return True, value

    def _match(self, doc, query):
        for k, v in query.items():
            if isinstance(v, dict):
                present, val = self._lookup(doc, k)
                if "$lte" in v and not (val is not None and val <= v["$lte"]):
                    return False
                if "$ne" in v and (val == v["$ne"] or (isinstance(val, list) and v["$ne"] in val)):
                    return False
                if "$exists" in v and (present != bool(v["$exists"])):
                    return False
            elif doc.get(k) != v:
                return False
        return True

    def find_one(self, query=None, projection=None):
        query = query or {}
        for d in self.docs:
            if self._match(d, query):
                return dict(d)
        return None

    def find(self, query=None, projection=None, sort=None, limit=0):
        query = query or {}
        matched = [dict(d) for d in self.docs if self._match(d, query)]
        if sort:
            field, direction = sort[0]
            matched.sort(key=lambda x: str(x.get(field, "")), reverse=(direction < 0))
        if limit:
            matched = matched[:limit]
        return _FakeCursor(matched)

    def insert_one(self, doc):
        d = dict(doc)
        d.setdefault("_id", ObjectId())
        self.docs.append(d)
        return _FakeInsertResult(d["_id"])

    def insert_many(self, docs):
        for d in docs:
            self.insert_one(d)

    def update_one(self, query, update, upsert=False):
        target = None
        inserted = False
        for d in self.docs:
            if self._match(d, query):
                target = d
                break
        if target is None:
            if not upsert:
                return
            target = {
                "_id": ObjectId(),
                **{k: v for k, v in query.items() if not isinstance(v, dict) and "." not in k},
            }
            self.docs.append(target)
            inserted = True

        if inserted and "$setOnInsert" in update:
            target.update(update["$setOnInsert"])

        if "$set" in update:
            for k, v in update["$set"].items():
                target[k] = v
        if "$inc" in update:
            for k, v in update["$inc"].items():
                if "." in k:
                    top, sub = k.split(".", 1)
                    target.setdefault(top, {})
                    target[top][sub] = target[top].get(sub, 0) + v
                else:
                    target[k] = target.get(k, 0) + v
        if "$push" in update:
            for k, spec in update["$push"].items():
                if "." in k:
                    top, sub = k.split(".", 1)
                    parent = target.setdefault(top, {})
                    arr = parent.setdefault(sub, [])
                    container, field_key = parent, sub
                else:
                    arr = target.setdefault(k, [])
                    container, field_key = target, k
                if isinstance(spec, dict) and "$each" in spec:
                    arr.extend(spec["$each"])
                    sl = spec.get("$slice")
                    if isinstance(sl, int) and sl < 0:
                        container[field_key] = arr[sl:]
                else:
                    arr.append(spec)

    def delete_one(self, query):
        for i, d in enumerate(self.docs):
            if self._match(d, query):
                self.docs.pop(i)
                return _FakeDeleteResult(1)
        return _FakeDeleteResult(0)

    def delete_many(self, query):
        before = len(self.docs)
        self.docs = [d for d in self.docs if not self._match(d, query)]
        return _FakeDeleteResult(before - len(self.docs))

    def count_documents(self, query=None):
        return len(self.find(query or {}))


class _FakeDB:
    def __init__(self):
        self.config = _FakeCollection()
        self.users = _FakeCollection()
        self.memories = _FakeCollection()
        self.group_messages = _FakeCollection()
        self.reminders = _FakeCollection()
        self.integrations = _FakeCollection()
        self.tg_accounts = _FakeCollection()
        self.ton_wallets = _FakeCollection()
        self.payments = _FakeCollection()
        self.user_logs = _FakeCollection()
        self.chatbot_settings = _FakeCollection()
        self.ads = _FakeCollection()
        self.chat_logs = _FakeCollection()
        self.skills = _FakeCollection()
        self.pending_actions = _FakeCollection()
        self.webhook_updates = _FakeCollection()
        self.business_crm = _FakeCollection()

    def __getattr__(self, name):
        col = _FakeCollection()
        setattr(self, name, col)
        return col


@pytest.fixture(autouse=True)
def fake_mongo(monkeypatch):
    fake = _FakeDB()
    monkeypatch.setattr(db_mod, "get_sync_db", lambda: fake)
    db_mod.sync_ensure_config()
    return fake


def test_crypto_roundtrip():
    from services.crypto_utils import decrypt_secret, encrypt_secret

    token = encrypt_secret("telethon-secret-session-xyz")
    assert token != "telethon-secret-session-xyz"
    assert decrypt_secret(token) == "telethon-secret-session-xyz"
    assert decrypt_secret("corrupted-token") == ""


def test_tg_ui_premium_emojis_and_sanitize():
    from services.tg_ui import (
        btn,
        pe,
        rows_markup,
        sanitize_telegram_html,
        send_rich,
        set_premium_emojis_enabled,
        strip_tg_emoji,
    )

    set_premium_emojis_enabled(True)
    tag = pe("sparkle")
    assert "<tg-emoji" in tag and "✨" in tag
    assert strip_tg_emoji(tag) == "✨"

    set_premium_emojis_enabled(False)
    assert pe("sparkle") == "✨"
    set_premium_emojis_enabled(True)

    cleaned = sanitize_telegram_html("<h1>Title</h1><ul><li>Item 1</li></ul><br/><b>Ok</b>")
    assert "<h1>" not in cleaned and "<li>" not in cleaned
    assert "• Item 1" in cleaned and "<b>Ok</b>" in cleaned

    with patch("services.tg_ui._api_call", return_value={"ok": True, "result": {"message_id": 1}}) as api_call:
        send_rich(
            None,
            8063,
            "<h3>✨ Ready</h3>",
            reply_markup=rows_markup([[btn("Upgrade to Pro", callback_data="menu_sub")]]),
        )
    sent_payload = api_call.call_args.args[1]
    assert '<tg-emoji emoji-id="6125069714277278817">✨</tg-emoji>' in sent_payload["rich_message"]["html"]
    assert sent_payload["reply_markup"]["inline_keyboard"][0][0]["icon_custom_emoji_id"] == "5537676191441354763"

    with patch("services.tg_ui._CUSTOM_EMOJI_SUPPORTED", True), patch(
        "services.tg_ui._api_call",
        side_effect=[
            {"ok": False, "description": "custom_emoji_invalid"},
            {"ok": True, "result": {"message_id": 2}},
        ],
    ) as api_call:
        send_rich(None, 8063, "<p>✨ Ready</p>", reply_markup=rows_markup([[btn("Upgrade to Pro", callback_data="menu_sub")]]))
    fallback_payload = api_call.call_args_list[1].args[1]
    assert "<tg-emoji" not in fallback_payload["rich_message"]["html"]
    assert fallback_payload["rich_message"]["html"] == "<p>✨ Ready</p>"
    assert "icon_custom_emoji_id" not in fallback_payload["reply_markup"]["inline_keyboard"][0][0]


def test_memory_and_private_mode():
    from services.memory_service import (
        build_memory_context,
        clear_memories,
        extract_and_save_memories,
        is_private_mode,
        list_memories,
        set_private_mode,
    )

    uid = 42001
    assert not is_private_mode(uid)
    saved = extract_and_save_memories(uid, "My name is Arjun and I prefer concise Python code.", chat_id=uid)
    assert len(saved) >= 1
    assert len(list_memories(uid)) >= 1
    ctx = build_memory_context(uid, "Python code", chat_id=uid)
    assert "Persistent User/Group Memory" in ctx

    set_private_mode(uid, True)
    assert is_private_mode(uid)
    before = len(list_memories(uid))
    assert extract_and_save_memories(uid, "I live in Mumbai and remember that my pin is 9999", chat_id=uid) == []
    assert len(list_memories(uid)) == before
    assert "PRIVATE MODE ACTIVE" in build_memory_context(uid, "Mumbai", chat_id=uid)
    assert clear_memories(uid) >= 1


def test_scheduler_parsing_and_storage():
    from services.scheduler_service import cancel_user_schedule, list_user_schedules, parse_when_expression, schedule_from_text

    now = datetime(2026, 12, 13, 10, 0, tzinfo=timezone.utc)
    dt1, cron1 = parse_when_expression("in 15m", now=now)
    assert int((dt1 - now).total_seconds()) == 900
    assert cron1 == ""

    dt2, cron2 = parse_when_expression("daily 08:30", now=now)
    assert cron2 == "daily 08:30"
    assert dt2 > now

    res = schedule_from_text(101, 101, "in 20m", "Check deploy")
    assert res["status"] == "scheduled"
    items = list_user_schedules(101)
    assert len(items) == 1 and items[0]["text"] == "Check deploy"
    assert cancel_user_schedule(101, res["id"]) is True
    assert list_user_schedules(101) == []


def test_wallet_and_stars_fulfillment():
    from services.wallet_service import create_or_get_wallet, fulfill_star_payment, sign_transfer_intent

    uid = 7777
    w = create_or_get_wallet(uid, network="testnet")
    assert w["address"] and len(w["address"]) > 30

    blocked = sign_transfer_intent(uid, w["address"], 10.0)
    assert blocked["status"] == "blocked"

    ok = sign_transfer_intent(uid, w["address"], 0.5)
    assert ok["status"] == "signed_intent"
    assert ok["deeplink"].startswith("ton://transfer/")

    paid = fulfill_star_payment(uid, "plan_pro", 150, "charge_abc")
    assert paid["status"] == "fulfilled"
    assert paid["plan"] == "pro"
    assert db_mod.sync_get_user(uid)["plan"] == "pro"
    assert db_mod.sync_get_credits(uid) == 100


def test_agent_tool_call_loop():
    from services.ai_router import run_agent_turn

    responses = iter([
        ('<tool_call>{"tool": "create_reminder", "args": {"when": "in 10m", "task": "Standup"}}</tool_call>', "groq/test"),
        ("<b>Scheduled!</b> I will remind you in 10 minutes.", "groq/test"),
    ])

    with patch("services.ai_router.call_free_llm", side_effect=lambda *a, **kw: next(responses)):
        res = run_agent_turn("Remind me in 10m for Standup", uid=9001, chat_id=9001)

    assert res["status"] == "success"
    assert "create_reminder" in res["tools_used"]
    assert "Scheduled!" in res["response"]


def test_native_tool_batch_parallelizes_read_only_calls_and_rejects_bad_arguments():
    import threading
    from services.ai_router import _execute_native_tool_calls

    barrier = threading.Barrier(2)
    calls = [
        {"id": "call_1", "function": {"name": "web_search", "arguments": '{"query":"gold"}'}},
        {"id": "call_2", "function": {"name": "fetch_webpage", "arguments": '{"url":"https://example.com"}'}},
    ]

    def fake_execute(name, args, **kwargs):
        barrier.wait(timeout=2)
        return {"tool": name, "value": args}

    with patch("services.ai_router._execute_tool", side_effect=fake_execute):
        results = _execute_native_tool_calls(calls, uid=8063, chat_id=8063)
    assert [item[3]["tool"] for item in results] == ["web_search", "fetch_webpage"]

    malformed = [{"id": "bad", "function": {"name": "broadcast_message", "arguments": "not-json"}}]
    with patch("services.ai_router._execute_tool") as execute:
        rejected = _execute_native_tool_calls(malformed, uid=8063, chat_id=8063)
    execute.assert_not_called()
    assert rejected[0][3]["error"]["boundary"] == "argument_validation"

    mixed = [
        {"id": "read", "function": {"name": "web_search", "arguments": '{"query":"news"}'}},
        {"id": "write", "function": {"name": "broadcast_message", "arguments": '{"message_text":"hello"}'}},
    ]
    with patch("services.ai_router._execute_tool", side_effect=lambda name, args, **kw: {"tool": name}) as execute:
        _execute_native_tool_calls(mixed, uid=8063, chat_id=8063)
    assert [call.args[0] for call in execute.call_args_list] == ["web_search", "broadcast_message"]


def test_fastapi_auth_links_and_hmac():
    c_gpt = importlib.import_module("c-gpt")
    from services.auth_links import build_auth_url, make_auth_token, verify_auth_token

    tok = make_auth_token(555123, "github")
    parsed = verify_auth_token(tok)
    assert parsed and parsed["uid"] == 555123 and parsed["provider"] == "github"
    assert verify_auth_token(tok + "tamper") is None

    url = build_auth_url(555123, "google", base_url="https://kizoraai.vercel.app")
    assert url.startswith("https://kizoraai.vercel.app/auth/google?t=")

    client = TestClient(c_gpt.app)
    r_home = client.get("/home")
    assert r_home.status_code == 200
    assert r_home.json()["name"] == "Kizora AI API"

    r_auth = client.get(f"/auth/github?t={tok}")
    assert r_auth.status_code == 200
    assert "Connect GitHub" in r_auth.text

    r_post = client.post("/auth/github", data={"t": tok, "secret1": "ghp_testtoken123"})
    assert r_post.status_code == 200
    assert "connected successfully" in r_post.text


def test_vercel_entrypoint_webhook_and_cron():
    vercel_app = importlib.import_module("app")
    client = TestClient(vercel_app.app)

    r_root = client.get("/")
    assert r_root.status_code == 200
    assert r_root.json()["status"] == "online"

    r_ping = client.get("/ping")
    assert r_ping.status_code == 200
    assert r_ping.json()["status"] == "alive"

    with patch("bot.bot.process_new_updates") as mock_proc:
        r_wh = client.post("/api/telegram/webhook", json={"update_id": 1001})
        assert r_wh.status_code == 200
        assert r_wh.json()["ok"] is True
        assert mock_proc.called

    with patch("services.scheduler_service.mira_scheduler.run_due_once", return_value=2):
        r_cron = client.get("/api/cron/tick")
        assert r_cron.status_code == 200
        assert r_cron.json()["processed"] == 2


def test_pg_store_operators_and_datetime_roundtrip():
    from models.pg_store import PgDatabase, _apply_update, _decode_value, _encode_value, _match_doc

    now = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)
    encoded = _encode_value({"ts": now, "nested": {"ok": True}})
    decoded = _decode_value(encoded)
    assert isinstance(decoded["ts"], datetime)
    assert decoded["ts"].strftime("%Y-%m-%d") == "2026-12-13"

    doc = {"uid": 10, "counts": {"pm": 1}, "chat_history": [{"role": "user", "content": "hi"}]}
    _apply_update(doc, {
        "$set": {"plan": "pro"},
        "$inc": {"counts.pm": 2},
        "$push": {"chat_history": {"$each": [{"role": "assistant", "content": "yo"}], "$slice": -2}},
    })
    assert doc["plan"] == "pro"
    assert doc["counts"]["pm"] == 3
    assert len(doc["chat_history"]) == 2
    assert _match_doc({"run_at": "2026-12-13T10:00:00", "done": False}, {"done": False, "run_at": {"$lte": "2026-12-13T11:00:00"}})

    # Mock PgDatabase SQL layer to verify PgCollection CRUD end-to-end
    pg = PgDatabase("postgres://fake")
    store = {}
    pg._fetch_one_by_id = lambda col, did: store.get((col, did))
    pg._fetch_rows = lambda col, contains=None: [v for (c, _), v in store.items() if c == col]
    pg._upsert_row = lambda col, did, d: store.__setitem__((col, did), d)
    pg._delete_ids = lambda col, ids: sum(1 for i in ids if store.pop((col, i), None) is not None)

    pg.users.update_one({"uid": 99}, {"$set": {"plan": "ultra"}, "$inc": {"counts.pm": 1}}, upsert=True)
    u = pg.users.find_one({"uid": 99})
    assert u["plan"] == "ultra" and u["counts"]["pm"] == 1
    assert pg.users.count_documents({"uid": 99}) == 1
    assert pg.users.delete_one({"uid": 99}).deleted_count == 1


def test_telegram_start_webhook_end_to_end():
    vercel_app = importlib.import_module("app")
    client = TestClient(vercel_app.app)

    rich_calls = []
    fake_update = {
        "update_id": 777001,
        "message": {
            "message_id": 12,
            "message_thread_id": 42,
            "date": 1700000000,
            "chat": {"id": 8063392786, "type": "private", "first_name": "Test"},
            "from": {"id": 8063392786, "is_bot": False, "first_name": "Test", "username": "tester"},
            "text": "/start",
            "entities": [{"offset": 0, "length": 6, "type": "bot_command"}],
        },
    }

    def _fake_api(method, payload):
        rich_calls.append((method, payload))
        return {"ok": True, "result": {"message_id": 55}}

    with patch("services.tg_ui._api_call", side_effect=_fake_api):
        r = client.post("/api/telegram/webhook", json=fake_update)
    assert r.status_code == 200
    assert any(m == "sendRichMessage" for m, _ in rich_calls)
    sent_payload = [p for m, p in rich_calls if m == "sendRichMessage"][0]
    html_body = sent_payload["rich_message"]["html"]
    assert "Test" in html_body
    assert "Mira" not in html_body
    assert sent_payload.get("message_thread_id") == 42
    assert "reply_markup" not in sent_payload


def test_rich_widget_and_live_web_search_formatting():
    from services.tg_ui import (
        _dict_to_telebot_markup,
        _serialize_markup,
        build_kizora_hub_widget,
        btn,
        rows_markup,
        send_rich,
        set_premium_emojis_enabled,
    )
    from services.ai_router import web_search_free
    set_premium_emojis_enabled(True)

    widget_html = build_kizora_hub_widget("Arjun", "pro", "Kizora Pro", 100, False)
    assert len(widget_html) < 16384
    assert "Kizora AI" in widget_html and "Mira" not in widget_html
    assert "@keyframes mascot-float" in widget_html and "data:image/png;base64," in widget_html
    escaped_widget = build_kizora_hub_widget("<script>alert(1)</script>", "pro", "Kizora Pro", 100, False)
    assert "<script>" not in escaped_widget

    mk = rows_markup([[btn("Copy", copy_text="EQ_TEST", style="primary")]])
    assert mk["inline_keyboard"][0][0]["copy_text"] == {"text": "EQ_TEST"}
    fallback_markup = _dict_to_telebot_markup(rows_markup([
        [btn("Copy", copy_text="EQ_TEST"), btn("Open", web_app_url="https://example.com")]
    ])).to_dict()
    assert fallback_markup["inline_keyboard"][0][0]["copy_text"]["text"] == "EQ_TEST"
    assert fallback_markup["inline_keyboard"][0][1]["web_app"]["url"] == "https://example.com"
    with patch("services.tg_ui._api_call", side_effect=[
        {"ok": False, "description": "Rich messages unavailable"},
        {"ok": True, "result": {"message_id": 41}},
    ]) as api_call:
        send_rich(None, 9201, "Copy this address", reply_markup=mk)
    assert api_call.call_args_list[1].args[1]["reply_markup"]["inline_keyboard"][0][0]["copy_text"]["text"] == "EQ_TEST"
    with patch("services.tg_ui._api_call", side_effect=[
        {"ok": False, "description": "Bad Request: invalid message_thread_id"},
        {"ok": True, "result": {"message_id": 42}},
    ]) as api_call:
        send_rich(None, -1009201, "Stay in this topic", message_thread_id=88)
    assert api_call.call_args_list[-1].args[0] == "sendMessage"
    assert api_call.call_args_list[-1].args[1]["message_thread_id"] == 88

    from services.tg_ui import upgrade_emojis_to_premium
    lightning = upgrade_emojis_to_premium(
        '<tg-emoji emoji-id="6124946122298368905">⚡</tg-emoji>'
    )
    assert lightning == "" and "<tg-emoji" not in lightning

    custom_button = btn("📈 Weekly Chart", callback_data="chart", emoji_key="chart_up")
    assert custom_button["text"] == "Weekly Chart"
    stripped = _serialize_markup(rows_markup([[custom_button]]), strip_icons=True)
    assert stripped["inline_keyboard"][0][0]["text"] == "Weekly Chart"
    assert "icon_custom_emoji_id" not in stripped["inline_keyboard"][0][0]

    # Verify multi-source search parses Bing RSS + News RSS + CoinGecko cleanly
    class _FakeResp:
        def __init__(self, code=404, text="", data=None):
            self.status_code = code
            self.text = text
            self._data = data or {}
        def json(self):
            return self._data

    def _fake_get(url, **kw):
        if "bing.com/search" in url:
            return _FakeResp(200, "<rss><channel><item><title>Kizora News</title><link>https://example.com</link><description>Latest AI release</description></item></channel></rss>")
        return _FakeResp(404, "")

    with patch("services.web_search_skill._HTTP") as mock_http:
        mock_http.get.side_effect = _fake_get
        hits = web_search_free("latest AI", max_results=3)
    assert len(hits) >= 1
    assert hits[0]["url"] == "https://example.com"


def test_autonomous_tools_topics_and_live_theme():
    from services.ai_router import run_agent_turn
    from services.tg_ui import buttons_from_tool_specs, pick_question_theme

    theme_web = pick_question_theme("Create a table of my site iflex.eu.cc or iflexvault.pto")
    assert theme_web["icon_key"] == "globe" and theme_web["reaction"] == "🌐"
    theme_code = pick_question_theme("Fix this python bug in my api")
    assert theme_code["icon_key"] == "code" and theme_code["reaction"] == "💻"

    statuses = []
    fake_msgs = iter([
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": "tc_1",
                    "type": "function",
                    "function": {
                        "name": "manage_settings",
                        "arguments": '{"ai_model": "auto:fast", "persona": "sarcastic"}',
                    },
                },
                {
                    "id": "tc_2",
                    "type": "function",
                    "function": {
                        "name": "manage_topic",
                        "arguments": '{"action": "create", "name": "Site Research", "icon_key": "globe"}',
                    },
                },
            ],
        },
        {
            "role": "assistant",
            "content": "<b>Switched to Kizora Flash!</b> Topic created.",
        },
    ])

    with patch("services.tg_ui._api_call", return_value={"ok": True, "result": {"message_thread_id": 99, "name": "Site Research"}}), \
         patch("services.ai_router.call_llm_message", side_effect=lambda *a, **kw: (next(fake_msgs), "Kizora Flash")):
        res = run_agent_turn(
            "Switch to fast sarcastic mode and make a Site Research topic",
            uid=8801,
            chat_id=8801,
            on_status=statuses.append,
            message_thread_id=77,
        )

    assert res["status"] == "success"
    assert "manage_settings" in res["tools_used"]
    assert "manage_topic" in res["tools_used"]
    assert len(statuses) >= 2
    assert db_mod.sync_get_user_model(8801) == "auto:fast"
    assert db_mod.sync_get_user_persona(8801) == "sarcastic"
    assert buttons_from_tool_specs(res.get("ui_buttons")) is None


def test_domain_dns_and_redirect_inspection():
    from services.ai_router import _extract_domains_from_query, fetch_webpage_text

    hosts = _extract_domains_from_query("Create a table of with mine web iflex.eu.cc or iflexvault.pto")
    assert hosts == ["iflex.eu.cc", "iflexvault.pto"]

    import socket as _sock
    with patch("services.ai_router.socket.getaddrinfo", side_effect=_sock.gaierror("NXDOMAIN")):
        bad = fetch_webpage_text("iflexvault.pto")
    assert bad["dns_resolved"] is False
    assert "no DNS entry" in bad["error"]


def test_keyless_pool_fallback_skips_cooled_models():
    from services.ai_router import _KEYLESS_COOLDOWN, call_llm_message

    _KEYLESS_COOLDOWN.clear()
    calls = []

    def fake_compat(url, model, messages, headers=None, tools=None, timeout=15, extra_body=None):
        calls.append((url, model))
        if "pollinations" in url:
            return None, 402
        if "ovh.net" in url and model == "DeepSeek-V4.1-Flash-1017":
            return None, 429
        if "ovh.net" in url:
            return {"role": "assistant", "content": "<b>Keyless OK</b>"}, 200
        return None, 500

    with patch("config.get_groq_keys", return_value=[]), \
         patch("config.OPENROUTER_API_KEY", ""), \
         patch("config.FREELLMAPI_URL", ""), \
         patch("services.ai_router._call_openai_compat", side_effect=fake_compat):
        msg, label = call_llm_message([{"role": "user", "content": "hi"}], model_key="auto:smart")

    assert "Keyless OK" in msg["content"]
    assert label == "Kizora Pro"
    assert any("ovh.net" in u and m == "Qwen3.5-397B-A17B" for u, m in calls)


def test_custom_emoji_inspector_skills_and_business_dm_logging():
    from types import SimpleNamespace
    from services.tg_ui import build_emoji_inspector_card, extract_custom_emoji_ids
    from services.skills_registry import build_skills_prompt_block, create_or_update_skill, list_all_skills, remove_skill
    from services.ai_router import _extract_reaction_tag, _sanitize_model_output

    import bot as bot_mod
    assert bot_mod._is_capabilities_question("what can you do")
    assert bot_mod._is_capabilities_question("what are you can do")
    assert bot_mod._is_capabilities_question("ye sab kar pana chaiye")
    assert bot_mod._is_capabilities_question("aap kya kar sakte ho")
    assert not bot_mod._is_capabilities_question("make an image of a sunset")
    from unittest.mock import patch
    with patch.object(bot_mod, "sync_get_user", return_value={"plan": "free"}):
        capabilities = bot_mod._build_capabilities_text(8063)
        markup = bot_mod._capabilities_markup(8063)
    assert "Kizora" in capabilities and "Mira" not in capabilities
    assert "real-money trades" in capabilities.lower()
    assert len(markup["inline_keyboard"]) == 1
    assert len(markup["inline_keyboard"][0]) == 1
    assert markup["inline_keyboard"][0][0]["text"] == "Upgrade to Pro"
    assert markup["inline_keyboard"][0][0]["callback_data"] == "menu_sub"

    assert _sanitize_model_output("Here it is! [open_hub_widget()] Ready. <react emoji=\"🔥\"/>") == "Here it is!  Ready."
    assert _extract_reaction_tag("Nice work! <react emoji=\"🔥\"/>") == "🔥"
    assert _extract_reaction_tag("Routine answer.") == ""

    import bot as bot_mod
    assert bot_mod.is_dl_url("https://iflex.eu.cc") is False
    assert bot_mod.is_dl_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ") is True

    fake_msg = SimpleNamespace(
        entities=[SimpleNamespace(type="custom_emoji", custom_emoji_id="5535034915403333642")],
        caption_entities=None,
        sticker=None,
        reply_to_message=SimpleNamespace(
            entities=[],
            caption_entities=[],
            sticker=SimpleNamespace(custom_emoji_id="5535088426400874513"),
        ),
    )
    ids = extract_custom_emoji_ids(fake_msg)
    assert ids == ["5535034915403333642", "5535088426400874513"]

    html_card, kb = build_emoji_inspector_card([
        {"id": "5535034915403333642", "emoji": "✨", "set_name": "AIActions", "format": "Animated (.TGS)"},
    ])
    assert "5535034915403333642" in html_card and "AIActions" in html_card
    assert kb["inline_keyboard"][0][0]["copy_text"] == {"text": "5535034915403333642"}

    # Custom skills CRUD + persistent DM/chat logs
    saved = create_or_update_skill(8063, "cold_email", "3-line B2B pitch", "Keep pitches under 3 sentences.")
    assert saved["status"] == "saved"
    skills = list_all_skills(8063)
    assert any(s["name"] == "cold_email" for s in skills)
    assert {
        "multi_task_orchestrator",
        "research_synthesizer",
        "document_workbench",
        "telegram_media_steward",
        "conversation_copilot",
        "portfolio_builder",
    }.issubset({s["name"] for s in skills})
    active_skills = build_skills_prompt_block(8063, "find the profile photo and sticker")
    assert "ACTIVE SKILL GUIDANCE" in active_skills
    assert "telegram_media_steward" in active_skills
    assert "multi_task_orchestrator" in active_skills
    assert remove_skill(8063, "cold_email")["status"] == "deleted"

    db_mod.sync_log_chat_message(9911, 1001, "Client", "user", "Price please?", is_business=True)
    db_mod.sync_log_chat_message(9911, 8063, "Dev", "user", "reply his all msgs", is_business=True)
    ctx = db_mod.sync_get_recent_chat_context(9911, limit=10)
    assert len(ctx) == 2 and all(r["text"] == "" and r["text_redacted"] for r in ctx)
    assert all(not row["text"] for row in db_mod.get_sync_db().chat_logs.find({}))


def test_media_generation_supports_anonymous_huggingface_requests(monkeypatch):
    import config
    import services.media_gen as media_gen

    monkeypatch.setattr(config, "HF_TOKEN", "")
    assert media_gen._hf_headers() == {}

    with patch.object(
        media_gen,
        "_call_gradio_sse",
        side_effect=[
            [{"url": "https://example.com/image.webp"}],
            [{"video": {"url": "https://example.com/video.mp4"}}],
        ],
    ):
        image = media_gen.generate_image_flux("a red kite", download_bytes=False)
        video = media_gen.generate_video_ltx("a red kite over a field", download_bytes=False)

    assert image["status"] == "success"
    assert video["status"] == "success"


def test_ltx_can_animate_a_user_photo(monkeypatch):
    import config
    import services.media_gen as media_gen

    monkeypatch.setattr(config, "HF_TOKEN", "test-token")

    class _Upload:
        status_code = 200

        @staticmethod
        def json():
            return ["/tmp/kizora_source.jpg"]

    monkeypatch.setattr(media_gen._MEDIA_HTTP, "post", lambda *args, **kwargs: _Upload())
    submitted = {}

    def _fake_generate(base_url, endpoint, payload, timeout):
        submitted.update({"endpoint": endpoint, "payload": payload})
        return [{"video": {"url": "https://example.com/animated.mp4"}}]

    monkeypatch.setattr(media_gen, "_call_gradio_sse", _fake_generate)
    result = media_gen.generate_video_ltx("Make the person wave", image_bytes=b"source", download_bytes=False)
    assert result["status"] == "success"
    assert submitted["payload"][2] == "/tmp/kizora_source.jpg"
    assert submitted["payload"][6] == "image-to-video"


def test_explicit_button_requests_get_working_actions():
    from services.ai_router import run_agent_turn

    with patch(
        "services.ai_router.call_free_llm",
        return_value=("<p>Choose the AI model that fits your task.</p>", "Kizora Pro"),
    ):
        result = run_agent_turn("show me buttons for AI models", uid=9201, enable_tools=False)

    assert result["ui_buttons"] == [{
        "text": "Choose AI Mode",
        "callback_data": "kizora_models",
        "style": "primary",
    }]
    assert result["effect"] == ""


def test_consistent_thinking_mention_gating_pdf_and_web_search_skill():
    from types import SimpleNamespace
    from services.tg_ui import should_show_thinking
    from services.web_search_skill import clean_search_query, needs_web_search
    from services.ai_router import _extract_buttons_tag, _sanitize_model_output, run_agent_turn
    from services.pdf_service import create_daily_routine_pdf
    import bot as bot_mod

    # Live thinking enabled for every non-command chat message across PM, Business PM & Groups
    assert should_show_thinking("/start") is False
    assert should_show_thinking("hi") is True
    assert should_show_thinking("ok") is True
    assert should_show_thinking("  ") is False
    assert should_show_thinking("how many pms in mine acc") is True
    assert should_show_thinking("search gold rate in india today") is True
    assert should_show_thinking("create a table of my site example.com") is True
    assert should_show_thinking("meri profile pic bhejo") is True

    # Antigravity web search skill Hinglish + English detection
    assert needs_web_search("aaj gold rate kya hai") is True
    assert needs_web_search("latest iphone 17 release") is True
    assert clean_search_query("kizora search weather in delhi") == "weather in delhi"
    assert clean_search_query("i want gram rate") == "gram rate"

    # Mention gating helper
    msg_plain = SimpleNamespace(reply_to_message=None)
    assert bot_mod._is_kizora_addressed(msg_plain, "hello everyone") is False
    assert bot_mod._is_kizora_addressed(msg_plain, "kizora what is today's news?") is True
    assert bot_mod._is_kizora_addressed(msg_plain, "@kizoraai help") is True

    # Dynamic buttons tag extraction & clean sanitization
    raw = 'Here is your plan!\n<buttons>[{"text": "Download PDF", "callback_data": "get_pdf", "style": "primary"}]</buttons><react emoji="🔥"/>'
    btns = _extract_buttons_tag(raw)
    assert len(btns) == 1 and btns[0]["text"] == "Download PDF"
    assert _sanitize_model_output(raw) == "Here is your plan!"

    # PDF engine + agent tool execution for daily routine PDF
    pdf = create_daily_routine_pdf("Daily Master Routine")
    assert pdf["ok"] is True and pdf["size"] > 1000 and pdf["bytes"].startswith(b"%PDF")

    fake_msgs = iter([
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": "tc_pdf",
                    "type": "function",
                    "function": {
                        "name": "generate_pdf",
                        "arguments": '{"title": "Daily Master Routine", "routine_preset": true}',
                    },
                }
            ],
        },
        {
            "role": "assistant",
            "content": 'Here is your daily routine PDF!<buttons>[{"text": "Regenerate", "callback_data": "kizora_models", "style": "primary"}]</buttons>',
        },
    ])

    with patch("services.ai_router.call_llm_message", side_effect=lambda *a, **kw: (next(fake_msgs), "Kizora Pro")):
        res = run_agent_turn(
            "daily",
            uid=8063,
            history=[{"role": "user", "content": "create a pdf of routine"}, {"role": "assistant", "content": "What kind of routine?"}],
        )
    assert res["status"] == "success"
    assert "generate_pdf" in res["tools_used"]
    assert len(res["pdfs"]) == 1 and res["pdfs"][0]["bytes"].startswith(b"%PDF")
    assert len(res["ui_buttons"]) == 1 and res["ui_buttons"][0]["text"] == "Regenerate"
    assert "Kizora Pro •" not in res["response"]


def test_emoji_restraint_dsml_parse_sticker_id_gating_and_self_training():
    from types import SimpleNamespace
    from services.ai_router import _extract_dsml_call, _sanitize_model_output
    from services.memory_service import build_memory_context, extract_and_save_memories
    from services.pdf_service import generate_text_file
    from services.tg_ui import AnimatedThinkingCard
    import bot as bot_mod

    # 1. Direct sticker / bare custom emoji must NOT dump Emoji ID unless explicitly asked
    assert bot_mod._is_emoji_id_request("", "sticker", ["6125069714277278817"], has_reply=False) is False
    assert bot_mod._is_emoji_id_request("✨", "text", ["6125069714277278817"], has_reply=False) is False
    assert bot_mod._is_emoji_id_request("ok", "text", ["6125069714277278817"], has_reply=False) is False
    assert bot_mod._is_emoji_id_request("iska id batao", "text", ["6125069714277278817"], has_reply=False) is True
    assert bot_mod._is_emoji_id_request("id", "text", ["6125069714277278817"], has_reply=True) is True

    # 2. DSML inline tool-call parsing & sanitization (prevents raw <｜DSML｜...> leak)
    dsml_raw = '<｜DSML｜ calls><｜DSML｜ invoke name="fetch_webpage"><｜DSML｜ parameter name="url" string="true">https://example.com</｜DSML｜ parameter></｜DSML｜ invoke></｜DSML｜ calls>'
    parsed = _extract_dsml_call(dsml_raw)
    assert parsed == ("fetch_webpage", {"url": "https://example.com"})
    assert _sanitize_model_output(dsml_raw) == ""
    emoji_output = _sanitize_model_output("<p>⚡ Ready <tg-emoji emoji-id='1'>✨</tg-emoji></p>")
    assert "⚡" not in emoji_output
    assert '<tg-emoji emoji-id="6125069714277278817">✨</tg-emoji>' in emoji_output

    # 3. AnimatedThinkingCard.stream_finish must NOT force <tg-emoji> at the start of every message
    sent = []
    with patch("services.tg_ui.send_rich", side_effect=lambda b, c, txt, **kw: sent.append(txt)):
        card = AnimatedThinkingCard(None, 123, enabled=False)
        card.stream_finish("Hello Dev! Here is your clean answer.")
    assert sent and not sent[0].startswith("<tg-emoji")

    # 4. Invisible Unicode first name fallback
    u_invis = SimpleNamespace(first_name="\ufe0e\u3164", username="D3VSx")
    assert bot_mod._safe_display_name(u_invis) == "@D3VSx"

    # 5. Per-account self-training rules & dynamic file creation
    extract_and_save_memories(7070, "kam emoji use kar aur always reply in hinglish", chat_id=7070)
    ctx = build_memory_context(7070, "hello", chat_id=7070)
    assert "[account_rule]" in ctx

    fdoc = generate_text_file("routine.md", "# Daily Plan\n- 06:00 Wake up")
    assert fdoc["ok"] is True and fdoc["filename"] == "routine.md" and b"Daily Plan" in fdoc["bytes"]

    # 6. Thread history nesting in PgDatabase + typo web search + leading emoji strip
    from services.web_search_skill import clean_search_query, needs_web_search
    from services.tg_ui import strip_leading_emojis
    from models.pg_store import _apply_update

    assert needs_web_search("seaarch iflexvault") is True
    assert clean_search_query("seaarch iflexvault") == "iflexvault"
    assert strip_leading_emojis('<tg-emoji emoji-id="6122879203646907643">🧠</tg-emoji>\nHello') == "Hello"
    assert strip_leading_emojis("🧠\nLook here") == "Look here"

    pg_doc = {"uid": 8867}
    _apply_update(pg_doc, {"$push": {"thread_histories.66180": {"$each": [{"role": "user", "content": "web search"}], "$slice": -20}}})
    assert pg_doc["thread_histories"]["66180"][0]["content"] == "web search"
    db_mod.sync_add_chat_history(8867, "user", "web search", thread_id=66180)
    assert db_mod.sync_get_user_bundle(8867, thread_id=66180)["chat_history"][0]["content"] == "web search"


def test_business_pm_modes_isolated_history_osint_and_flux_video():
    from services.memory_service import (
        add_memory,
        build_memory_context,
        extract_client_business_facts,
    )
    from services.web_search_skill import extract_telegram_handles, inspect_telegram_profile
    from services.media_gen import generate_image_flux, generate_video_ltx

    # 1. Business PM history & memory isolation (never leaks personal memory or Bot PM chat logs)
    add_memory(8063, "My personal secret pin is 4455", category="note", chat_id=0)
    add_memory(8063, "Client asked about payment gateway", category="note", chat_id=998811)
    db_mod.sync_upsert_business_client_meta(8063, 998811, "Client", "Our company offers payment gateway integration")
    saved_facts = extract_client_business_facts(8063, 998811, "Our company offers payment gateway integration.")
    assert saved_facts == ["Client business: payment gateway integration"]
    biz_mem = build_memory_context(8063, "secret pin payment", chat_id=998811, chat_only=True)
    assert "4455" not in biz_mem
    assert "payment gateway integration" in biz_mem
    assert "Client asked about payment gateway" not in biz_mem
    assert extract_client_business_facts(8063, 998811, "Our company offers payment gateway, call me at +1 555 123 4567.") == []

    db_mod.sync_log_chat_message(998811, 8063, "Dev", "user", "Bot PM private note", is_business=False)
    db_mod.sync_log_chat_message(998811, 1002, "Client", "user", "Business DM hello", is_business=True)
    biz_ctx = db_mod.sync_get_recent_chat_context(998811, limit=10, is_business=True)
    bot_ctx = db_mod.sync_get_recent_chat_context(998811, limit=10, is_business=False)
    assert [r["text"] for r in biz_ctx] == [""]
    assert biz_ctx[0]["text_redacted"] is True
    assert [r["text"] for r in bot_ctx] == ["Bot PM private note"]

    # 2. Business owner mapping + 3 response modes (branded / ghost / private)
    db_mod.sync_save_tg_account(8063, username="D3VSx", first_name="Dev", business_conn_id="bconn_1")
    owner = db_mod.sync_get_business_owner("bconn_1")
    assert owner and owner["uid"] == 8063 and owner["first_name"] == "Dev"

    assert db_mod.sync_get_business_chat_mode(998811)["mode"] == "branded"
    db_mod.sync_set_business_chat_mode(998811, mode="ghost", auto_reply=True)
    m = db_mod.sync_get_business_chat_mode(998811)
    assert m["mode"] == "ghost" and m["auto_reply"] is True

    # 3. Public Telegram @username OSINT extraction
    assert extract_telegram_handles("@KizoraAi @Silent_Shell_X check") == ["Silent_Shell_X"]

    class _FakeResp:
        def __init__(self, code=200, text="", data=None):
            self.status_code = code
            self.text = text
            self._data = data or {}
        def json(self):
            return self._data

    sample_html = (
        '<div class="tgme_page_title">D P X</div>'
        '<div class="tgme_page_description">Owner @Dpx_PayGate https://dpxpaygate.in</div>'
        '<img class="tgme_page_photo_image" src="https://cdn.example.com/a.jpg"/>'
    )
    with patch("services.web_search_skill._HTTP") as mh:
        mh.get.return_value = _FakeResp(200, sample_html)
        prof = inspect_telegram_profile("@Silent_Shell_X")
    assert prof["display_name"] == "D P X"
    assert "@Dpx_PayGate" in prof["bio_handles"]
    assert "https://dpxpaygate.in" in prof["bio_links"]
    assert prof["has_photo"] is True

    # 4. FLUX Image & LTX Video (zero Pollinations URL)
    with patch("services.media_gen._call_gradio_sse", side_effect=[
        [{"url": "https://black-forest-labs-flux-1-schnell.hf.space/gradio_api/file=img.webp"}],
        [{"video": {"url": "https://lightricks-ltx-video-distilled.hf.space/gradio_api/file=vid.mp4"}}],
    ]):
        img = generate_image_flux("neon mascot", download_bytes=False)
        vid = generate_video_ltx("neon mascot waving", download_bytes=False)
    assert img["status"] == "success" and "pollinations" not in img["image_url"]
    assert vid["status"] == "success" and vid["video_url"].endswith(".mp4")


def test_client_business_memory_is_bounded_owner_scoped_and_reviewable():
    from services.ai_router import _execute_tool, run_agent_turn
    from services.memory_service import is_private_mode

    owner_uid, client_chat_id = 91001, 92002
    db_mod.sync_upsert_business_client_meta(owner_uid, client_chat_id, "Client A", "We build a dashboard")
    with patch("services.ai_router.call_free_llm", return_value=("<p>Got it.</p>", "Kizora Pro")):
        turn = run_agent_turn(
            "Our company offers a secure invoice API.",
            uid=owner_uid,
            chat_id=client_chat_id,
            speaker_uid=client_chat_id,
            business_chat_only=True,
            private_mode_override=False,
            enable_tools=False,
        )
    assert turn["status"] == "success"
    assert db_mod.sync_list_client_business_facts(owner_uid, client_chat_id) == [
        "Client business: a secure invoice API"
    ]
    assert db_mod.sync_clear_client_business_facts(owner_uid, client_chat_id) == 1

    assert db_mod.sync_add_client_business_fact(owner_uid, client_chat_id, "Client work: dashboard", max_facts=2)
    assert db_mod.sync_add_client_business_fact(owner_uid, client_chat_id, "Client preference: weekly report", max_facts=2)
    assert db_mod.sync_add_client_business_fact(owner_uid, client_chat_id, "Client work: dashboard", max_facts=2)
    assert not db_mod.sync_add_client_business_fact(owner_uid, client_chat_id, "Client deadline: next month", max_facts=2)
    assert len(db_mod.sync_list_client_business_facts(owner_uid, client_chat_id)) == 2

    denied = _execute_tool(
        "manage_memory",
        {"action": "clear_client", "client_chat_id": client_chat_id},
        uid=owner_uid,
        chat_id=client_chat_id,
        is_business=True,
        speaker_uid=client_chat_id,
        user_query="forget all facts",
    )
    assert "error" in denied
    setting_denied = _execute_tool(
        "manage_settings",
        {"action": "update", "private_mode": True},
        uid=owner_uid,
        chat_id=client_chat_id,
        is_business=True,
        speaker_uid=client_chat_id,
    )
    skill_denied = _execute_tool(
        "manage_skill",
        {"action": "create", "name": "client_override", "description": "x", "instructions": "y"},
        uid=owner_uid,
        chat_id=client_chat_id,
        is_business=True,
        speaker_uid=client_chat_id,
    )
    assert setting_denied["ok"] is False and skill_denied["ok"] is False
    assert is_private_mode(owner_uid) is False
    listed = _execute_tool(
        "manage_memory",
        {"action": "list_client", "client_chat_id": client_chat_id},
        uid=owner_uid,
        chat_id=owner_uid,
        speaker_uid=owner_uid,
    )
    assert len(listed["business_facts"]) == 2
    needs_confirmation = _execute_tool(
        "manage_memory",
        {"action": "clear_client", "client_chat_id": client_chat_id},
        uid=owner_uid,
        chat_id=owner_uid,
        speaker_uid=owner_uid,
        user_query="review these facts",
    )
    assert "error" in needs_confirmation and len(db_mod.sync_list_client_business_facts(owner_uid, client_chat_id)) == 2
    cleared = _execute_tool(
        "manage_memory",
        {"action": "clear_client", "client_chat_id": client_chat_id},
        uid=owner_uid,
        chat_id=owner_uid,
        speaker_uid=owner_uid,
        user_query="forget all business facts for client",
    )
    assert cleared["cleared"] == 2
    assert db_mod.sync_list_client_business_facts(owner_uid, client_chat_id) == []


def test_business_history_purge_requires_owner_confirmation_and_is_scoped():
    from services.ai_router import _execute_tool

    owner_uid, client_chat_id, other_owner = 93001, 93002, 93003
    db_mod.sync_save_tg_account(owner_uid, username="owner", business_conn_id="bc_owner")
    db_mod.sync_upsert_business_client_meta(owner_uid, client_chat_id, "Client B", "Old CRM text")
    db_mod.sync_add_client_business_fact(owner_uid, client_chat_id, "Client work: dashboard", max_facts=25)
    fake_db = db_mod.get_sync_db()
    fake_db.business_crm.update_one(
        {"key": f"crm:{owner_uid}:{client_chat_id}"},
        {"$set": {"last_message": "Old CRM text"}},
    )
    fake_db.chat_logs.insert_one({
        "chat_id": client_chat_id,
        "uid": client_chat_id,
        "owner_uid": owner_uid,
        "business_conn_id": "bc_owner",
        "is_business": True,
        "text": "Old client message",
    })
    fake_db.chat_logs.insert_one({
        "chat_id": other_owner,
        "uid": other_owner,
        "owner_uid": other_owner,
        "business_conn_id": "bc_other",
        "is_business": True,
        "text": "Other owner's message",
    })

    pending = _execute_tool(
        "manage_memory",
        {"action": "purge_business_history"},
        uid=owner_uid,
        chat_id=owner_uid,
        speaker_uid=owner_uid,
        user_query="purge my Business history",
    )
    assert pending["confirmation_required"] is True
    assert fake_db.chat_logs.find_one({"owner_uid": owner_uid})["text"] == "Old client message"

    result = _execute_tool(
        "manage_memory",
        {"action": "purge_business_history", "confirmation": "PURGE BUSINESS HISTORY"},
        uid=owner_uid,
        chat_id=owner_uid,
        speaker_uid=owner_uid,
        user_query="confirm purge Business history",
    )
    assert result["redacted_records"] == 2
    assert fake_db.chat_logs.find_one({"owner_uid": owner_uid})["text"] == ""
    assert fake_db.chat_logs.find_one({"owner_uid": other_owner})["text"] == "Other owner's message"
    assert db_mod.sync_list_client_business_facts(owner_uid, client_chat_id) == ["Client work: dashboard"]


def test_feature_gap_is_reported_without_user_content():
    from services.ai_router import run_agent_turn

    replies = iter([
        (
            '<tool_call>{"tool":"generate_image","args":{"prompt":"private client proposal"}}</tool_call>',
            "Kizora Pro",
        ),
        ("<p>The image service is not configured.</p>", "Kizora Pro"),
    ])
    with patch("services.ai_router.call_free_llm", side_effect=lambda *a, **kw: next(replies)), patch(
        "services.ai_router.generate_image_free",
        return_value={"status": "error", "message": "HF_TOKEN is required."},
    ):
        result = run_agent_turn(
            "Generate a private client proposal image",
            uid=94001,
            chat_id=94001,
        )
    assert result["feature_gap"] == {
        "capability": "generate_image",
        "reason_code": "provider_not_configured",
    }
    assert "private client proposal" not in repr(result["feature_gap"])


def test_feature_gap_owner_alert_waits_for_acknowledgement():
    import bot

    owner_uid = 94002
    gap = {"capability": "generate_video", "reason_code": "timeout"}
    with patch("bot.send_rich", return_value=object()) as send:
        assert bot._notify_owner_feature_gap(owner_uid, gap, current_chat_id=94003) is True
        assert bot._notify_owner_feature_gap(owner_uid, gap, current_chat_id=94003) is False
        assert send.call_count == 1
        markup = send.call_args.kwargs["reply_markup"].to_dict()
        token = markup["inline_keyboard"][0][0]["callback_data"]
        action = db_mod.sync_get_action_token(token)
        assert action["action"] == "ack_feature_gap" and action["_uid"] == owner_uid
        assert db_mod.sync_ack_feature_gap_alert(owner_uid + 1, "generate_video") is False
        assert db_mod.sync_ack_feature_gap_alert(owner_uid, "generate_video") is True
        assert bot._notify_owner_feature_gap(owner_uid, gap, current_chat_id=94003) is True
        assert send.call_count == 2


def test_portfolio_request_builds_source_bounded_download_without_llm_claims():
    import io
    import zipfile
    from services.ai_router import run_agent_turn

    history = [
        {"role": "user", "content": "Can you publish a normal portfolio web?"},
        {"role": "assistant", "content": "I can make it."},
    ]
    page = {
        "url": "https://iflexvault.pro/",
        "host": "iflexvault.pro",
        "status_code": 200,
        "title": "iFlexVault",
        "h1": "iFlexVault",
        "meta_description": "Developer profile from the public site.",
        "content": "iFlexVault. Developer. Mumbai. I am here to code.",
    }
    with patch("services.ai_router.fetch_webpage_text", return_value=page) as fetch, patch(
        "services.screenshot_service.render_html_screenshot",
        return_value=b"\x89PNG\r\n\x1a\npreview",
    ), patch(
        "services.ai_router.call_free_llm",
        side_effect=AssertionError("portfolio generation must be code-gated"),
    ):
        result = run_agent_turn(
            "From iflexvault.pro get the details",
            uid=94004,
            chat_id=94004,
            history=history,
        )

    assert fetch.called
    assert "build_portfolio" in result["tools_used"]
    assert "not been published online" in result["response"]
    assert "preview is attached" in result["response"]
    assert result["images"][0]["bytes"].startswith(b"\x89PNG")
    assert len(result["pdfs"]) == 1
    bundle = result["pdfs"][0]
    with zipfile.ZipFile(io.BytesIO(bundle["bytes"])) as zf:
        assert set(zf.namelist()) == {"index.html", "style.css", "README.txt"}
        html_doc = zf.read("index.html").decode("utf-8")
        assert "iFlexVault" in html_doc and "Developer profile from the public site." in html_doc
        assert "React Native" not in html_doc and "Gravatar Profile API Demo" not in html_doc
        assert "Mumbai" in html_doc


def test_image_generation_request_invokes_generator_without_prompt_only_reply():
    from services.ai_router import run_agent_turn

    image = b"\x89PNG\r\n\x1a\nimage"
    with patch("services.ai_router.generate_image_free", return_value={
        "status": "success",
        "bytes": image,
        "filename": "avatar.png",
    }) as generate, patch(
        "services.ai_router.call_free_llm",
        side_effect=AssertionError("explicit image generation must be code-gated"),
    ):
        result = run_agent_turn(
            "generate a pfp for me",
            uid=94005,
            chat_id=94005,
            private_mode_override=True,
        )

    generate.assert_called_once()
    assert result["images"][0]["bytes"] == image
    assert "does not guess your appearance" in result["response"]
    assert "generate_image" in result["tools_used"]


def test_image_prompt_builder_handles_short_hinglish_followup_without_guessing():
    from services.ai_router import _image_generation_prompt

    history = [{"role": "user", "content": "generate a pfp for me"}]
    prompt = _image_generation_prompt("generate", history)
    assert prompt and "abstract avatar" in prompt
    assert "guessing the person's face" in prompt
    assert _image_generation_prompt("what can you do?", []) is None
    assert _image_generation_prompt(
        "generate a photo of a cat",
        [{"role": "user", "content": "generate a pfp for me"}],
    ) == "generate a photo of a cat"
    assert _image_generation_prompt("I want a profile picture for @xorib", []) is not None
    assert _image_generation_prompt(
        "1",
        [
            {"role": "user", "content": "I want a profile picture for @xorib"},
            {"role": "assistant", "content": "1. Anime avatar. 2. Minimal icon. Which do you prefer?"},
        ],
    ) is not None


def test_image_request_without_explicit_create_verb_invokes_generator():
    from services.ai_router import run_agent_turn

    image = b"\x89PNG\r\n\x1a\navatar"
    with patch("services.ai_router.generate_image_free", return_value={
        "status": "success",
        "bytes": image,
        "filename": "avatar.png",
    }) as generate, patch(
        "services.ai_router.call_free_llm",
        side_effect=AssertionError("image requests must generate instead of asking for options"),
    ):
        result = run_agent_turn(
            "I want a profile picture for @xorib",
            uid=94005,
            chat_id=94005,
            private_mode_override=True,
        )

    generate.assert_called_once()
    assert result["images"][0]["bytes"] == image


def test_plain_assistant_text_is_structured_as_rich_html():
    from services.ai_router import _ensure_rich_structure

    formatted = _ensure_rich_structure(
        "Here are two ideas: 1. A custom icon. 2. A clean avatar. Which do you prefer?"
    )

    assert "<ol>" in formatted
    assert "<li>A custom icon.</li>" in formatted
    assert "<li>A clean avatar.</li>" in formatted
    assert "<p>Which do you prefer?</p>" in formatted
    assert "<p>Here are two ideas:</p>" in formatted
    sentence_format = _ensure_rich_structure("First sentence. Second sentence.")
    assert sentence_format == "<p>First sentence.</p><p>Second sentence.</p>"
    bullet_format = _ensure_rich_structure("Key points:\n- First point\n- Second point")
    assert "<ul><li>First point</li><li>Second point</li></ul>" in bullet_format


def test_markdown_market_table_and_analysis_lines_render_as_rich_html():
    from services.ai_router import _ensure_rich_structure

    text = (
        "Here's the TON chart — dark-mode technical view attached above.\n"
        "GRAM / TON — $0.714 (₹65.67) · Binance Spot Snapshot\n"
        "| Metric | Value |\n|---|---|\n"
        "| 24h | -7.58% ($0.762 → $0.710) |\n"
        "| 7d | -7.83% |\n"
        "Trend: Strong Bearish\n"
        "- Price sits below *every* MA: 5d $0.759 · 10d $0.767\n"
        "- ADX 46.0 with -DI 35.2 vs +DI 7.9"
    )

    rich = _ensure_rich_structure(text)

    assert "<table bordered striped>" in rich
    assert "|---|---|" not in rich and "| Metric | Value |" not in rich
    assert "<h3>" in rich and "GRAM / TON" in rich
    assert "<p><b>Trend:</b> Strong Bearish</p>" in rich
    assert "<ul>" in rich and "<li>" in rich
    assert "<i>every</i>" in rich
    import bot as bot_mod

    caption = bot_mod._telegram_media_caption(rich)
    assert "|---|---|" not in caption
    assert "Price sits below" in caption and "Strong Bearish" in caption


def test_plain_market_summary_becomes_a_rich_ton_snapshot():
    from services.ai_router import _ensure_rich_structure

    text = (
        "It appears that you have provided data about the cryptocurrency GRAM (formerly TON). "
        "Here's a summary of the data:\n\n"
        "Current Price:\n- USD: $0.736792\n- INR: 67.78\n\n"
        "24-Hour Price Change:\n- Percentage change: -4.21461%\n"
        "- High: $0.775564\n- Low: $0.709795\n\n"
        "7-Day Price Change:\n- Percentage change: -6.59225%"
    )

    rich = _ensure_rich_structure(text)

    assert "<table bordered striped>" in rich
    assert "GRAM/TON Market Snapshot" in rich
    assert "<th>Period</th>" in rich and "<th>Value</th>" in rich
    assert "$0.736792" in rich and "67.78" in rich
    assert "- USD:" not in rich and "It appears that you have provided data" not in rich
    import bot as bot_mod
    from services.tg_ui import AI_EMOJIS

    caption = bot_mod._telegram_media_caption(rich)
    assert f'<tg-emoji emoji-id="{AI_EMOJIS["ton"][0]}">🪙</tg-emoji>' in caption
    assert "<b>" in caption and "Current" in caption and "$0.736792" in caption


def test_ton_market_theme_uses_verified_premium_coin_emoji():
    from services.tg_ui import AI_EMOJIS, pe, pick_question_theme

    with patch("services.tg_ui.premium_emojis_enabled", return_value=True):
        assert pick_question_theme("TON price")["icon_key"] == "ton"
        assert pe("ton") == f'<tg-emoji emoji-id="{AI_EMOJIS["coin"][0]}">🪙</tg-emoji>'


@pytest.mark.parametrize(
    ("query", "history"),
    [
        ("gram rate", []),
        ("i want gram rate", []),
        ("ton", [{"role": "assistant", "content": "Hi, welcome to our conversation!"}]),
    ],
)
def test_crypto_price_request_returns_verified_rich_quote_without_generic_research(query, history):
    from services.ai_router import run_agent_turn

    market_data = {
        "ok": True,
        "asset_type": "crypto",
        "symbol": "TON",
        "name": "Toncoin (TON)",
        "currency": "USD",
        "price_usd": 2.45,
        "price_inr": 212.70,
        "change_24h_pct": 3.25,
        "high_24h_usd": 2.55,
        "low_24h_usd": 2.30,
        "as_of_utc": "2026-12-15 12:00 UTC",
        "sources": [{
            "name": "CoinGecko Market Data",
            "url": "https://www.coingecko.com/en/coins/the-open-network",
        }],
    }
    with patch("services.ai_router.analyze_market_asset", return_value=market_data) as market, patch(
        "services.ai_router.run_web_search"
    ) as web_search, patch(
        "services.ai_router.call_llm_message",
        return_value=(
            {"role": "assistant", "content": "Hi @D3VSx, welcome to our conversation! How can I help?"},
            "Kizora Pro",
        ),
    ) as llm:
        web_search.return_value = {
            "results": [{
                "title": "Unrelated generic result",
                "url": "https://example.com/unrelated",
                "snippet": "Unrelated search result.",
            }],
            "clean_query": query,
            "grounded_block": "GROUNDED LIVE WEB SEARCH RESULTS:\nUnrelated search result.",
        }
        result = run_agent_turn(
            query,
            uid=94006,
            history=history,
            private_mode_override=False,
        )

    market.assert_called_once()
    web_search.assert_not_called()
    llm.assert_not_called()
    assert "Toncoin (TON)" in result["response"]
    assert "$2.45" in result["response"]
    assert "₹212.70" in result["response"]
    assert "2026-12-15 12:00 UTC" in result["response"]
    assert "welcome to our conversation" not in result["response"].lower()
    assert "https://www.coingecko.com/en/coins/the-open-network" in result["response"]
    assert "<h3>" in result["response"] and "<details>" in result["response"]


def test_research_greeting_falls_back_to_grounded_source_excerpt():
    from services.ai_router import _normalize_research_answer

    evidence = (
        "GROUNDED LIVE WEB SEARCH RESULTS:\n"
        "[1] Telegram Bot API recent changes\n"
        "URL: https://core.telegram.org/bots/api#recent-changes\n"
        "Snippet: Telegram Bot API version 9.2 adds support for new message effects.\n"
    )
    normalized = _normalize_research_answer(
        "Hi @D3VSx, welcome to our conversation! I'm Kizora AI, your trusted assistant. "
        "How can I help you today? Would you like to explore my available skills?",
        username="D3VSx",
        evidence=evidence,
    )

    assert "welcome to our conversation" not in normalized.lower()
    assert "available skills" not in normalized.lower()
    assert "Telegram Bot API version 9.2" in normalized
    assert "<ul>" in normalized


def test_short_choice_after_image_followup_generates_without_reasking():
    from services.ai_router import run_agent_turn

    image = b"\x89PNG\r\n\x1a\navatar"
    history = [
        {"role": "user", "content": "I want a profile picture for @xorib"},
        {"role": "assistant", "content": "1. Anime avatar. 2. Minimal icon. Which do you prefer?"},
    ]
    with patch("services.ai_router.generate_image_free", return_value={
        "status": "success",
        "bytes": image,
        "filename": "avatar.png",
    }) as generate, patch(
        "services.ai_router.call_free_llm",
        side_effect=AssertionError("a direct image follow-up must execute without another question"),
    ):
        result = run_agent_turn(
            "1",
            uid=94005,
            chat_id=94005,
            history=history,
            private_mode_override=True,
        )

    generate.assert_called_once()
    assert result["images"][0]["bytes"] == image


def test_poll_tool_requires_an_explicit_user_poll_request():
    from services.ai_router import _execute_tool

    args = {"kind": "poll", "title": "Choose a style", "items": ["Icon", "Portrait"]}
    rejected = _execute_tool(
        "send_poll_or_checklist",
        args,
        uid=94005,
        chat_id=94005,
        user_query="I want a profile picture",
    )
    accepted = _execute_tool(
        "send_poll_or_checklist",
        args,
        uid=94005,
        chat_id=94005,
        user_query="Create a Telegram poll asking everyone to choose a style",
    )

    assert rejected.get("_poll_spec") is None
    assert "explicitly ask" in rejected["error"]
    assert accepted.get("_poll_spec")


def test_portfolio_bundle_keeps_zip_when_browser_preview_is_unavailable():
    from services.portfolio_service import build_portfolio_bundle

    page = {
        "url": "https://example.com/",
        "status_code": 200,
        "title": "Example",
        "content": "Verified source text.",
    }
    with patch(
        "services.screenshot_service.render_html_screenshot",
        side_effect=RuntimeError("A Chrome/Chromium browser is not available in this deployment."),
    ):
        bundle = build_portfolio_bundle([page])

    assert bundle["ok"] is True
    assert bundle["bytes"].startswith(b"PK")
    assert bundle["preview_bytes"] is None
    assert "browser is not available" in bundle["preview_error"]


def test_website_screenshot_request_captures_requested_site_and_attaches_image():
    from services.ai_router import _resolve_history_web_targets, run_agent_turn

    screenshot = b"\x89PNG\r\n\x1a\nsite-screenshot"
    history = [{"role": "user", "content": "Please review https://github.com/acme/demo"}]
    assert _resolve_history_web_targets("check this GitHub repo", history) == [
        "https://github.com/acme/demo"
    ]
    with patch(
        "services.screenshot_service.render_url_screenshot",
        return_value=screenshot,
    ) as capture, patch(
        "services.ai_router.call_llm_message",
        side_effect=AssertionError("website screenshots must be code-gated"),
    ):
        result = run_agent_turn(
            "take sc of iflex.eu.cc",
            uid=94006,
            chat_id=94006,
            private_mode_override=True,
        )

    capture.assert_called_once_with("https://iflex.eu.cc")
    assert result["images"][0]["bytes"] == screenshot
    assert result["images"][0]["filename"] == "iflex.eu.cc.png"
    assert "screenshot is attached" in result["response"].lower()
    assert "website_screenshot" in result["tools_used"]


def test_screenshot_followup_uses_recent_user_link_without_reasking():
    from services.ai_router import run_agent_turn

    history = [{"role": "user", "content": "Check my site: https://iflex.eu.cc"}]
    with patch("services.ai_router.is_private_mode", return_value=False), patch(
        "services.ai_router.extract_and_save_memories"
    ), patch("services.ai_router.build_memory_context", return_value=""), patch(
        "services.screenshot_service.render_url_screenshot",
        return_value=b"\x89PNG\r\n\x1a\nhistory-site",
    ) as capture:
        result = run_agent_turn(
            "take screenshot of that site",
            uid=94008,
            chat_id=94008,
            history=history,
            private_mode_override=False,
        )

    capture.assert_called_once_with("https://iflex.eu.cc")
    assert result["images"][0]["bytes"].endswith(b"history-site")
    assert "screenshot is attached" in result["response"].lower()


def test_web_research_reuses_github_repo_from_history():
    from services.ai_router import run_agent_turn

    history = [{"role": "user", "content": "Here is the repo https://github.com/acme/demo"}]
    page = {
        "url": "https://github.com/acme/demo",
        "final_url": "https://github.com/acme/demo",
        "host": "github.com",
        "status_code": 200,
        "title": "acme/demo",
        "content": "Verified repository description.",
    }
    llm_messages = []
    with patch("services.ai_router.is_private_mode", return_value=False), patch(
        "services.ai_router.extract_and_save_memories"
    ), patch("services.ai_router.build_memory_context", return_value=""), patch(
        "services.ai_router.fetch_webpage_text",
        return_value=page,
    ) as fetch, patch(
        "services.ai_router.run_web_search",
        return_value={"results": [], "grounded_block": ""},
    ), patch(
        "services.ai_router.call_llm_message",
        side_effect=lambda messages, **kwargs: (
            llm_messages.append(messages)
            or (
                {
                    "role": "assistant",
                    "content": '<p>Repository details. <a href="https://github.com/acme/demo">Source</a></p>',
                },
                "Kizora Pro",
            )
        ),
    ):
        result = run_agent_turn(
            "what changed in the GitHub repo from earlier?",
            uid=94009,
            chat_id=94009,
            history=history,
            private_mode_override=False,
        )

    fetch.assert_called_once_with("https://github.com/acme/demo")
    assert "Verified repository description." in str(llm_messages[0])
    assert "https://github.com/acme/demo" in result["response"]


def test_remote_screenshot_url_rejects_credentials_and_private_addresses(monkeypatch):
    import socket
    from services.screenshot_service import _validate_public_screenshot_url

    with pytest.raises(ValueError, match="credentials"):
        _validate_public_screenshot_url("https://user:pass@example.com/")
    with pytest.raises(ValueError, match="public IP"):
        _validate_public_screenshot_url("http://127.0.0.1/")

    monkeypatch.setattr(
        "services.screenshot_service.socket.getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", 443)),
            (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("93.184.216.34", 443)),
        ],
    )
    with pytest.raises(ValueError, match="only to public IP"):
        _validate_public_screenshot_url("https://example.com/")


def test_botnews_research_uses_telegram_posts_and_only_verified_source_links():
    from services.ai_router import (
        _is_telegram_news_request,
        _resolve_telegram_research_target,
        run_agent_turn,
    )

    assert _is_telegram_news_request(
        "telegram mai hi toh dekhna hai botnews",
        allow_history=False,
    )
    assert _resolve_telegram_research_target(
        "telegram mai hi toh dekhna hai botnews",
        allow_history=False,
    ) == "BotNews"
    channel_posts = [{
        "message_id": "42",
        "date": "2026-12-15T12:00:00+00:00",
        "url": "https://t.me/BotNews/42",
        "text": "Telegram Bot API latest changes",
    }]
    web_result = {
        "results": [{
            "title": "Telegram Bot API recent changes",
            "url": "https://core.telegram.org/bots/api#recent-changes",
            "snippet": "Official Bot API changelog",
        }],
        "grounded_block": "Verified official Telegram Bot API changelog.",
    }
    llm_messages = []
    with patch(
        "services.ai_router.inspect_telegram_profile",
        return_value={
            "username": "@BotNews",
            "display_name": "BotNews",
            "url": "https://t.me/BotNews",
            "telegram_api": {"type": "channel"},
        },
    ) as inspect, patch(
        "services.ai_router.fetch_channel_posts",
        return_value=(channel_posts, []),
    ) as fetch_posts, patch(
        "services.ai_router.run_web_search",
        return_value=web_result,
    ) as search, patch(
        "services.ai_router.call_llm_message",
        side_effect=lambda messages, **kwargs: (
            llm_messages.append(messages)
            or (
                {
                    "role": "assistant",
                    "content": (
                        '<p>Latest update: Bot API changes. '
                        '<a href="https://wrong.example/fake">source</a></p>'
                    ),
                },
                "Kizora Pro",
            )
        ),
    ):
        result = run_agent_turn(
            "see bot news and let me know latest changes about bots",
            uid=94007,
            chat_id=94007,
            private_mode_override=True,
        )

    inspect.assert_called()
    assert any("BotNews" in str(call.args[0]) for call in inspect.call_args_list)
    fetch_posts.assert_called()
    search.assert_called_once()
    assert "telegram.org" in search.call_args.args[0].lower()
    prompt = "\n".join(str(message.get("content", "")) for message in llm_messages[0])
    assert "Telegram Bot API latest changes" in prompt
    assert "https://t.me/BotNews/42" in prompt
    assert "wrong.example" not in result["response"]
    assert "https://core.telegram.org/bots/api#recent-changes" in result["response"]


def test_greeting_does_not_inherit_older_research_or_portfolio_intents():
    from services.ai_router import (
        _is_portfolio_build_request,
        _is_telegram_news_request,
        _resolve_telegram_research_target,
    )

    history = [
        {"role": "user", "content": "Build a portfolio website for me"},
        {"role": "assistant", "content": "What profile and project details should I include?"},
        {"role": "user", "content": "See latest Telegram bot news"},
        {"role": "assistant", "content": "Which Telegram bot or channel should I check?"},
    ]

    assert _is_portfolio_build_request("hi", history) is False
    assert _is_telegram_news_request("hi", history) is False
    assert _is_portfolio_build_request("Build my portfolio", history) is True
    assert _is_telegram_news_request("Telegram botnews latest updates", history) is True
    assert _is_telegram_news_request("on Telegram", history) is True
    assert _resolve_telegram_research_target("on Telegram", history) == "BotNews"
    assert _is_portfolio_build_request(
        "From iflexvault.pro get the details",
        history[:2],
    ) is True


def test_private_turn_does_not_reload_transcript_after_history_clear(monkeypatch):
    import bot

    with patch.object(
        bot,
        "sync_get_recent_chat_context",
        return_value=[{"role": "user", "text": "old request"}],
    ) as recent_context:
        history = bot._load_turn_history(
            {"private_mode": False, "chat_history": []},
            is_pm=True,
            chat_id=94007,
            thread_id=0,
        )

    assert history == []
    recent_context.assert_not_called()


def test_new_chat_menu_clears_the_active_topic_history(monkeypatch):
    from types import SimpleNamespace
    import bot

    call = SimpleNamespace(
        id="callback-1",
        data="menu_newchat",
        inline_message_id=None,
        from_user=SimpleNamespace(id=94007, first_name="Dev"),
        message=SimpleNamespace(
            message_id=17,
            message_thread_id=812,
            chat=SimpleNamespace(id=94007),
        ),
    )
    with patch.object(bot, "sync_clear_chat_history") as clear_history, \
         patch.object(bot.bot, "answer_callback_query"), \
         patch.object(bot, "_build_welcome", return_value="<p>Welcome</p>"), \
         patch.object(bot, "main_menu_markup", return_value=None), \
         patch.object(bot, "edit_rich"):
        bot.handle_callback(call)

    clear_history.assert_called_once_with(94007, thread_id=812)


def test_telegram_latest_request_does_not_invent_updates_when_sources_fail():
    from services.ai_router import run_agent_turn

    with patch(
        "services.ai_router.inspect_telegram_profile",
        return_value={"username": "@BotNews", "url": "https://t.me/BotNews"},
    ), patch(
        "services.ai_router.fetch_channel_posts",
        return_value=([], []),
    ), patch(
        "services.ai_router.run_web_search",
        return_value={"results": [], "grounded_block": "No web results found."},
    ), patch(
        "services.ai_router.call_llm_message",
        return_value=(
            {
                "role": "assistant",
                "content": '<p>Version 99 was released. <a href="https://fake.example/news">Read more</a></p>',
            },
            "Kizora Pro",
        ),
    ):
        result = run_agent_turn(
            "latest BotNews updates",
            uid=94010,
            chat_id=94010,
            private_mode_override=True,
        )

    assert "Couldn't verify the latest information" in result["response"]
    assert "Version 99" not in result["response"]
    assert "fake.example" not in result["response"]


def test_research_followup_uses_context_and_rejects_unverified_duplicate_answer():
    from services.web_search_skill import contextual_search_query, needs_web_search
    from services.ai_router import run_agent_turn

    history = [
        {"role": "user", "content": "gold rate"},
        {"role": "assistant", "content": "Which city or location do you mean?"},
    ]
    query = '[Replying to Kizora: "I can help with the current gold rate. Which location?"]\nMumbai'
    assert needs_web_search(query, history=history) is True
    assert contextual_search_query(query, history=history) == "gold rate Mumbai"
    assert contextual_search_query("what about Mumbai?", history=history) == "gold rate Mumbai"
    assert needs_web_search("Mumbai", history=[]) is False

    search_calls = []
    llm_calls = []
    search_result = {
        "results": [{
            "title": "Mumbai gold rate today",
            "url": "https://rates.example/mumbai-gold",
            "snippet": "Mumbai 24K gold rate is ₹70,100 per 10 grams today.",
        }],
        "grounded_block": "Mumbai 24K gold rate is ₹70,100 per 10 grams today.",
    }
    llm_message = {
        "role": "assistant",
        "content": (
            "@analytics: As of my knowledge cutoff, Mumbai gold is ₹48,100 per 10 grams.\n\n"
            "@D3VSx, the current Mumbai gold rate is ₹48,100 per 10 grams."
        ),
    }
    with (
        patch("services.ai_router.run_web_search", side_effect=lambda q, *a, **k: search_calls.append(q) or search_result),
        patch("services.ai_router.analyze_market_asset", return_value={"ok": False}),
        patch(
            "services.ai_router.call_llm_message",
            side_effect=lambda messages, **kwargs: llm_calls.append(messages) or (llm_message, "Kizora Pro"),
        ),
    ):
        result = run_agent_turn(
            query,
            uid=94011,
            username="D3VSx",
            history=history,
            chat_id=94011,
            private_mode_override=True,
        )

    assert search_calls == ["gold rate Mumbai"]
    assert "₹48,100" not in result["response"]
    assert "knowledge cutoff" not in result["response"].lower()
    assert "@analytics" not in result["response"] and "@D3VSx" not in result["response"]
    assert "<h3>" in result["response"]
    assert "https://rates.example/mumbai-gold" in result["response"]
    assert "contextual_live_research" in llm_calls[0][0]["content"]


def test_market_rate_followup_uses_only_the_latest_user_asset_context():
    from services.market_analytics import is_market_quote_request, needs_market_analysis
    from services.web_search_skill import needs_web_search
    from services.ai_router import run_agent_turn

    ton_history = [
        {"role": "user", "content": "ton"},
        {"role": "assistant", "content": "GRAM (formerly TON) live rate"},
    ]
    unrelated_history = [
        {"role": "user", "content": "channel link"},
        {"role": "assistant", "content": "Here is the channel link."},
        {"role": "user", "content": "ton"},
        {"role": "assistant", "content": "GRAM (formerly TON) live rate"},
        {"role": "user", "content": "check this profile"},
    ]

    assert needs_market_analysis("rate", ton_history) is True
    assert is_market_quote_request("rate", ton_history) is True
    assert needs_web_search("rate", ton_history) is False
    assert needs_market_analysis("rate", unrelated_history) is False
    assert is_market_quote_request("rate", unrelated_history) is False
    assert needs_web_search("rate") is False

    quote = {
        "ok": True,
        "name": "GRAM (formerly TON)",
        "symbol": "TON",
        "price_usd": 2.4,
        "price_inr": 202.0,
        "as_of_utc": "2026-12-15 12:00 UTC",
    }
    with patch("services.ai_router.analyze_market_asset", return_value=quote), patch(
        "services.ai_router.run_web_search",
        side_effect=AssertionError("a contextual market quote must not use general web search"),
    ):
        response = run_agent_turn(
            "rate",
            uid=94014,
            chat_id=94014,
            history=ton_history,
            private_mode_override=True,
        )

    assert "GRAM" in response["response"]
    assert "$2.40" in response["response"]
    assert "web_search" not in response["tools_used"]


def test_web_search_drops_results_that_only_match_generic_query_words():
    from services.web_search_skill import run_web_search

    with (
        patch("services.web_search_skill._search_crypto_live", return_value=[]),
        patch("services.web_search_skill._search_fx_live", return_value=[]),
        patch("services.web_search_skill._search_weather_live", return_value=[]),
        patch(
            "services.web_search_skill._search_bing_rss",
            return_value=[
                {
                    "title": "PM Pediatric Care",
                    "url": "https://pmpediatriccare.com/",
                    "snippet": "Urgent care for children.",
                    "source": "Bing Search",
                },
                {
                    "title": "Web Scraping Hosting Service",
                    "url": "https://scraping.example/hosting",
                    "snippet": "Hosted web scraping service details.",
                    "source": "Bing Search",
                },
            ],
        ),
        patch("services.web_search_skill._search_bing_html", return_value=[]),
        patch("services.web_search_skill._search_google_news", return_value=[]),
        patch("services.web_search_skill._search_wikipedia", return_value=[]),
    ):
        results = run_web_search("PM him ask about web scraping hosting service details")

    assert [item["url"] for item in results["results"]] == ["https://scraping.example/hosting"]
    assert "pmpediatriccare.com" not in results["grounded_block"]


def test_public_web_scraping_skill_describes_grounded_limits():
    from services.skills_registry import BUILTIN_SKILLS

    skill = BUILTIN_SKILLS["public_webpage_scraper"]
    assert "fetch_webpage" in skill["instructions"]
    assert "public" in skill["instructions"].lower()
    assert "blocked" in skill["instructions"].lower()


def test_plain_name_check_triggers_grounded_public_web_search():
    from services.web_search_skill import contextual_search_query, needs_web_search

    assert needs_web_search("check aryanispe") is True
    assert contextual_search_query("check aryanispe") == "aryanispe"
    assert needs_web_search("check my profile") is False


def test_plain_username_check_resolves_only_single_token_telegram_candidates():
    from services.web_search_skill import public_telegram_username_candidate

    assert public_telegram_username_candidate("check aryanispe") == "aryanispe"
    assert public_telegram_username_candidate("look up @aryanispe") == "aryanispe"
    assert public_telegram_username_candidate("check Aryan Kumar") == ""
    assert public_telegram_username_candidate("check my profile") == ""
    assert public_telegram_username_candidate("check example.com") == ""


def test_plain_username_check_uses_verified_telegram_preview_when_web_has_no_hits():
    from services.ai_router import run_agent_turn

    profile = {
        "username": "@aryanispe",
        "url": "https://t.me/aryanispe",
        "display_name": "ARYANISPE",
        "bio": "A public profile bio.",
        "extra": "@aryanispe",
        "public_preview_available": True,
        "telegram_api": {},
    }
    llm_reply = {
        "role": "assistant",
        "content": "<h3>Telegram Profile</h3><p>@aryanispe: A public profile bio.</p>",
    }
    llm_calls = []

    def _fake_llm(messages, *args, **kwargs):
        llm_calls.append(messages)
        return llm_reply, "Kizora Pro"

    with (
        patch("services.ai_router.inspect_telegram_profile", return_value=profile) as inspect_profile,
        patch(
            "services.ai_router.run_web_search",
            return_value={
                "results": [],
                "grounded_block": "GROUNDED LIVE WEB SEARCH RESULTS:\n\nNo web results found for this query.",
            },
        ),
        patch(
            "services.ai_router.call_llm_message",
            side_effect=_fake_llm,
        ),
    ):
        result = run_agent_turn(
            "check aryanispe",
            uid=94015,
            chat_id=94015,
            private_mode_override=True,
        )

    inspect_profile.assert_called_once()
    assert inspect_profile.call_args.args[1] == ""
    assert inspect_profile.call_args.args[2] is False
    assert "couldn't verify" not in result["response"].lower()
    assert "https://t.me/aryanispe" in result["response"]
    assert any("ARYANISPE" in str(message) and "A public profile bio." in str(message) for message in llm_calls[0])


def test_plain_username_with_no_public_telegram_data_is_not_treated_as_verified():
    from services.ai_router import run_agent_turn

    profile = {
        "username": "@aryanispe",
        "url": "https://t.me/aryanispe",
        "display_name": "",
        "bio": "",
        "extra": "",
        "public_preview_available": False,
    }

    with (
        patch("services.ai_router.inspect_telegram_profile", return_value=profile),
        patch(
            "services.ai_router.run_web_search",
            return_value={
                "results": [],
                "grounded_block": "GROUNDED LIVE WEB SEARCH RESULTS:\n\nNo web results found for this query.",
            },
        ),
        patch(
            "services.ai_router.call_llm_message",
            return_value=({"role": "assistant", "content": "<p>Profile details.</p>"}, "Kizora Pro"),
        ),
    ):
        result = run_agent_turn(
            "check aryanispe",
            uid=94016,
            chat_id=94016,
            private_mode_override=True,
        )

    assert "couldn't verify" in result["response"].lower()
    assert "Verified sources" not in result["response"]
    assert "https://t.me/aryanispe" not in result["response"]


def test_public_identity_research_skill_requires_disambiguation_and_sources():
    from services.skills_registry import BUILTIN_SKILLS

    skill = BUILTIN_SKILLS["public_identity_research"]
    assert "web_search" in skill["instructions"]
    assert "Telegram" in skill["instructions"]
    assert "ambiguous" in skill["instructions"].lower()
    assert "private" in skill["instructions"].lower()


def test_vercel_web_research_skill_uses_builtin_tools_without_firecrawl_api():
    from services.skills_registry import BUILTIN_SKILLS, build_skills_prompt_block

    skill = BUILTIN_SKILLS["vercel_web_research"]
    assert "web_search" in skill["instructions"]
    assert "fetch_webpage" in skill["instructions"]
    assert "Vercel-compatible" in skill["instructions"]
    assert "without a Firecrawl API key" in skill["instructions"]
    assert "vercel_web_research" in build_skills_prompt_block(94017, "scrape this public website")


def test_long_profile_tables_render_as_readable_sections_with_real_social_links():
    from services.ai_router import _ensure_rich_structure

    raw = (
        "<table bordered striped>"
        "<tr><th>Item</th><th>Details</th><th>Evidence</th></tr>"
        "<tr><td>Contact / Social Links</td><td>"
        '<a href="https://github.com/iflexvault">GitHub</a><br>'
        '<a href="https://linkedin.com/in/iflexvault">LinkedIn</a><br>'
        '<a href="https://youtube.com/channel/UC123">YouTube</a></td>'
        "<td>Links taken from the public page</td></tr>"
        "<tr><td>Key Sections</td><td>"
        + ("Developers support, login, APIs, account tools, and additional page content. " * 3)
        + "</td><td>Visible site content</td></tr></table>"
    )

    formatted = _ensure_rich_structure(raw)

    assert "<table" not in formatted
    assert "GitHub" in formatted and "https://github.com/iflexvault" in formatted
    assert "LinkedIn" in formatted and "https://linkedin.com/in/iflexvault" in formatted
    assert "YouTube" in formatted and "https://youtube.com/channel/UC123" in formatted
    assert "Links taken from the public page" in formatted
    assert "Visible site content" in formatted


def test_unverified_research_does_not_hide_a_confirmed_dm_send():
    from services.ai_router import run_agent_turn

    send_call = {
        "id": "send_message",
        "type": "function",
        "function": {
            "name": "find_dm_contacts",
            "arguments": '{"action":"send_now","name_query":"@aryanispe","message_text":"Hello"}',
        },
    }
    llm_replies = [
        {"role": "assistant", "content": None, "tool_calls": [send_call]},
        {"role": "assistant", "content": "<p>Message sent to @aryanispe successfully.</p>"},
    ]
    with (
        patch("services.ai_router.run_web_search", return_value={"results": [], "grounded_block": ""}),
        patch("services.ai_router.analyze_market_asset", return_value={"ok": False}),
        patch(
            "services.ai_router._execute_native_tool_calls",
            return_value=[(
                send_call,
                "find_dm_contacts",
                {"action": "send_now", "name_query": "@aryanispe", "message_text": "Hello"},
                {"ok": True, "sent_to": "@aryanispe", "channel": "Bot PM", "text": "Hello"},
            )],
        ),
        patch(
            "services.ai_router.call_llm_message",
            side_effect=lambda *args, **kwargs: (llm_replies.pop(0), "Kizora Pro"),
        ),
    ):
        result = run_agent_turn(
            "PM him politely and scrape web for hosting details",
            uid=94013,
            chat_id=94013,
            private_mode_override=True,
        )

    assert "Message sent to" in result["response"]
    assert "@aryanispe" in result["response"]
    assert "successfully" in result["response"]
    assert "couldn't verify" in result["response"].lower()
    assert "Verified sources" not in result["response"]


def test_native_tool_interim_text_is_not_fed_back_as_answer_content():
    from services.ai_router import run_agent_turn

    calls = []
    tool_call = {"id": "call_research", "type": "function", "function": {"name": "web_search", "arguments": "{}"}}
    assistant_with_tool = {
        "role": "assistant",
        "content": "@analytics: SECRET_INTERIM_DRAFT",
        "tool_calls": [tool_call],
    }

    def fake_llm(messages, **kwargs):
        calls.append(messages)
        if len(calls) == 1:
            return assistant_with_tool, "Kizora Pro"
        return {"role": "assistant", "content": "<p>Verified answer.</p>"}, "Kizora Pro"

    with (
        patch("services.ai_router.run_web_search", return_value={"results": [], "grounded_block": ""}),
        patch("services.ai_router.analyze_market_asset", return_value={"ok": False}),
        patch("services.ai_router._execute_native_tool_calls", return_value=[(
            tool_call,
            "web_search",
            {},
            {"ok": True, "results": []},
        )]),
        patch("services.ai_router.call_llm_message", side_effect=fake_llm),
    ):
        run_agent_turn("latest gold market news", uid=94012, private_mode_override=True)

    assert "SECRET_INTERIM_DRAFT" not in str(calls[1])


def test_research_answer_is_rich_and_deduplicates_agent_labeled_paragraphs():
    from services.ai_router import _normalize_research_answer

    answer = (
        "@analytics: Mumbai 24K gold rate is ₹70,100 per 10 grams today."
        + chr(10) * 2
        + "@D3VSx, Mumbai 24K gold rate is ₹70,100 per 10 grams today."
    )
    formatted = _normalize_research_answer(
        answer,
        username="D3VSx",
        evidence="Mumbai 24K gold rate is ₹70,100 per 10 grams today.",
    )

    assert "@analytics" not in formatted and "@D3VSx" not in formatted
    assert formatted.count("₹70,100") == 1
    assert "<h3>" in formatted and "<p>" in formatted


def test_visible_business_profile_media_uses_partner_uid():
    from services.ai_router import _execute_tool

    seen = {}

    def fake_profile(username="", bot_token="", deep=True, known_uid=0):
        seen.update({"username": username, "known_uid": known_uid})
        return {
            "username": "@DpxDev07",
            "display_name": "Dpx",
            "profile_photo_file_ids": ["fid-1", "fid-2"],
            "profile_photo_file_id": "fid-1",
        }

    with patch("services.ai_router.inspect_telegram_profile", side_effect=fake_profile):
        result = _execute_tool(
            "inspect_telegram_profile",
            {"username": "@DpxDev07", "send_all": True},
            uid=8867554878,
            chat_id=8352,
            is_business=True,
            user_query="kizora send all pics of dpx",
            speaker_uid=8867554878,
            partner_uid_hint=8352,
        )

    assert seen["known_uid"] == 8352
    assert result["_image_urls"] == ["fid-1", "fid-2"]


def test_sticker_id_download_and_resend_use_only_replied_sticker():
    from types import SimpleNamespace
    import bot
    from services.tg_ui import extract_sticker_details

    sticker = SimpleNamespace(
        file_id="reusable-file-id",
        file_unique_id="unique-file-id",
        set_name="OwnerPack",
        emoji="",
        file_size=8,
        is_animated=False,
        is_video=False,
        file_name="",
    )
    msg = SimpleNamespace(
        chat=SimpleNamespace(id=94005),
        message_id=77,
        reply_to_message=SimpleNamespace(sticker=sticker),
        sticker=None,
        message_thread_id=None,
        business_connection_id=None,
    )
    details = extract_sticker_details(msg)
    with patch("bot.send_rich") as send_card:
        assert bot._handle_replied_sticker_request(msg, "sticker id", details) is True
    assert "reusable-file-id" in send_card.call_args.args[2]
    assert "unique-file-id" in send_card.call_args.args[2]
    assert "✨" not in send_card.call_args.args[2]

    with patch.object(bot.bot, "get_file", return_value=SimpleNamespace(file_path="stickers/a.webp")), patch.object(
        bot.bot, "download_file", return_value=b"sticker-bytes"
    ), patch.object(bot.bot, "send_document") as send_file:
        assert bot._handle_replied_sticker_request(msg, "download sticker", details) is True
    assert send_file.call_args.args[0] == 94005

    with patch("bot._api_call", return_value={"ok": True}) as api_call:
        assert bot._handle_replied_sticker_request(msg, "send sticker", details) is True
    assert api_call.call_args.args[1] == {
        "chat_id": 94005,
        "sticker": "reusable-file-id",
    }


def test_dynamic_buttons_dm_contact_finder_topics_tags_and_thread_isolation():
    from services.ai_router import _execute_tool
    from services.tg_ui import buttons_from_tool_specs, create_topic

    # 1. Exact Model Catalog toggles via manage_settings(action='show_models')
    m_res = _execute_tool("manage_settings", {"action": "show_models"}, uid=8063, chat_id=8063)
    m_btns = m_res.get("_ui_buttons", [])
    labels = [b["text"] for b in m_btns]
    assert any("Kizora Pro" in x for x in labels)
    assert any("Kizora Flash" in x for x in labels)
    assert any("Kizora Code" in x for x in labels)
    assert not any("Smart" in x for x in labels)
    assert any(b.get("callback_data") == "set_model_auto:fast" for b in m_btns)

    # 2. Prompt-backed dynamic buttons mint real kact_* DB tokens
    mk = buttons_from_tool_specs([{"text": "Switch Hindi", "prompt": "reply in hindi", "style": "primary"}], uid=8063)
    cb = mk["inline_keyboard"][0][0]["callback_data"]
    assert cb.startswith("kact_")
    tok_data = db_mod.sync_get_action_token(cb)
    assert tok_data and tok_data["action"] == "run_prompt" and tok_data["prompt"] == "reply in hindi"

    # 3. find_dm_contacts discovers matching Dev contacts & generates clickable send buttons
    db_mod.sync_save_tg_account(8063, username="D3VSx", first_name="Dev", business_conn_id="bconn_dev")
    db_mod.sync_log_chat_message(551100, 551100, "︎ㅤㅤ⏤ 𝐃 ꫀ ꪜ ↝", "user", "hi", is_business=True, business_conn_id="bconn_dev")
    db_mod.sync_log_chat_message(552200, 552200, "Dev Patel", "user", "yo", is_business=False)
    dm_res = _execute_tool("find_dm_contacts", {"name_query": "dev", "message_text": "Hey Dev!"}, uid=8063, chat_id=8063)
    assert len(dm_res["matches"]) >= 2
    dm_cb = dm_res["_ui_buttons"][0]["callback_data"]
    assert dm_cb.startswith("kact_")
    dm_act = db_mod.sync_get_action_token(dm_cb)
    assert dm_act and dm_act["action"] == "send_dm" and dm_act["text"] == "Hey Dev!"

    # 4. Topic tags, icons, and strict thread_id=0 vs topic isolation
    with patch("services.tg_ui.premium_emojis_enabled", return_value=False), patch(
        "services.tg_ui._api_call",
        return_value={"ok": True, "result": {"message_thread_id": 88, "name": "[Code] API Fixes"}},
    ) as topic_api:
        t_res = create_topic(8063, "API Fixes", icon_key="code", tag="Code")
    assert t_res["ok"] and t_res["tag"] == "Code" and t_res["icon_key"] == ""
    assert "icon_custom_emoji_id" not in topic_api.call_args.args[1]
    assert len(db_mod.sync_list_topics_meta(8063)) == 1

    db_mod.sync_log_chat_message(8063, 8063, "Dev", "user", "main chat msg", thread_id=0, is_business=False)
    db_mod.sync_log_chat_message(8063, 8063, "Dev", "user", "topic 88 msg", thread_id=88, is_business=False)
    assert [r["text"] for r in db_mod.sync_get_recent_chat_context(8063, thread_id=0)] == ["main chat msg"]
    assert [r["text"] for r in db_mod.sync_get_recent_chat_context(8063, thread_id=88)] == ["topic 88 msg"]

    # 5. Animated screen effects (message_effect_id) + clean sanitization
    from services.ai_router import _extract_effect_key, _sanitize_model_output
    from services.tg_ui import MESSAGE_EFFECTS, resolve_effect_id, send_rich

    assert resolve_effect_id("party") == MESSAGE_EFFECTS["party"]
    assert resolve_effect_id("congrats") == "5046509860389126442"
    assert _extract_effect_key('<effect key="party"/> Connected!') == "party"
    assert _sanitize_model_output('<effect key="party"/> Connected!') == "Connected!"

    sent_payloads = []
    def _fake_api(method, payload):
        sent_payloads.append(dict(payload))
        return {"ok": True, "result": {"message_id": 77}}
    with patch("services.tg_ui._api_call", side_effect=_fake_api):
        send_rich(None, 8063, "Congrats!", effect_key="party")
    assert "message_effect_id" not in sent_payloads[0]


def test_thinking_in_place_edit_and_market_technicals():
    from services.market_analytics import (
        compute_technical_indicators,
        format_grounded_market_block,
        is_market_quote_request,
        needs_market_analysis,
        render_technical_chart_png,
        wants_chart_image,
    )
    from services.tg_ui import AnimatedThinkingCard, pick_question_theme, should_show_thinking

    assert should_show_thinking("give analytic chart") is True
    assert should_show_thinking("technical read on GRAM TON") is True
    assert is_market_quote_request("i want gram rate") is True
    assert is_market_quote_request("ton") is True
    assert is_market_quote_request("technical chart for ton") is False
    assert is_market_quote_request("latest TON news") is False
    assert is_market_quote_request("explain TON price") is False
    assert pick_question_theme("TON price")["icon_key"] == "ton"
    assert needs_market_analysis("give analytic chart", history=[{"role": "assistant", "content": "TON (GRAM) is at $0.77"}]) is True
    assert wants_chart_image("give analytic chart") is True

    # Synthetic realistic 60-day downtrend OHLCV series
    candles = []
    p = 1.25
    for i in range(60):
        o = p
        p = max(0.55, p * (0.992 if i < 55 else 1.004))
        candles.append({
            "ts": 1790000000 + i * 86400,
            "open": o,
            "high": max(o, p) * 1.015,
            "low": min(o, p) * 0.985,
            "close": p,
            "volume": 5_000_000.0 if i < 58 else 2_000_000.0,
            "quote_volume": p * (5_000_000.0 if i < 58 else 2_000_000.0),
        })

    tech = compute_technical_indicators(candles, live_price=p)
    assert tech["candles_count"] == 60
    assert len(tech["ma_table"]) >= 4
    assert tech["adx"]["adx"] > 0
    assert 0 <= tech["rsi"]["rsi14"] <= 100
    assert "dif" in tech["macd"] and "dea" in tech["macd"] and "hist" in tech["macd"]
    assert tech["bollinger"]["lower"] < tech["bollinger"]["mid"] < tech["bollinger"]["upper"]
    assert tech["pivots"]["s1"] < tech["pivots"]["p"] < tech["pivots"]["r1"]
    assert abs(tech["volume_ratio_20d"] - 0.40) < 0.1

    sample_meta = {
        "ok": True,
        "symbol": "GRAM",
        "name": "GRAM (formerly TON)",
        "currency": "USD",
        "price_usd": p,
        "price_inr": p * 92.4,
        "usd_inr_rate": 92.4,
        "change_24h_pct": -1.7,
        "change_7d_pct": -4.0,
        "change_30d_pct": -29.0,
        "change_1y_pct": -52.0,
        "candle_source": "Binance Spot (GRAMUSDT)",
        "technicals": tech,
        "sources": [{"name": "CoinGecko", "url": "https://www.coingecko.com/en/coins/the-open-network"}],
        "as_of_utc": "2026-12-14 08:00 UTC",
        "unconnected_account_note": "Private exchange perp funding/OI unavailable without account connection.",
    }
    block = format_grounded_market_block(sample_meta)
    assert "VERIFIED LIVE MARKET & TECHNICAL DATA" in block
    assert "Private exchange perp funding/OI unavailable" in block

    png = render_technical_chart_png(sample_meta, candles)
    assert png and png[:4] == b"\x89PNG"

    # Thinking status uses one concise draft and updates only when the stage changes.
    calls = []
    def _fake_tg(method, payload):
        calls.append((method, dict(payload)))
        return {"ok": True, "result": {"message_id": 901}}

    with patch("services.tg_ui._api_call", side_effect=_fake_tg):
        card = AnimatedThinkingCard(None, 8063, reply_to=55, enabled=True)
        card.start("Analyzing live market data...")
        card.update("Web search: GRAM TON · 8 sources")
        card.stream_finish("<h3>Technical Read on GRAM</h3><p>Verified analysis.</p>")

    methods = [m for m, _ in calls]
    assert methods[0] == "sendRichMessageDraft"
    assert "<tg-thinking>" in calls[0][1]["rich_message"]["html"]
    assert "1s" not in calls[0][1]["rich_message"]["html"]
    # No half-chopped plain_preview ('▌') should be emitted in draft before full rich answer
    assert not any("▌" in str(p.get("rich_message", {}).get("html", "")) for _, p in calls)
    assert methods[-1] == "sendRichMessage"
    assert "Technical Read on GRAM" in calls[-1][1]["rich_message"]["html"]

    # Plural "Send mine pics" must resolve self-profile AND deliver all profile photos (not just 1)
    mock_prof = {
        "username": "@xorib", "display_name": "KHUSHI", "bio": "", "has_photo": True,
        "total_profile_photos": 3, "profile_photo_file_id": "fid_1",
        "profile_photo_file_ids": ["fid_1", "fid_2", "fid_3"], "video_url": "",
    }
    with patch("services.ai_router.inspect_telegram_profile", return_value=mock_prof), \
         patch("services.ai_router.call_llm_message", return_value=({"content": "<h3>Your Profile Photos</h3><p>Sent all 3 photos.</p>"}, "Kizora Pro")):
        from services.ai_router import run_agent_turn
        res_pics = run_agent_turn("Send mine pics", uid=8867, first_name="KHUSHI", username="xorib", chat_id=8867)
    assert len(res_pics["images"]) == 3

    # Generated button validation: fake callback_data becomes working kact_ token; bare URL normalized
    from services.tg_ui import buttons_from_tool_specs
    kb = buttons_from_tool_specs([
        {"text": "Show Technicals", "callback_data": "kizora_invented_cb", "style": "primary"},
        {"text": "Open Channel", "url": "t.me/kizoraai"},
    ], uid=8867)
    row0 = kb["inline_keyboard"][0]
    assert row0[0]["callback_data"].startswith("kact_")
    assert row0[1]["url"] == "https://t.me/kizoraai"

    # Reply-based addressing without typing "kizora" (sender_business_bot + DB assistant log match)
    import bot as bot_mod
    from types import SimpleNamespace
    bot_id, _ = (9111598464, "kizoraai")
    with patch.object(bot_mod, "_get_bot_identity", return_value=(bot_id, "kizoraai")):
        biz_reply_msg = SimpleNamespace(
            chat=SimpleNamespace(id=5566),
            reply_to_message=SimpleNamespace(
                from_user=SimpleNamespace(id=8063),
                sender_business_bot=SimpleNamespace(id=bot_id),
                text="Here is the chart",
            ),
        )
        assert bot_mod._is_kizora_addressed(biz_reply_msg, "aur details do") is True

        db_mod.sync_log_chat_message(5567, 0, "Kizora AI", "assistant", "<b>TON Spot Price: $0.77</b>", is_business=True)
        hist_reply_msg = SimpleNamespace(
            chat=SimpleNamespace(id=5567),
            reply_to_message=SimpleNamespace(from_user=SimpleNamespace(id=8063), text="TON Spot Price: $0.77"),
        )
        assert bot_mod._is_kizora_addressed(hist_reply_msg, "target kya hai") is False

    # Universal Stars invoice dispatch (works in Bot PM + Business PM via create_invoice_link)
    with patch.object(bot_mod.bot, "create_invoice_link", return_value="https://t.me/$fake_stars_link"), \
         patch.object(bot_mod.bot, "send_invoice", return_value=True):
        ok_dm, _ = bot_mod._dispatch_stars_invoice(8867, 8867, "plan_pro")
        assert ok_dm is True
        sent_biz = []
        with patch("bot.send_rich", side_effect=lambda *a, **kw: sent_biz.append(kw)):
            ok_biz, inv_u = bot_mod._dispatch_stars_invoice(5566, 8867, "plan_pro", business_connection_id="bconn_1")
        assert ok_biz is True and inv_u == "https://t.me/$fake_stars_link" and len(sent_biz) == 1

    grp_calls = []
    with patch("services.tg_ui._api_call", side_effect=lambda m, p: grp_calls.append((m, dict(p))) or {"ok": True, "result": {"message_id": 902}}):
        gcard = AnimatedThinkingCard(None, -10012345, reply_to=56, enabled=True)
        gcard.start("Checking @d3vsx...")
        gcard.update("Writing the answer...")
        gcard.stream_finish("<h3>Group Read</h3><p>Rich group HTML.</p>")

    assert grp_calls[0][0] == "sendRichMessage"
    assert "<tg-thinking>" not in grp_calls[0][1]["rich_message"]["html"]
    assert grp_calls[-1][0] == "editMessageText"
    assert "Group Read" in grp_calls[-1][1]["rich_message"]["html"]

    # Account PM counting & username UID resolution + follow-up profile inspection
    db_mod.sync_save_tg_account(9901, username="DevTestUser", first_name="Dev", business_conn_id="bconn_9901")
    db_mod.sync_log_chat_message(7711, 7711, "Alice", "user", "hey", is_business=True, business_conn_id="bconn_9901")
    assert db_mod.sync_lookup_uid_by_username("@devtestuser") == 9901
    pm_stats = db_mod.sync_list_account_pms(owner_uid=9901)
    assert pm_stats["business_connected"] is True
    assert pm_stats["total_business_pms"] >= 1
    assert pm_stats["pm_definitions"]["business"].startswith("External DMs")
    assert pm_stats["personal_inbox_available"] is False
    assert pm_stats["personal_inbox_count"] is None
    assert "not zero" in pm_stats["limitation_note"]

    # Rich HTML preservation: <tg-thinking> stripped from sendRichMessage, force_rich_only fallback keeps rich via delete+sendRichMessage
    from services.ai_router import _compact_history_turns, _shrink_messages_for_413
    from services.tg_ui import send_rich
    rich_calls = []
    def _fake_rich_then_fail_edit(method, payload):
        rich_calls.append((method, dict(payload)))
        if method == "sendRichMessage":
            return {"ok": True, "result": {"message_id": 950}}
        if method == "editMessageText":
            return {"ok": False, "description": "Bad Request: rich edit unsupported"}
        return {"ok": True}

    with patch("services.tg_ui._api_call", side_effect=_fake_rich_then_fail_edit):
        c2 = AnimatedThinkingCard(None, -100999, reply_to=77, enabled=True)
        c2.start("Checking @d3vsx...")
        assert "<tg-thinking>" not in rich_calls[0][1]["rich_message"]["html"]
        c2.stream_finish("<h3><tg-emoji emoji-id=\"6125069714277278817\">✨</tg-emoji> Result</h3><table bordered striped><tr><th>K</th><td>V</td></tr></table>")

    assert any(m == "deleteMessage" for m, _ in rich_calls)
    assert rich_calls[-1][0] == "sendRichMessage"
    assert "<table bordered striped>" in rich_calls[-1][1]["rich_message"]["html"]

    comp = _compact_history_turns([{"role": "assistant", "content": "<table bordered striped><tr><td>" + ("x" * 900) + "</td></tr></table>"}])
    assert len(comp) == 1 and len(comp[0]["content"]) < 450 and "<table" not in comp[0]["content"]
    shrunk = _shrink_messages_for_413([{"role": "system", "content": "S" * 6000}] + [{"role": "user", "content": "u"}] * 7)
    assert len(shrunk) <= 6 and len(shrunk[0]["content"]) < 5300

    from services.tg_ui import sanitize_rich_html
    md_sample = "### Channels\n| Name | Subs |\n|---|---|\n| @devoraix | 1730 |\n- item one\n- item two"
    rich_out = sanitize_rich_html(md_sample)
    assert "<h3>Channels</h3>" in rich_out
    assert "<table bordered striped><tr><th>Name</th><th>Subs</th></tr><tr><td>@devoraix</td><td>1730</td></tr></table>" in rich_out
    assert "<ul><li>item one</li><li>item two</li></ul>" in rich_out

    # Atomic webhook update deduplication prevents duplicate retries on slow queries
    assert db_mod.sync_claim_webhook_update(888001) is True
    assert db_mod.sync_claim_webhook_update(888001) is False

    from fastapi.testclient import TestClient
    import importlib
    cgpt = importlib.import_module("c-gpt")
    wclient = TestClient(cgpt.app)
    with patch("bot.bot.process_new_updates") as mock_proc:
        r_dup1 = wclient.post("/api/telegram/webhook", json={"update_id": 888002})
        r_dup2 = wclient.post("/api/telegram/webhook", json={"update_id": 888002})
        assert r_dup1.status_code == 200 and r_dup2.status_code == 200
        assert r_dup2.json().get("dedup") is True
        assert mock_proc.call_count == 1

    # _shrink_messages_for_413 keeps grounded live market block intact
    shrunk_live = _shrink_messages_for_413([
        {"role": "system", "content": ("X" * 4500) + "\n\nVERIFIED LIVE MARKET DATA\nGRAM=$0.77 ADX=44.4\n" + ("Y" * 1000)},
        {"role": "user", "content": "hi"},
    ])
    assert "VERIFIED LIVE MARKET DATA" in shrunk_live[0]["content"]


def test_image_generation_uses_thinking_card_in_active_topic():
    from types import SimpleNamespace
    from unittest.mock import MagicMock
    import bot as bot_mod

    msg = SimpleNamespace(
        from_user=SimpleNamespace(id=9202),
        chat=SimpleNamespace(id=-1009202),
        text="/img a blue mountain",
        message_id=41,
        message_thread_id=73,
    )
    card = MagicMock()
    card_type = MagicMock(return_value=card)
    with (
        patch.object(bot_mod, "AnimatedThinkingCard", card_type),
        patch.object(bot_mod, "sync_check_img_limit", return_value=True),
        patch.object(
            bot_mod,
            "api_image",
            return_value={"status": "success", "bytes": b"image", "filename": "mountain.webp"},
        ),
        patch.object(bot_mod, "sync_set_last_msg"),
        patch.object(bot_mod, "_telegram_media_caption", side_effect=lambda text: text),
        patch.object(bot_mod.bot, "send_photo") as send_photo,
    ):
        bot_mod.cmd_img(msg)

    card_type.assert_called_once_with(
        bot_mod.bot,
        msg.chat.id,
        reply_to=msg.message_id,
        message_thread_id=msg.message_thread_id,
        icon_key="art",
    )
    card.start.assert_called_once_with("Creating your image...", icon_key="art")
    card.stream_finish.assert_called_once_with(
        "<b>Image generated.</b> See the attachment below."
    )
    assert send_photo.call_args.kwargs["message_thread_id"] == msg.message_thread_id


def test_off_topic_discipline_premium_emojis_and_guest_calls():
    from types import SimpleNamespace
    from services.ai_router import _execute_tool
    from services.tg_ui import AI_EMOJIS, buttons_from_tool_specs, create_topic, upgrade_emojis_to_premium
    import bot as bot_mod

    # 1. Unrequested topic creation is blocked so ordinary questions stay cleanly in Off-topic
    with patch("services.tg_ui.create_topic") as mock_create:
        res_off = _execute_tool(
            "manage_topic",
            {"action": "create", "name": "TON Price", "tag": "Crypto"},
            uid=8801,
            chat_id=8801,
            message_thread_id=None,
            user_query="ton rate today",
        )
        assert res_off.get("ok") is False and res_off.get("kept_off_topic") is True
        res_project = _execute_tool(
            "manage_topic",
            {"action": "create", "name": "New Workspace", "tag": "Work"},
            uid=8801,
            chat_id=8801,
            message_thread_id=None,
            user_query="new project: prepare a dashboard",
        )
        assert res_project.get("kept_off_topic") is True
        res_missing_context = _execute_tool(
            "manage_topic",
            {"action": "create", "name": "Unrequested", "tag": ""},
            uid=8801,
            chat_id=8801,
            user_query="",
        )
        assert res_missing_context.get("kept_off_topic") is True
        res_reported_issue = _execute_tool(
            "manage_topic",
            {"action": "create", "name": "All Chat", "tag": ""},
            uid=8801,
            chat_id=-1008801,
            message_thread_id=1,
            user_query="When I chat in All, it immediately creates a new topic.",
        )
        assert res_reported_issue.get("kept_off_topic") is True
        res_quoted_request = _execute_tool(
            "manage_topic",
            {"action": "create", "name": "TON Lab", "tag": "Crypto"},
            uid=8801,
            chat_id=-1008801,
            message_thread_id=1,
            user_query='[Replying to Kizora: "create a new topic for TON"]\ncomplete source',
        )
        assert res_quoted_request.get("kept_off_topic") is True
        res_indirect_request = _execute_tool(
            "manage_topic",
            {"action": "create", "name": "TON Lab", "tag": "Crypto"},
            uid=8801,
            chat_id=-1008801,
            message_thread_id=1,
            user_query="I wonder if you can create a new topic for TON.",
        )
        assert res_indirect_request.get("kept_off_topic") is True
        res_negated = _execute_tool(
            "manage_topic",
            {"action": "create", "name": "Unwanted", "tag": ""},
            uid=8801,
            chat_id=-1008801,
            message_thread_id=1,
            user_query="Please don't create a new topic.",
        )
        assert res_negated.get("kept_off_topic") is True
        assert mock_create.call_count == 0

    # Explicit request still creates topic with verified Topics sticker ID
    topic_calls = []
    with patch("services.tg_ui._api_call", side_effect=lambda m, p: topic_calls.append((m, dict(p))) or {"ok": True, "result": {"message_thread_id": 505, "name": "[Crypto] TON Lab"}}):
        res_on = _execute_tool(
            "manage_topic",
            {"action": "create", "name": "TON Lab", "tag": "Crypto"},
            uid=8801,
            chat_id=8801,
            message_thread_id=None,
            user_query="create a new topic for TON Lab",
        )
        assert res_on.get("ok") is True and res_on.get("message_thread_id") == 505
        assert "icon_custom_emoji_id" not in topic_calls[0][1]

    topic_fallback_calls = []
    def _topic_create(method, payload):
        topic_fallback_calls.append((method, dict(payload)))
        return {"ok": True, "result": {"message_thread_id": 506, "name": payload["name"]}}
    with patch("services.tg_ui._api_call", side_effect=_topic_create):
        fallback_topic = create_topic(8801, "Code Notes", icon_key="code")
    assert fallback_topic["ok"]
    assert len(topic_fallback_calls) == 1
    assert topic_fallback_calls[0][1]["name"] == "Code Notes"

    # 2. Expanded curated Telegram Premium emoji upgrader upgrades headings cleanly without touching <code>
    sample_html = '<h3>📈 Market Brief</h3><p>🔥 Strong trend! <code>📈</code></p><tg-emoji emoji-id="6125069714277278817">✨</tg-emoji>'
    upgraded = upgrade_emojis_to_premium(sample_html)
    assert '<tg-emoji emoji-id="5350305691942788490">📈</tg-emoji>' in upgraded
    assert '<tg-emoji emoji-id="5312241539987020022">🔥</tg-emoji>' in upgraded
    assert "<code>📈</code>" in upgraded
    kb_auto = buttons_from_tool_specs([{"text": "Weekly Chart", "prompt": "give weekly chart", "style": "primary"}], uid=8801)
    assert kb_auto["inline_keyboard"][0][0]["icon_custom_emoji_id"] == "5350305691942788490"

    # 3. Direct @KizoraAi guest_message + inline_message_id callback roundtrip
    with patch.object(bot_mod, "_get_bot_identity", return_value=(9111598464, "KizoraAi")):
        assert bot_mod._strip_kizora_mention("@KizoraAi check iflexvault.pro") == "check iflexvault.pro"

    from fastapi.testclient import TestClient
    import importlib
    cgpt = importlib.import_module("c-gpt")
    wclient = TestClient(cgpt.app)
    api_calls = []

    def fake_api(method, payload):
        api_calls.append((method, dict(payload)))
        if method == "answerGuestQuery":
            return {"ok": True, "result": {"inline_message_id": "inl_guest_77"}}
        return {"ok": True, "result": True}

    with patch("services.tg_ui._api_call", side_effect=fake_api), \
         patch("services.ai_router.call_llm_message", return_value=({"content": "<h3>🔥 Guest OK</h3><p>Verified direct chat reply.</p>"}, "Kizora Pro")):
        r_guest = wclient.post("/api/telegram/webhook", json={
            "update_id": 888901,
            "guest_message": {
                "message_id": 12,
                "guest_query_id": "gq_test_123",
                "from": {"id": 8867, "is_bot": False, "first_name": "KHUSHI", "username": "xorib"},
                "chat": {"id": -100777, "type": "supergroup"},
                "text": "@KizoraAi explain Telegram topics",
            },
        })
    assert r_guest.status_code == 200
    assert any(m == "answerGuestQuery" for m, _ in api_calls)
    assert any(m == "editMessageText" and p.get("inline_message_id") == "inl_guest_77" and "Guest OK" in str(p.get("rich_message", {}).get("html", "")) for m, p in api_calls)

    # 4. Bot API 10.4 send_ephemeral_rich + Bot API 10.0 getUserPersonalChatMessages
    from services.tg_ui import send_ephemeral_rich
    from services.web_search_skill import inspect_telegram_profile
    eph_calls = []
    with patch("services.tg_ui._api_call", side_effect=lambda m, p: eph_calls.append((m, dict(p))) or {"ok": True, "result": {"message_id": 1}}):
        send_ephemeral_rich(
            None,
            "cbq_grp_99",
            "<h3>💎 Private Wallet</h3>",
            chat_id=-100777,
            message_thread_id=42,
            reply_to=55,
        )
    assert eph_calls[0][0] == "sendRichMessage"
    assert eph_calls[0][1]["ephemeral_message_parameters"]["callback_query_id"] == "cbq_grp_99"
    assert eph_calls[0][1]["message_thread_id"] == 42
    assert eph_calls[0][1]["reply_parameters"]["message_id"] == 55

    plans_html = bot_mod._build_plans_text("pro")
    assert "🧠" not in plans_html
    assert "50 XTR" in plans_html and "150 XTR" in plans_html
    expected_plan_icons = ["sparkle", "crown", "trophy", "coin"]
    with patch("services.tg_ui.premium_emojis_enabled", return_value=True):
        plan_rows = bot_mod._stars_store_markup()["inline_keyboard"]
    assert [
        row[0]["icon_custom_emoji_id"] for row in plan_rows[:-1]
    ] == [AI_EMOJIS[key][0] for key in expected_plan_icons]

    api_calls = []
    with (
        patch.object(bot_mod, "_use_direct_in_process", return_value=False),
        patch.object(bot_mod, "sync_get_user_persona", return_value="default"),
        patch.object(bot_mod, "_h", return_value={}),
        patch.object(
            bot_mod.requests,
            "post",
            side_effect=lambda url, **kwargs: api_calls.append((url, kwargs))
            or SimpleNamespace(status_code=200, json=lambda: {"status": "success"}),
        ),
    ):
        bot_mod.api_chat("Continue here", 8801, chat_id=-1008801, message_thread_id=42)
    assert api_calls[0][1]["json"]["message_thread_id"] == 42

    def fake_http_get(url, **kw):
        if "t.me/" in url:
            return SimpleNamespace(status_code=200, text='<div class="tgme_page_title">KHUSHI</div><div class="tgme_page_description">Channel</div>')
        if "getChat" in url:
            return SimpleNamespace(json=lambda: {"ok": True, "result": {"id": 8867, "type": "private", "username": "xorib", "personal_chat": {"title": "Eeden"}}})
        if "getUserPersonalChatMessages" in url:
            return SimpleNamespace(json=lambda: {"ok": True, "result": [{"text": "Post 1 from personal channel"}]})
        return SimpleNamespace(json=lambda: {"ok": False})

    with patch("services.web_search_skill._HTTP.get", side_effect=fake_http_get):
        prof = inspect_telegram_profile("xorib", bot_token="fake_tok", deep=False, known_uid=8867)
    assert prof["telegram_api"]["personal_chat_recent_posts"] == ["Post 1 from personal channel"]

    # 5. Business PM "Who I am" resolves speaker_uid (not owner uid) + web search + minimal_mode thinking
    from services.ai_router import run_agent_turn
    from services.tg_ui import AnimatedThinkingCard
    seen_prof_args = []
    seen_web_q = []

    def fake_prof(handle, *a, **kw):
        seen_prof_args.append((handle, a, kw))
        return {"username": f"@{handle}", "display_name": "Dev", "bio": "Owner @iflexvault", "bio_handles": ["@iflexvault"]}

    def fake_ws(q, max_results=6):
        seen_web_q.append(q)
        return {"results": [{"title": "iFlexVault", "url": "https://iflexvault.pro"}], "grounded_block": "iFlexVault live"}

    with patch("services.ai_router.inspect_telegram_profile", side_effect=fake_prof), \
         patch("services.ai_router.run_web_search", side_effect=fake_ws), \
         patch("services.ai_router.call_llm_message", return_value=({"content": "<h3>Profile</h3><p>Dev</p>"}, "Kizora Pro")):
        res_who = run_agent_turn(
            "Who I am",
            uid=8867,
            first_name="Dev",
            username="D3VSx",
            chat_id=8063,
            business_chat_only=True,
            speaker_uid=8063,
        )
    assert res_who["status"] == "success"
    assert "inspect_telegram_profile" in res_who["tools_used"]
    assert "web_search" in res_who["tools_used"]
    assert seen_prof_args and seen_prof_args[0][0] == "D3VSx" and seen_prof_args[0][1][2] == 8063
    assert seen_web_q and "D3VSx" in seen_web_q[0]

    min_card = AnimatedThinkingCard(None, 8063, business_connection_id="bc_1", enabled=True, minimal_mode=True)
    with patch("services.tg_ui._api_call", return_value={"ok": True, "result": {"message_id": 701}}):
        min_card.start("Inspecting secret tool...")
        assert "Working on it..." in min_card._render_thinking_html(draft_mode=False)
        assert "secret tool" not in min_card._render_thinking_html(draft_mode=False)
        min_card.update("Another internal step")
        assert len(min_card._stages) == 1


def test_pm_counting_across_reconnects_crm_storage_and_identity_isolation():
    from services.ai_router import _execute_tool, run_agent_turn
    from services.memory_service import build_memory_context, save_owner_business_snapshot

    # Owner saves business memory + client CRM tracking works even when business_conn_id changes
    save_owner_business_snapshot(9501, {"username": "@ownerbiz", "bio": "API & UPI gateway", "bio_links": ["iflexvault.pro"], "bio_handles": ["@BotXCore"]})
    owner_mem = build_memory_context(9501, "business", chat_id=9501, chat_only=False)
    assert "iflexvault.pro" in owner_mem

    db_mod.sync_save_tg_account(9501, username="ownerbiz", first_name="Khushi", business_conn_id="conn_old")
    db_mod.sync_log_chat_message(7701, 7701, "Payal", "user", "Need API payment rate", is_business=True, business_conn_id="conn_old", owner_uid=9501, chat_title="Payal")
    db_mod.sync_upsert_business_client_meta(9501, 7701, "Payal", "Need API payment rate", partner_username="payal_u", conn_id="conn_old")
    db_mod.sync_add_client_business_fact(9501, 7701, "Client need: API payment rates", max_facts=25)
    # Reconnect Business with a brand-new connection ID
    db_mod.sync_save_tg_account(9501, username="ownerbiz", first_name="Khushi", business_conn_id="conn_new")

    pm_stats = db_mod.sync_list_account_pms(owner_uid=9501, limit=10)
    assert pm_stats["total_business_pms"] >= 1
    assert pm_stats["contacts"][0]["name"] == "Payal"
    assert "Payments & Pricing" in pm_stats["contacts"][0].get("topics", [])

    # "kitne pms aaye hai" auto-runs find_dm_contacts for owner
    with patch("services.ai_router.call_llm_message", return_value=({"content": "<h3>PMs</h3><p>1 active PM</p>"}, "Kizora Pro")):
        res_pms = run_agent_turn("kitne pms aaye hai", uid=9501, first_name="Khushi", username="ownerbiz", chat_id=9501)
    assert "find_dm_contacts" in res_pms["tools_used"]

    # External speaker cannot read owner's private inbox or send DMs as owner
    blocked = _execute_tool("find_dm_contacts", {"action": "list_pms"}, uid=9501, chat_id=7701, speaker_uid=7701)
    assert "error" in blocked

    # Owner can read client chat & talk directly via send_now
    rd = _execute_tool("find_dm_contacts", {"action": "read_chat", "name_query": "Payal"}, uid=9501, chat_id=9501, speaker_uid=9501)
    assert rd["ok"] is True and rd["recent_messages"] == []
    assert rd["business_facts"] == ["Client need: API payment rates"]
    with patch("services.tg_ui.send_rich") as mock_send:
        sn = _execute_tool("find_dm_contacts", {"action": "send_now", "name_query": "Payal", "message_text": "Hello Payal, sharing API rates!"}, uid=9501, chat_id=9501, speaker_uid=9501)
    assert sn["ok"] is True and sn["sent_to"] == "Payal" and mock_send.call_count == 1

    # Channel posts via rich_message + stickers + follow-up "send all posts" + leading space-emoji strip + @bot resolve
    from types import SimpleNamespace
    from services.tg_ui import strip_leading_emojis
    from services.web_search_skill import fetch_channel_posts

    assert strip_leading_emojis("🙂 I've looked for that") == "I've looked for that"

    def fake_ch_get(url, **kw):
        if "t.me/s/" in url:
            return SimpleNamespace(status_code=200, url="https://t.me/oureeden", text="")
        if "getUserPersonalChatMessages" in url:
            return SimpleNamespace(json=lambda: {
                "ok": True,
                "result": [
                    {"message_id": 5, "date": 1794469996, "rich_message": {"blocks": [{"type": "video", "video": {"file_id": "vid_post_5", "duration": 21}}, {"type": "pullquote", "text": "This Song"}]}},
                    {"message_id": 6, "date": 1796527851, "sticker": {"file_id": "st_post_6", "emoji": "🐱", "is_video": True}},
                ],
            })
        return SimpleNamespace(json=lambda: {"ok": False})

    with patch("services.web_search_skill._HTTP.get", side_effect=fake_ch_get):
        posts, media = fetch_channel_posts("oureeden", bot_token="tok", known_uid=8867)
    assert len(posts) == 2 and "This Song" in posts[0]["text"]
    assert any(m["kind"] == "video" and m["file_id"] == "vid_post_5" for m in media)
    assert any(m["kind"] == "sticker" and m["file_id"] == "st_post_6" for m in media)

    # Follow-up "send all posts" inspects @oureeden from history and attaches channel videos & stickers
    with patch("services.ai_router.inspect_telegram_profile", return_value={"username": "@oureeden", "channel_posts": posts, "channel_media": media}), \
         patch("services.ai_router.call_llm_message", return_value=({"content": "<h3>Channel Posts</h3><p>Sent all posts.</p>"}, "Kizora Pro")):
        res_posts = run_agent_turn(
            "send all posts",
            uid=9501,
            history=[{"role": "user", "content": "View the latest posts from @oureeden"}],
        )
    assert any(v["url"] == "vid_post_5" for v in res_posts["videos"])
    assert "st_post_6" in res_posts["stickers"]

    # Sending message to @BilliMusicRobot resolves via getChat and returns working prefilled deep-link fallback if Bot API blocks direct send
    with patch("services.ai_router._HTTP.get", return_value=SimpleNamespace(json=lambda: {"ok": True, "result": {"id": 8929948747, "first_name": "Billi Music"}})), \
         patch("services.tg_ui._api_call", return_value={"ok": False, "description": "Forbidden: bots can't send messages to bots"}):
        bot_dm = _execute_tool("find_dm_contacts", {"action": "send_now", "name_query": "@BilliMusicRobot", "message_text": "hello test"}, uid=9501, chat_id=9501, speaker_uid=9501)
    assert bot_dm.get("resolved_handle") == "@BilliMusicRobot"
    assert bot_dm["_ui_buttons"][0]["url"].startswith("https://t.me/BilliMusicRobot?text=")

    # Multi-owner PM privacy isolation: 9601 must NOT see 9501's Business PMs or Bot PMs
    db_mod.sync_save_tg_account(9601, username="devbiz", first_name="Dev", business_conn_id="conn_9601")
    db_mod.sync_log_chat_message(7702, 9601, "Dev", "user", "hi inside 9501 biz", is_business=True, business_conn_id="conn_old")
    db_mod.sync_log_chat_message(9501, 9501, "Khushi", "user", "secret bot dm", is_business=False)
    db_mod.sync_log_chat_message(8352, 8352, "ClientX", "user", "hey dev", is_business=True, business_conn_id="conn_9601", owner_uid=9601, chat_title="ClientX")
    dev_pms = db_mod.sync_list_account_pms(owner_uid=9601, limit=10)
    assert dev_pms["total_business_pms"] == 1
    assert dev_pms["total_other_pms"] == 0
    assert dev_pms["contacts"][0]["chat_id"] == 8352

    # Searching/listing PMs NEVER generates accidental "Hey!" send_dm buttons AND strips leaked tool syntax
    from services.ai_router import _sanitize_model_output
    pm_list_tool = _execute_tool("find_dm_contacts", {"action": "list_pms"}, uid=9601, chat_id=9601, speaker_uid=9601)
    assert pm_list_tool["_ui_buttons"][0]["text"].startswith("Open: ")
    tok_open = db_mod.sync_get_action_token(pm_list_tool["_ui_buttons"][0]["callback_data"])
    assert tok_open["action"] == "run_prompt" and tok_open.get("text") is None

    leaked = '<h3>PM Overview</h3><footer>Use <code>find_dm_contacts(action="read_chat", target_chat_id=CHAT_ID)</code> to view.</footer>'
    cleaned = _sanitize_model_output(leaked)
    assert "find_dm_contacts" not in cleaned and "CHAT_ID" not in cleaned

    # "who is he kizora" in Business DM resolves partner_uid_hint automatically
    seen_p_ids = []
    with patch("services.ai_router.inspect_telegram_profile", side_effect=lambda h, tok, deep, k=0: seen_p_ids.append(k) or {"username": "id:8352", "display_name": "ClientX"}), \
         patch("services.ai_router.call_llm_message", return_value=({"content": "<h3>Profile</h3><p>ClientX</p>"}, "Kizora Pro")):
        run_agent_turn("who is he kizora", uid=9601, chat_id=8352, business_chat_only=True, speaker_uid=9601, partner_uid_hint=8352)
    assert 8352 in seen_p_ids


def test_group_and_supergroup_handling(monkeypatch):
    import telebot
    from unittest.mock import MagicMock, patch
    import models.db as db_mod
    import services.tg_ui as tg_ui
    import bot

    fake_db = _FakeDB()
    monkeypatch.setattr(db_mod, "get_sync_db", lambda: fake_db)
    monkeypatch.setattr(bot.bot, "threaded", False, raising=False)

    # Seed user DM history & DM pending admin state so we verify group isolation
    db_mod.sync_add_chat_history(8063, "user", "My private DM secret", thread_id=0)
    db_mod.sync_set_pending(8063, "broadcast")

    # _get_bot_identity never permanently caches id=0 on transient failure
    bot._BOT_ME_CACHE.clear()
    with patch.object(bot.bot, "get_me", side_effect=RuntimeError("timeout")), \
         patch.object(bot.config, "BOT_TOKEN", "9111598464:DUMMY"):
        bid, buname = bot._get_bot_identity()
        assert bid == 9111598464 and buname == "kizoraai"
        assert not bot._BOT_ME_CACHE  # transient error did not poison cache

    bot._BOT_ME_CACHE.update({"id": 9111598464, "username": "kizoraai"})

    tg_calls = []
    captured_turns = []

    def fake_tg_post(url, json=None, **kw):
        method = str(url).rsplit("/", 1)[-1]
        tg_calls.append((method, dict(json or {})))
        m = MagicMock()
        # Simulate Telegram rejecting stale topic id=999 once so thread fallback is also verified
        if isinstance(json, dict) and json.get("message_thread_id") == 999:
            m.status_code = 400
            m.json.return_value = {"ok": False, "error_code": 400, "description": "Bad Request: message thread not found"}
        else:
            m.status_code = 200
            m.json.return_value = {"ok": True, "result": {"message_id": 555, "chat": {"id": (json or {}).get("chat_id")}}}
        return m

    def fake_turn(**kw):
        captured_turns.append(kw)
        return {"status": "success", "response": "<p>Group reply OK</p>"}

    user_dev = {"id": 8063, "is_bot": False, "first_name": "Dev", "username": "d3vsx"}
    anon_user = {"id": 1087968824, "is_bot": True, "first_name": "Group", "username": "GroupAnonymousBot"}
    bot_reply = {"message_id": 500, "date": 1797266999, "chat": {"id": -1001234567890, "type": "supergroup"}, "from": {"id": 0, "is_bot": True, "first_name": "Kizora", "username": "KizoraAi"}, "text": "Prev Kizora msg"}

    updates = [
        {"update_id": 7001, "message": {"message_id": 1, "date": 1797267001, "chat": {"id": -1001234567890, "title": "MainGrp", "type": "supergroup"}, "from": user_dev, "text": "@KizoraAi summarize"}},
        {"update_id": 7002, "message": {"message_id": 2, "date": 1797267002, "chat": {"id": -555666, "title": "OldGrp", "type": "group"}, "from": user_dev, "text": "kizora hello"}},
        {"update_id": 7003, "message": {"message_id": 3, "date": 1797267003, "chat": {"id": -1001234567890, "title": "MainGrp", "type": "supergroup"}, "from": user_dev, "reply_to_message": bot_reply, "text": "explain this"}},
        {"update_id": 7004, "message": {"message_id": 4, "date": 1797267004, "chat": {"id": -1001234567890, "title": "MainGrp", "type": "supergroup"}, "from": user_dev, "message_thread_id": 999, "is_topic_message": True, "text": "@KizoraAi topic test"}},
        {"update_id": 7005, "message": {"message_id": 5, "date": 1797267005, "chat": {"id": -1001234567890, "title": "MainGrp", "type": "supergroup"}, "sender_chat": {"id": -10099999, "title": "Chan", "type": "channel"}, "text": "@KizoraAi channel post"}},
        {"update_id": 7006, "message": {"message_id": 6, "date": 1797267006, "chat": {"id": -1001234567890, "title": "MainGrp", "type": "supergroup"}, "from": anon_user, "sender_chat": {"id": -1001234567890, "title": "MainGrp", "type": "supergroup"}, "text": "/chatbot on"}},
        {"update_id": 7007, "message": {"message_id": 7, "date": 1797267007, "chat": {"id": -1001234567890, "title": "MainGrp", "type": "supergroup"}, "from": user_dev, "text": "plain msg after chatbot on"}},
    ]

    reply_to_msgs = []
    topic_fallback_sends = []
    with patch.object(tg_ui._TG_HTTP, "post", side_effect=fake_tg_post), \
         patch.object(bot, "run_agent_turn", side_effect=fake_turn), \
         patch.object(bot.bot, "send_chat_action", return_value=True), \
         patch.object(
             bot.bot,
             "send_message",
             side_effect=lambda *args, **kwargs: topic_fallback_sends.append(dict(kwargs)) or MagicMock(message_id=777),
         ), \
         patch.object(bot.bot, "reply_to", side_effect=lambda m, txt, **kw: reply_to_msgs.append(txt)), \
         patch.object(bot.bot, "get_chat_member", side_effect=RuntimeError("400 user not found")):
        for idx, p in enumerate(updates):
            tg_calls.clear()
            bot.bot.process_new_updates([telebot.types.Update.de_json(p)])
            if idx != 5:  # All AI messages must send a Telegram reply
                assert any(m in ("sendRichMessage", "editMessageText") for m, _ in tg_calls), f"No reply for case {idx+1}"

        assert any(send.get("message_thread_id") == 999 for send in topic_fallback_sends)
        assert all(send.get("message_thread_id") is not None for send in topic_fallback_sends)

        # Anonymous admin /chatbot on enabled auto-reply cleanly without "Cannot verify admin status"
        assert db_mod.sync_get_chatbot_enabled(-1001234567890) is True
        assert any("Enabled" in t for t in reply_to_msgs)

        # Group never leaked private DM secret into run_agent_turn history or polluted DM chat_history
        for turn in captured_turns:
            joined = " ".join(str(h.get("content", "")) for h in (turn.get("history") or []))
            assert "My private DM secret" not in joined
        assert len(db_mod.sync_get_chat_history(8063, thread_id=0)) == 1

        # my_chat_member welcome when joining a group
        tg_calls.clear()
        join_upd = telebot.types.Update.de_json({
            "update_id": 7008,
            "my_chat_member": {
                "chat": {"id": -1007777, "title": "NewGrp", "type": "supergroup"},
                "from": user_dev,
                "date": 1797267008,
                "old_chat_member": {"user": {"id": 9111598464, "is_bot": True, "first_name": "Kizora"}, "status": "left"},
                "new_chat_member": {"user": {"id": 9111598464, "is_bot": True, "first_name": "Kizora"}, "status": "member"},
            },
        })
        bot.bot.process_new_updates([join_upd])
        assert any(m == "sendRichMessage" and p.get("chat_id") == -1007777 for m, p in tg_calls)


def test_telegram_bot_api_10_features(monkeypatch):
    import importlib
    from types import SimpleNamespace
    from unittest.mock import MagicMock, patch
    from fastapi.testclient import TestClient
    import telebot
    import models.db as db_mod
    import services.tg_ui as tg_ui
    from services.ai_router import _execute_tool
    from services.web_search_skill import needs_web_search
    import bot

    fake_db = _FakeDB()
    monkeypatch.setattr(db_mod, "get_sync_db", lambda: fake_db)
    monkeypatch.setattr(bot.bot, "threaded", False, raising=False)
    bot._BOT_ME_CACHE.update({"id": 9111598464, "username": "kizoraai"})

    # 1. Link style allowed only for callbacks + web_search skips internal inbox prompts
    b_link = tg_ui.btn("More", callback_data="menu_help", style="link")
    assert b_link.get("style") == "link"
    b_url = tg_ui.btn("Site", url="https://kizora.ai", style="link")
    assert "style" not in b_url
    assert needs_web_search("Read recent chat with Dev (chat_id=8352434435) and summarize") is False

    # 2. stopped_message_generation stops AnimatedThinkingCard draft cleanly
    tg_calls = []

    def fake_tg_post(url, json=None, **kw):
        method = str(url).rsplit("/", 1)[-1]
        tg_calls.append((method, dict(json or {})))
        m = MagicMock()
        m.status_code = 200
        m.json.return_value = {"ok": True, "result": {"message_id": 601}}
        return m

    c_gpt = importlib.import_module("c-gpt")
    client = TestClient(c_gpt.app)
    with patch.object(tg_ui._TG_HTTP, "post", side_effect=fake_tg_post):
        card = tg_ui.AnimatedThinkingCard(bot.bot, 8063, reply_to=44, enabled=True)
        card.start("Searching")
        assert card._using_draft is True
        res_stop = client.post("/api/telegram/webhook", json={
            "update_id": 8801,
            "stopped_message_generation": {"chat": {"id": 8063, "type": "private"}, "draft_id": card.draft_id},
        })
        assert res_stop.status_code == 200
        assert card.was_stopped is True
        before_cnt = len(tg_calls)
        card.stream_finish("<p>Should not overwrite stopped draft</p>")
        assert len(tg_calls) == before_cnt

    # 3. Group /help sends ephemeral message to receiver_user_id + /start bizChat<id> deep link works
    db_mod.sync_log_chat_message(7755, 7755, "ClientZ", "user", "Need API pricing", is_business=True, business_conn_id="bc1")
    db_mod.sync_upsert_business_client_meta(8063, 7755, "ClientZ", "Need API pricing", conn_id="bc1")
    with patch.object(tg_ui._TG_HTTP, "post", side_effect=fake_tg_post):
        tg_calls.clear()
        bot.bot.process_new_updates([telebot.types.Update.de_json({
            "update_id": 8802,
            "message": {"message_id": 10, "date": 1797268000, "chat": {"id": -100333, "title": "Grp", "type": "supergroup"}, "from": {"id": 8063, "is_bot": False, "first_name": "Dev"}, "text": "/help@KizoraAi"},
        })])
        assert any(m == "sendRichMessage" and (p.get("ephemeral_message_parameters") or {}).get("receiver_user_id") == 8063 for m, p in tg_calls)

        tg_calls.clear()
        bot.bot.process_new_updates([telebot.types.Update.de_json({
            "update_id": 8803,
            "message": {"message_id": 11, "date": 1797268001, "chat": {"id": 8063, "type": "private"}, "from": {"id": 8063, "is_bot": False, "first_name": "Dev"}, "text": "/start bizChat7755"},
        })])
        assert any(m == "sendRichMessage" and "ClientZ" in (p.get("rich_message") or {}).get("html", "") for m, p in tg_calls)

    # 4. Scoped commands registration + native Polls/Checklists tool + dispatch
    with patch.object(tg_ui._TG_HTTP, "post", side_effect=fake_tg_post):
        tg_calls.clear()
        assert bot.register_scoped_commands() is True
        scopes_sent = [p.get("scope", {}).get("type") for m, p in tg_calls if m == "setMyCommands"]
        assert {"all_private_chats", "all_group_chats", "all_chat_administrators", "default"}.issubset(set(scopes_sent))

        poll_res = _execute_tool("send_poll_or_checklist", {"kind": "quiz", "title": "Python 3.12?", "items": ["Fast", "Old"], "correct_option_index": 0}, uid=8063, chat_id=-100333, user_query="Create a quiz about Python 3.12")
        cl_res = _execute_tool("send_poll_or_checklist", {"kind": "checklist", "title": "Launch", "items": ["Deploy", "Verify"]}, uid=8063, chat_id=7755, is_business=True, user_query="Create a checklist for launch")
        tg_calls.clear()
        bot._send_generated_media(-100333, {"polls": [poll_res["_poll_spec"]]})
        bot._send_generated_media(7755, {"checklists": [cl_res["_checklist_spec"]]}, business_connection_id="bc1")
        assert any(m == "sendPoll" and p.get("type") == "quiz" for m, p in tg_calls)
        assert any(m == "sendChecklist" and p.get("business_connection_id") == "bc1" for m, p in tg_calls)
        with patch.object(bot.bot, "send_photo") as send_photo:
            photo_kb = tg_ui.rows_markup([[tg_ui.btn("Open details", callback_data="details")]])
            bot._send_generated_media(
                7755,
                {"images": [{"bytes": b"image-bytes", "filename": "result.webp"}]},
                thread_id=89,
                response_html="<h3>Image ready</h3><p>Here is the result.</p>",
                reply_markup=photo_kb,
                reply_to=77,
            )
        photo_kwargs = send_photo.call_args.kwargs
        assert "<b>Image ready</b>" in photo_kwargs["caption"]
        assert photo_kwargs["message_thread_id"] == 89
        assert photo_kwargs["reply_to_message_id"] == 77
        assert photo_kwargs["reply_markup"].to_dict()["inline_keyboard"][0][0]["callback_data"] == "details"

    # 5. Bot-to-Bot loop prevention & empty inline query starter cards
    bot._BOT_LOOP_GUARD.clear()
    other_bot = SimpleNamespace(chat=SimpleNamespace(id=-100444), from_user=SimpleNamespace(id=555001, is_bot=True))
    anon_admin = SimpleNamespace(chat=SimpleNamespace(id=-100444), from_user=SimpleNamespace(id=1087968824, is_bot=True))
    human_msg = SimpleNamespace(chat=SimpleNamespace(id=-100444), from_user=SimpleNamespace(id=8063, is_bot=False))
    assert bot._allow_bot_interaction(anon_admin, "ok") is True
    assert bot._allow_bot_interaction(other_bot, "ping") is True
    assert bot._allow_bot_interaction(other_bot, "ping2") is False  # rapid < 5s blocked
    assert bot._allow_bot_interaction(human_msg, "human reset") is True

    answered_inline = []
    with patch.object(bot.bot, "answer_inline_query", side_effect=lambda qid, res, **kw: answered_inline.append((res, kw))):
        bot.query_text(SimpleNamespace(id="iq1", query="", from_user=SimpleNamespace(id=8063, first_name="Dev", username="d3vsx")))
    assert answered_inline and len(answered_inline[0][0]) >= 2


def test_dual_owners_premium_emojis_credits_broadcast_and_send_pm(monkeypatch):
    from unittest.mock import MagicMock, patch
    import models.db as db_mod
    import services.tg_ui as tg_ui
    from services.ai_router import _execute_tool
    import config, bot

    fake_db = _FakeDB()
    monkeypatch.setattr(db_mod, "get_sync_db", lambda: fake_db)
    monkeypatch.setattr(tg_ui, "_CUSTOM_EMOJI_SUPPORTED", True)
    monkeypatch.setattr(tg_ui, "premium_emojis_enabled", lambda: True)

    # 1. Both owners (8063392786 & 8867554878) have full admin/owner permissions
    assert bot.is_admin(8063392786) is True and bot.is_admin(8867554878) is True
    assert db_mod._is_admin(8063392786) is True and db_mod._is_admin(8867554878) is True
    assert 8063392786 in config.ADMIN_IDS and 8867554878 in config.ADMIN_IDS

    # 2. Known emoji use verified premium IDs while code is preserved
    sample = "👋 Welcome! 🚀 Launching 📊 stats, 💬 chat, ✅ done, ❌ zero issues, 👍 nice, 🙏 thanks!"
    upgraded = tg_ui.upgrade_emojis_to_premium(sample)
    assert upgraded.count("<tg-emoji") == 8
    assert ">👋</tg-emoji>" in upgraded
    assert '<tg-emoji emoji-id="5472189549473963781">🙏</tg-emoji> thanks!' in upgraded

    # 3. Conversational Credits: owner grant, deduct, set_plan, user-to-user transfer
    db_mod.sync_touch_user_identity(8867554878, first_name="Khushi", username="xorib")
    db_mod.sync_touch_user_identity(55001, first_name="Riya", username="riya_dev")
    db_mod.sync_touch_user_identity(55002, first_name="Aman", username="aman_x")

    with patch.object(tg_ui, "_api_call", return_value={"ok": True, "result": {"message_id": 1}}):
        g = _execute_tool("manage_credits", {"action": "give", "target_user": "@riya_dev", "amount": 250}, uid=8867554878, chat_id=8867554878, speaker_uid=8867554878)
        assert g["ok"] is True and g["after"] == 250

        tr = _execute_tool("manage_credits", {"action": "transfer", "target_user": "@aman_x", "amount": 75}, uid=55001, chat_id=55001, speaker_uid=55001)
        assert tr["ok"] is True and tr["from_balance"] == 175 and tr["to_balance"] == 75

        tk = _execute_tool("manage_credits", {"action": "take", "target_user": "55002", "amount": 25}, uid=8063392786, chat_id=8063392786, speaker_uid=8063392786)
        assert tk["ok"] is True and tk["after"] == 50

        sp = _execute_tool("manage_credits", {"action": "set_plan", "target_user": "55001", "plan": "pro"}, uid=8867554878, chat_id=8867554878, speaker_uid=8867554878)
        assert sp["ok"] is True and db_mod.sync_get_user(55001)["plan"] == "pro"

        denied = _execute_tool("manage_credits", {"action": "give", "target_user": "55002", "amount": 1000}, uid=55001, chat_id=55001, speaker_uid=55001)
        assert denied["ok"] is False

    # 4. Conversational Broadcast + Preview Confirm + Admin User Management
    sent_bc = []

    def fake_bc_post(method, payload):
        if method == "sendRichMessage":
            sent_bc.append(payload.get("chat_id"))
        return {"ok": True, "result": {"message_id": 99}}

    with patch.object(tg_ui, "_api_call", side_effect=fake_bc_post):
        bc_res = _execute_tool("broadcast_message", {"message_text": "🚀 Kizora v3 is live!", "execute_now": True}, uid=8867554878, chat_id=8867554878, speaker_uid=8867554878)
        assert bc_res["ok"] is True and bc_res["sent"] >= 3
        assert {8867554878, 55001, 55002}.issubset(set(sent_bc))

        prev_res = _execute_tool("broadcast_message", {"message_text": "Draft test", "execute_now": False}, uid=8063392786, chat_id=8063392786, speaker_uid=8063392786)
        assert prev_res["preview_only"] is True and prev_res["_ui_buttons"][0]["callback_data"].startswith("kact_")

    st_res = _execute_tool("admin_manage_user", {"action": "stats"}, uid=8867554878, chat_id=8867554878, speaker_uid=8867554878)
    assert st_res["ok"] is True and st_res["stats"]["total"] >= 3

    # 5. Send PM resolves by @username/UID reliably and reports honest delivery status
    with patch.object(tg_ui, "_api_call", return_value={"ok": True, "result": {"message_id": 44}}):
        pm_ok = _execute_tool("find_dm_contacts", {"action": "send_now", "name_query": "@riya_dev", "message_text": "Hello Riya!"}, uid=8867554878, chat_id=8867554878, speaker_uid=8867554878)
        assert pm_ok["ok"] is True and pm_ok["chat_id"] == 55001
    with patch.object(tg_ui, "_api_call", return_value={"ok": False, "description": "Forbidden: bot can't initiate conversation"}):
        pm_fail = _execute_tool("find_dm_contacts", {"action": "send_now", "name_query": "@riya_dev", "message_text": "Hi"}, uid=8867554878, chat_id=8867554878, speaker_uid=8867554878)
        assert pm_fail["ok"] is False and pm_fail["_ui_buttons"][0]["url"].startswith("https://t.me/")


def test_channel_and_third_party_media_resolution(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import patch
    import models.db as db_mod
    from services.ai_router import _execute_tool, run_agent_turn
    from services.web_search_skill import extract_telegram_handles, fetch_channel_posts
    import bot

    fake_db = _FakeDB()
    monkeypatch.setattr(db_mod, "get_sync_db", lambda: fake_db)

    # 1. t.me/s/handle & bare t.me/handle extraction + multi-photo album parsing
    assert extract_telegram_handles("check https://t.me/s/oureeden and t.me/iflexvault") == ["oureeden", "iflexvault"]
    multi_html = (
        '<div class="tgme_widget_message_wrap"><div class="tgme_widget_message" data-post="oureeden/12">'
        '<a class="tgme_widget_message_photo_wrap" style="background-image:url(\'https://cdn.example/p1.jpg\')"></a>'
        '<a class="tgme_widget_message_photo_wrap" style="background-image:url(\'https://cdn.example/p2.jpg\')"></a>'
        '<div class="tgme_widget_message_text">Album post</div></div></div>'
    )
    with patch("services.web_search_skill._HTTP.get", return_value=SimpleNamespace(status_code=200, url="https://t.me/s/oureeden", text=multi_html)):
        posts, media = fetch_channel_posts("oureeden")
    assert len(posts) == 1 and [m["url"] for m in media] == ["https://cdn.example/p1.jpg", "https://cdn.example/p2.jpg"]

    # 2. "samne wale ke channel se pics bhejo" in Business PM uses partner's linked channel — NEVER speaker's own DPs!
    def fake_inspect(username="", bot_token="", deep=True, known_uid=0):
        if int(known_uid or 0) == 8063392786:
            return {
                "username": "@D3VSx",
                "display_name": "Dev",
                "profile_photo_file_ids": ["dev_dp_1"],
                "linked_channel": "@oureeden",
                "linked_channel_posts": [{"message_id": "12", "text": "Album", "media_summary": "photo"}],
                "linked_channel_media": [
                    {"kind": "photo", "url": "https://cdn.example/ch_pic_1.jpg"},
                    {"kind": "photo", "url": "https://cdn.example/ch_pic_2.jpg"},
                    {"kind": "video", "url": "https://cdn.example/ch_vid_1.mp4"},
                ],
            }
        # Asker (@xorib) MUST NEVER be inspected on third-party request
        raise AssertionError(f"Unexpected self inspection for username={username} known_uid={known_uid}")

    with patch("services.ai_router.inspect_telegram_profile", side_effect=fake_inspect), \
         patch("services.ai_router.call_llm_message", return_value=({"content": "<h3>Channel Pics</h3><p>Sent photos from @oureeden.</p>"}, "Kizora Pro")):
        res = run_agent_turn(
            "samne wale ke channel se pics bhejo",
            uid=8867554878,
            first_name="Khushi",
            username="xorib",
            chat_id=8063392786,
            business_chat_only=True,
            speaker_uid=8867554878,
            partner_uid_hint=8063392786,
        )
    urls = [im.get("url") for im in res["images"]]
    assert urls == ["https://cdn.example/ch_pic_1.jpg", "https://cdn.example/ch_pic_2.jpg"]
    assert res["videos"] == []  # asked specifically for pics

    # 3. Third-party pronoun ask with NO target handle/partner MUST NOT fall back to speaker's own photos
    with patch("services.ai_router.inspect_telegram_profile", side_effect=AssertionError("Must not inspect self!")), \
         patch("services.ai_router.call_llm_message", return_value=({"content": "<p>Which @username or channel do you want?</p>"}, "Kizora Pro")):
        res_unclear = run_agent_turn(
            "uski all pics bhejo",
            uid=8867554878,
            first_name="Khushi",
            username="xorib",
            history=[],
        )
    assert res_unclear["images"] == []

    tool_err = _execute_tool("inspect_telegram_profile", {"username": "", "send_all": True}, uid=8867554878, chat_id=8867554878, user_query="samne wale ki pics bhejo", speaker_uid=8867554878, partner_uid_hint=0)
    assert "error" in tool_err

    # 4. Reply context preserves forwarded channel handle for automatic resolution
    fwd_msg = SimpleNamespace(
        reply_to_message=SimpleNamespace(
            from_user=SimpleNamespace(first_name="Dev", username="d3vsx"),
            forward_from_chat=SimpleNamespace(title="Secured", username="iflexvault"),
            sender_chat=None,
            forward_from=None,
            text="Check update",
            caption=None,
            sticker=None,
        )
    )
    ctx = bot._extract_reply_context(fwd_msg)
    assert "@iflexvault" in ctx and "@d3vsx" in ctx

    photo_msg = SimpleNamespace(
        reply_to_message=SimpleNamespace(
            from_user=SimpleNamespace(first_name="Partner", username="partnerx"),
            forward_from_chat=None,
            sender_chat=None,
            forward_from=None,
            text=None,
            caption=None,
            sticker=None,
            photo=[SimpleNamespace(file_id="photo-1")],
            video=None,
            document=None,
            audio=None,
        )
    )
    photo_ctx = bot._extract_reply_context(photo_msg)
    assert "Partner (@partnerx)" in photo_ctx
    assert "[Photo]" in photo_ctx


def test_rich_thinking_draft_uses_native_telegram_animation(monkeypatch):
    from services import tg_ui

    calls = []
    monkeypatch.setattr(
        tg_ui,
        "_api_call",
        lambda method, payload: calls.append((method, dict(payload))) or {"ok": True},
    )
    monkeypatch.setattr(tg_ui, "_CUSTOM_EMOJI_SUPPORTED", False)

    assert tg_ui.send_rich_draft(8867, 42, "<tg-thinking>Searching the web...</tg-thinking>")
    assert calls[0][0] == "sendRichMessageDraft"
    assert "<tg-thinking>Searching the web...</tg-thinking>" in calls[0][1]["rich_message"]["html"]

    card = tg_ui.AnimatedThinkingCard(None, 8867, enabled=True)
    assert "<tg-thinking>" in card._render_thinking_html(draft_mode=True)
    assert "<tg-thinking>" not in card._render_thinking_html(draft_mode=False)


def test_channel_posts_get_read_only_rich_ai_only_when_addressed(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock
    import bot

    post = SimpleNamespace(
        chat=SimpleNamespace(id=-100888, type="channel", title="Kizora Updates"),
        message_id=73,
        from_user=None,
        sender_chat=SimpleNamespace(id=-100888, title="Kizora Updates", username="kizora_updates"),
        text="@KizoraAi hello",
        caption=None,
        reply_to_message=None,
        entities=[],
        caption_entities=[],
        photo=[],
        content_type="text",
    )
    run_turn = Mock(return_value={"status": "success", "response": "<h2>Hi</h2>"})
    send_rich = Mock()
    monkeypatch.setattr(bot, "_is_kizora_addressed", lambda message, text: text.startswith("@KizoraAi"))
    monkeypatch.setattr(bot, "_allow_bot_interaction", lambda message, text: True)
    monkeypatch.setattr(bot, "_strip_kizora_mention", lambda text: "hello")
    monkeypatch.setattr(bot, "should_show_thinking", lambda query: False)
    monkeypatch.setattr(bot, "run_agent_turn", run_turn)
    monkeypatch.setattr(bot, "send_rich", send_rich)

    ordinary_post = SimpleNamespace(**{**vars(post), "text": "ordinary channel update"})
    bot.handle_channel_post(ordinary_post)
    run_turn.assert_not_called()
    send_rich.assert_not_called()

    bot.handle_channel_post(post)
    run_turn.assert_called_once()
    kwargs = run_turn.call_args.kwargs
    assert kwargs["enable_tools"] is False
    assert kwargs["private_mode_override"] is True
    assert kwargs["speaker_uid"] == 0
    send_rich.assert_called_once()
    assert send_rich.call_args.args[1:3] == (-100888, "<h2>Hi</h2>")
    assert send_rich.call_args.kwargs["reply_to"] == 73
    assert "channel_post" in bot.TELEGRAM_ALLOWED_UPDATES


@pytest.mark.parametrize(
    ("result", "sender"),
    [
        ({"images": [{"bytes": b"image-bytes"}]}, "send_photo"),
        ({"videos": [{"bytes": b"video-bytes"}]}, "send_video"),
        ({"pdfs": [{"bytes": b"pdf-bytes"}]}, "send_document"),
    ],
)
def test_generated_media_delivery_failures_fall_back_to_rich_reply(monkeypatch, result, sender):
    import bot

    fallback_markup = {"inline_keyboard": [[{"text": "Retry", "callback_data": "retry"}]]}
    with patch.object(bot.bot, sender, side_effect=RuntimeError("Telegram unavailable")), \
         patch.object(bot.bot, "send_document", side_effect=RuntimeError("Telegram unavailable")), \
         patch.object(bot, "send_rich") as send_fallback:
        bot._send_generated_media(
            7755,
            result,
            thread_id=89,
            business_connection_id="bc1",
            response_html="<h3>Generated media</h3><p>Ready to view.</p>",
            reply_markup=fallback_markup,
            reply_to=77,
        )

    send_fallback.assert_called_once()
    args, kwargs = send_fallback.call_args
    assert args[1] == 7755
    assert "could not attach" in args[2].lower()
    assert kwargs["message_thread_id"] == 89
    assert kwargs["business_connection_id"] == "bc1"
    assert kwargs["reply_to"] == 77
    assert kwargs["reply_markup"] == fallback_markup


@pytest.mark.parametrize(
    ("result", "media_sender", "filename"),
    [
        ({"images": [{"bytes": b"image-bytes", "filename": "image.webp"}]}, "send_photo", "image.webp"),
        ({"videos": [{"bytes": b"video-bytes", "filename": "video.mp4"}]}, "send_video", "video.mp4"),
    ],
)
def test_generated_binary_media_falls_back_to_document_upload(result, media_sender, filename):
    import bot

    with patch.object(bot.bot, media_sender, side_effect=RuntimeError("unsupported media format")), \
         patch.object(bot.bot, "send_document") as send_document, \
         patch.object(bot, "send_rich") as send_fallback:
        bot._send_generated_media(7755, result, thread_id=89, reply_to=77)

    send_document.assert_called_once()
    assert send_document.call_args.args[0] == 7755
    assert send_document.call_args.args[1].name == filename
    assert send_document.call_args.kwargs["message_thread_id"] == 89
    send_fallback.assert_not_called()


def test_generated_media_sends_all_byte_backed_images_in_batch():
    import bot

    result = {
        "images": [
            {"bytes": f"image-{index}".encode(), "filename": f"image-{index}.webp"}
            for index in range(6)
        ]
    }
    with patch.object(bot.bot, "send_photo") as send_photo:
        bot._send_generated_media(7755, result)

    assert send_photo.call_count == 6











