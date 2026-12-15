import html


def _field(value, name):
    if isinstance(value, dict):
        return value.get(name)
    return getattr(value, name, None)


def _safe_text(value, limit=160):
    if value is None:
        return ""
    text = str(value).strip()
    return html.escape(text[:limit])


def _positive_int(value):
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        return None
    return value


def _nonnegative_int(value):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def format_received_gift(gift_info, *, unique=False):
    gift = _field(gift_info, "gift")
    if gift is None:
        return None

    details = []
    sticker = _field(gift, "sticker")
    emoji = _safe_text(_field(sticker, "emoji"), limit=16)

    if unique:
        base_name = _safe_text(_field(gift, "base_name"))
        unique_name = _safe_text(_field(gift, "name"))
        number = _positive_int(_field(gift, "number"))
        gift_name = base_name or unique_name or emoji
        if number:
            gift_name = f"{gift_name} #{number}" if gift_name else f"#{number}"
        if gift_name:
            details.append(f"<p><b>Gift:</b> {gift_name}</p>")
        if base_name and unique_name and base_name != unique_name:
            details.append(f"<p><b>Unique name:</b> {unique_name}</p>")
    else:
        gift_name = emoji or _safe_text(_field(gift, "id"))
        if gift_name:
            details.append(f"<p><b>Gift:</b> {gift_name}</p>")

        star_count = _positive_int(_field(gift, "star_count"))
        if star_count:
            details.append(f"<p>Listed gift price: <b>{star_count} Stars</b></p>")

        remaining = _nonnegative_int(_field(gift, "remaining_count"))
        total = _positive_int(_field(gift, "total_count"))
        if remaining is not None and total is not None:
            details.append(f"<p>Limited availability: {remaining} of {total} remaining</p>")

    convertible = _positive_int(_field(gift_info, "convert_star_count"))
    if convertible:
        details.append(f"<p>Convertible value: <b>{convertible} Stars</b></p>")

    upgrade_cost = _positive_int(_field(gift_info, "prepaid_upgrade_star_count"))
    if upgrade_cost:
        details.append(f"<p>Upgrade available: <b>{upgrade_cost} Stars</b></p>")
    elif _field(gift_info, "can_be_upgraded") is True:
        details.append("<p>This gift can be upgraded.</p>")

    title = "Unique Telegram Gift Received" if unique else "Telegram Gift Received"
    return f"<h3>🎁 {title}</h3>{''.join(details)}"
