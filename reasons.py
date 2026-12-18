from pyrogram.raw import functions, types
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from typography import sc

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

REASON_EMOJI_CODES = {
    "spam": "#4477",
    "violence": "#3256",
    "pornography": "#5570",
    "child_abuse": "#4345",
    "copyright": "#2065",
    "geo_irrelevant": "#6538",
    "fake": "#8281",
    "illegal_drugs": "#1778",
    "personal_details": "#1371",
    "terrorism": "#2753",
    "other": "#3356",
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

_REASON_OPTION_MAP: dict[str, bytes] = {
    "spam": b"inputReportReasonSpam",
    "violence": b"inputReportReasonViolence",
    "pornography": b"inputReportReasonPornography",
    "child_abuse": b"inputReportReasonChildAbuse",
    "copyright": b"inputReportReasonCopyright",
    "geo_irrelevant": b"inputReportReasonGeoIrrelevant",
    "fake": b"inputReportReasonFake",
    "illegal_drugs": b"inputReportReasonIllegalDrugs",
    "personal_details": b"inputReportReasonPersonalDetails",
    "terrorism": b"inputReportReasonTerrorism",
    "other": b"inputReportReasonOther",
}


def build_report_option(reason_key: str) -> bytes:
    return _REASON_OPTION_MAP.get(reason_key, b"inputReportReasonOther")


def _legacy_reason_tl(reason_key: str):
    attr_map = {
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
    cls_name = attr_map.get(reason_key, "InputReportReasonOther")
    cls = getattr(types, cls_name, None)
    if cls is not None:
        return cls()
    return getattr(types, "InputReportReasonOther")()


def build_report_request(peer, msg_ids: list[int] | None, reason_key: str, message_text: str):
    msg_text = message_text or ""
    option = build_report_option(reason_key)

    if msg_ids:
        try:
            return functions.messages.Report(
                peer=peer,
                id=msg_ids,
                option=option,
                message=msg_text,
            )
        except TypeError:
            return functions.messages.Report(
                peer=peer,
                id=msg_ids,
                reason=_legacy_reason_tl(reason_key),
                message=msg_text,
            )

    try:
        return functions.account.ReportPeer(
            peer=peer,
            reason=_legacy_reason_tl(reason_key),
            message=msg_text,
        )
    except TypeError:
        return functions.account.ReportPeer(
            peer=peer,
            option=option,
            message=msg_text,
        )


def build_report_keyboard() -> InlineKeyboardMarkup:
    keys = list(REASON_LABELS.keys())
    rows: list[list[InlineKeyboardButton]] = []

    for i in range(0, len(keys), 2):
        row: list[InlineKeyboardButton] = []
        for k in keys[i : i + 2]:
            icon = REASON_FALLBACK_ICONS.get(k, "•")
            label = sc(REASON_LABELS[k])
            row.append(InlineKeyboardButton(f"{icon} {label}", callback_data=f"rep_reason:{k}"))
        rows.append(row)

    rows.append([InlineKeyboardButton(f"❌ {sc('cancel')}", callback_data="rep_cancel")])
    return InlineKeyboardMarkup(rows)
