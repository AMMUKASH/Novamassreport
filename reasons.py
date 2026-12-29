from pyrogram.raw import functions, types
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from typography import sc

TAKEDOWN_MODES = {
    "group_channel": "ɢʀᴏᴜᴩ ᴛᴀᴋᴇᴅᴏᴡɴ ᴏʀ ᴄʜᴀɴɴᴇʟ ᴛᴀᴋᴇᴅᴏᴡɴ",
    "account_bot": "ᴀᴄᴄᴏᴜɴᴛ ᴛᴀᴀᴋᴇᴅᴏᴡɴ ᴏʀ ʙᴏᴛ ᴛᴀᴋᴇᴅᴏᴡɴ",
}

REASON_LABELS = {
    "spam": "Spam",
    "violence": "Violence",
    "pornography": "Pornography",
    "child_abuse": "Child Abuse",
    "copyright": "Copyright",
    "geo_irrelevant": "Geo Irrelevant",
    "fake": "Fake Account",
    "illegal_drugs": "Illegal Drugs",
    "personal_details": "Personal Details",
    "terrorism": "Terrorism",
    "other": "Other",
}

REASON_FALLBACK_ICONS = {
    "spam": "🚫",
    "violence": "⚔️",
    "pornography": "🔞",
    "child_abuse": "🛡️",
    "copyright": "©️",
    "geo_irrelevant": "🌍",
    "fake": "🎭",
    "illegal_drugs": "💊",
    "personal_details": "🔒",
    "terrorism": "⚠️",
    "other": "📌",
}

_REASON_TL_MAP = {
    "spam": "InputReportReasonSpam",
    "violence": "InputReportReasonViolence",
    "pornography": "InputReportReasonPornography",
    "child_abuse": "InputReportReasonChildAbuse",
    "copyright": "InputReportReasonCopyright",
    "geo_irrelevant": "InputReportReasonGeoIrrelevant",
    "fake": "InputReportReasonFake",
    "illegal_drugs": "InputReportReasonIllegalDrugs",
    "personal_details": "InputReportReasonPersonalDetails",
    "terrorism": "InputReportReasonTerrorism",
    "other": "InputReportReasonOther",
}


def build_report_reason_tl(reason_key: str):
    cls_name = _REASON_TL_MAP.get(reason_key, "InputReportReasonOther")
    cls = getattr(types, cls_name, None)
    if callable(cls):
        return cls()
    fallback = getattr(types, "InputReportReasonOther", None)
    return fallback() if callable(fallback) else None


def format_takedown_message(base_text: str, takedown_mode: str | None) -> str:
    clean = (base_text or "").strip()
    if takedown_mode == "group_channel":
        prefix = "[GROUP/CHANNEL TAKEDOWN APPEAL]"
    elif takedown_mode == "account_bot":
        prefix = "[ACCOUNT/BOT TAKEDOWN APPEAL]"
    else:
        prefix = ""
    combined = f"{prefix} {clean}".strip() if prefix else clean
    return combined[:1024]


def build_report_request(
    peer,
    msg_ids: list[int] | None,
    reason_key: str,
    message_text: str,
    option_bytes: bytes | None = None,
    takedown_mode: str | None = None,
):
    msg_text = format_takedown_message(message_text, takedown_mode)
    reason_tl = build_report_reason_tl(reason_key)

    if msg_ids:
        if option_bytes:
            try:
                return functions.messages.Report(
                    peer=peer,
                    id=msg_ids,
                    option=option_bytes,
                    message=msg_text,
                )
            except TypeError:
                pass

        if reason_tl is not None:
            try:
                return functions.messages.Report(
                    peer=peer,
                    id=msg_ids,
                    reason=reason_tl,
                    message=msg_text,
                )
            except TypeError:
                pass

        return functions.messages.Report(
            peer=peer,
            id=msg_ids,
            message=msg_text,
        )

    if reason_tl is not None:
        try:
            return functions.account.ReportPeer(
                peer=peer,
                reason=reason_tl,
                message=msg_text,
            )
        except TypeError:
            pass

    return functions.account.ReportPeer(
        peer=peer,
        message=msg_text,
    )


def build_report_keyboard(selected_mode: str | None = None) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []

    gc_mark = "✅ " if selected_mode == "group_channel" else "📣 "
    ab_mark = "✅ " if selected_mode == "account_bot" else "🤖 "
    rows.append(
        [
            InlineKeyboardButton(
                f"{gc_mark}{TAKEDOWN_MODES['group_channel']}",
                callback_data="rep_mode:group_channel",
            )
        ]
    )
    rows.append(
        [
            InlineKeyboardButton(
                f"{ab_mark}{TAKEDOWN_MODES['account_bot']}",
                callback_data="rep_mode:account_bot",
            )
        ]
    )

    keys = list(REASON_LABELS.keys())
    for i in range(0, len(keys), 2):
        row: list[InlineKeyboardButton] = []
        for k in keys[i : i + 2]:
            icon = REASON_FALLBACK_ICONS.get(k, "•")
            label = sc(REASON_LABELS[k])
            row.append(InlineKeyboardButton(f"{icon} {label}", callback_data=f"rep_reason:{k}"))
        rows.append(row)

    rows.append([InlineKeyboardButton(f"❌ {sc('cancel')}", callback_data="rep_cancel")])
    return InlineKeyboardMarkup(rows)
