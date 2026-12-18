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


def build_report_reason_tl(reason_key: str):
    mapping = {
        "spam": types.InputReportReasonSpam(),
        "violence": types.InputReportReasonViolence(),
        "pornography": types.InputReportReasonPornography(),
        "child_abuse": types.InputReportReasonChildAbuse(),
        "copyright": types.InputReportReasonCopyright(),
        "geo_irrelevant": types.InputReportReasonGeoIrrelevant(),
        "fake": types.InputReportReasonFake(),
        "illegal_drugs": types.InputReportReasonIllegalDrugs(),
        "personal_details": types.InputReportReasonPersonalDetails(),
        "terrorism": types.InputReportReasonTerrorism(),
        "other": types.InputReportReasonOther(),
    }
    return mapping.get(reason_key, types.InputReportReasonOther())


def build_report_request(peer, msg_ids: list[int] | None, reason_key: str, message_text: str):
    reason = build_report_reason_tl(reason_key)
    if msg_ids:
        return functions.messages.Report(
            peer=peer,
            id=msg_ids,
            reason=reason,
            message=message_text or "",
        )
    return functions.account.ReportPeer(
        peer=peer,
        reason=reason,
        message=message_text or "",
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
