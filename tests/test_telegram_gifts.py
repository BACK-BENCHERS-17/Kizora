import os
import sys
from types import SimpleNamespace

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from services.telegram_gifts import format_received_gift


def test_received_gift_summary_shows_available_value_and_stock():
    gift_info = SimpleNamespace(
        gift=SimpleNamespace(
            id="gift-123",
            sticker=SimpleNamespace(emoji="🎁"),
            star_count=25,
            total_count=500,
            remaining_count=101,
        ),
        convert_star_count=10,
        can_be_upgraded=True,
        prepaid_upgrade_star_count=50,
    )

    summary = format_received_gift(gift_info)

    assert "Telegram Gift Received" in summary
    assert "🎁" in summary
    assert "25 Stars" in summary
    assert "Convertible value: <b>10 Stars</b>" in summary
    assert "101 of 500 remaining" in summary
    assert "Upgrade available: <b>50 Stars</b>" in summary


def test_unique_received_gift_escapes_untrusted_name_and_includes_number():
    gift_info = SimpleNamespace(
        gift=SimpleNamespace(
            name="<script>alert(1)</script>",
            base_name="Plush Pepe",
            number=42,
            gift_id="unique-123",
        )
    )

    summary = format_received_gift(gift_info, unique=True)

    assert "Unique Telegram Gift Received" in summary
    assert "Plush Pepe #42" in summary
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in summary
    assert "<script>" not in summary


def test_received_gift_shows_zero_remaining_stock():
    gift_info = SimpleNamespace(
        gift=SimpleNamespace(
            id="gift-123",
            total_count=500,
            remaining_count=0,
        )
    )

    summary = format_received_gift(gift_info)

    assert "0 of 500 remaining" in summary


def test_malformed_gift_metadata_returns_no_success_shaped_summary():
    assert format_received_gift(None) is None
    assert format_received_gift(SimpleNamespace()) is None


def test_private_gift_message_is_replied_to_in_its_current_topic():
    from unittest.mock import patch
    import bot as bot_mod

    msg = SimpleNamespace(
        chat=SimpleNamespace(id=123, type="private"),
        message_id=45,
        message_thread_id=67,
        gift=SimpleNamespace(gift=SimpleNamespace(sticker=SimpleNamespace(emoji="🎁"))),
    )

    with patch("bot.send_rich") as send_rich:
        bot_mod.handle_received_gift(msg)

    send_rich.assert_called_once()
    assert send_rich.call_args.args[1] == 123
    assert send_rich.call_args.kwargs["reply_to"] == 45
    assert send_rich.call_args.kwargs["message_thread_id"] == 67


def test_business_gift_message_preserves_connection_and_thread():
    from unittest.mock import patch
    import bot as bot_mod

    msg = SimpleNamespace(
        business_connection_id="business-123",
        chat=SimpleNamespace(id=456, username="client"),
        from_user=SimpleNamespace(id=789, is_bot=False, first_name="Client", username="client"),
        content_type="unique_gift",
        message_id=89,
        message_thread_id=23,
        unique_gift=SimpleNamespace(
            gift=SimpleNamespace(base_name="Plush Pepe", number=4),
        ),
    )

    with patch("bot.send_rich") as send_rich:
        bot_mod.handle_business_message(msg)

    send_rich.assert_called_once()
    assert send_rich.call_args.kwargs["business_connection_id"] == "business-123"
    assert send_rich.call_args.kwargs["message_thread_id"] == 23
