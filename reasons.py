from pyrogram.raw import functions, types
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from typography import sc

TARGET_TYPES = {
    "group": ("👥", "ɢʀᴏᴜᴩ"),
    "channel": ("📢", "ᴄʜᴀɴɴᴇʟ"),
    "account": ("👤", "ᴀᴄᴄᴏᴜɴᴛ"),
    "bot": ("🤖", "ʙᴏᴛ"),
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


def is_peer_only_target(target_type: str | None) -> bool:
    return target_type in {"account", "bot"}


def build_report_reason_tl(reason_key: str):
    cls_name = _REASON_TL_MAP.get(reason_key, "InputReportReasonOther")
    cls = getattr(types, cls_name, None)
    if callable(cls):
        return cls()
    fallback = getattr(types, "InputReportReasonOther", None)
    return fallback() if callable(fallback) else None


def format_target_message(base_text: str, target_type: str | None) -> str:
    clean = (base_text or "").strip()
    tag_map = {
        "group": "[GROUP REPORT]",
        "channel": "[CHANNEL REPORT]",
        "account": "[ACCOUNT REPORT]",
        "bot": "[BOT REPORT]",
    }
    prefix = tag_map.get(target_type or "", "")
    combined = f"{prefix} {clean}".strip() if prefix else clean
    return combined[:1024]


def build_report_request(
    peer,
    msg_ids: list[int] | None,
    reason_key: str,
    message_text: str,
    option_bytes: bytes | None = None,
    target_type: str | None = None,
):
    msg_text = format_target_message(message_text, target_type)
    reason_tl = build_report_reason_tl(reason_key)
    clean_msg_ids = list(dict.fromkeys(msg_ids)) if msg_ids else None

    if clean_msg_ids and not is_peer_only_target(target_type):
        if option_bytes:
            try:
                return functions.messages.Report(
                    peer=peer,
                    id=clean_msg_ids,
                    option=option_bytes,
                    message=msg_text,
                )
            except TypeError:
                pass

        if reason_tl is not None:
            try:
                return functions.messages.Report(
                    peer=peer,
                    id=clean_msg_ids,
                    reason=reason_tl,
                    message=msg_text,
                )
            except TypeError:
                pass

        return functions.messages.Report(
            peer=peer,
            id=clean_msg_ids,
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


def build_target_type_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    f"{TARGET_TYPES['group'][0]} {TARGET_TYPES['group'][1]}",
                    callback_data="rep_target:group",
                ),
                InlineKeyboardButton(
                    f"{TARGET_TYPES['channel'][0]} {TARGET_TYPES['channel'][1]}",
                    callback_data="rep_target:channel",
                ),
            ],
            [
                InlineKeyboardButton(
                    f"{TARGET_TYPES['account'][0]} {TARGET_TYPES['account'][1]}",
                    callback_data="rep_target:account",
                ),
                InlineKeyboardButton(
                    f"{TARGET_TYPES['bot'][0]} {TARGET_TYPES['bot'][1]}",
                    callback_data="rep_target:bot",
                ),
            ],
            [InlineKeyboardButton(f"❌ {sc('cancel')}", callback_data="rep_cancel")],
        ]
    )


def build_report_keyboard(selected_target: str | None = None) -> InlineKeyboardMarkup:
    keys = list(REASON_LABELS.keys())
    rows: list[list[InlineKeyboardButton]] = []

    for i in range(0, len(keys), 2):
        row: list[InlineKeyboardButton] = []
        for k in keys[i : i + 2]:
            icon = REASON_FALLBACK_ICONS.get(k, "•")
            label = sc(REASON_LABELS[k])
            row.append(InlineKeyboardButton(f"{icon} {label}", callback_data=f"rep_reason:{k}"))
        rows.append(row)

    rows.append(
        [
            InlineKeyboardButton(f"⬅️ {sc('change target')}", callback_data="rep_back_target"),
            InlineKeyboardButton(f"❌ {sc('cancel')}", callback_data="rep_cancel"),
        ]
    )
    return InlineKeyboardMarkup(rows)
