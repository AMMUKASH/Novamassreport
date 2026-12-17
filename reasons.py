from pyrogram.raw import types
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from typography import sc

REPORT_OPTIONS: list[tuple[str, str]] = [
    ("dont_like", "I don't like it"),
    ("child_abuse", "Child abuse"),
    ("violence", "Violence"),
    ("illegal_goods", "Illegal goods and services"),
    ("illegal_adult", "Illegal adult content"),
    ("personal_data", "Personal data"),
    ("scam_fraud", "Scam or fraud"),
    ("copyright", "Copyright"),
    ("spam", "Spam"),
    ("other", "Other"),
    ("not_illegal_takedown", "It's not illegal, but must be taken down"),
]

REASON_LABELS: dict[str, str] = dict(REPORT_OPTIONS)


def _safe_raw_reason(attr_name: str):
    cls = getattr(types, attr_name, None)
    return cls() if callable(cls) else types.InputReportReasonOther()


def get_report_reason(reason_key: str):
    mapping = {
        "child_abuse": _safe_raw_reason("InputReportReasonChildAbuse"),
        "violence": _safe_raw_reason("InputReportReasonViolence"),
        "illegal_goods": _safe_raw_reason("InputReportReasonIllegalDrugs"),
        "illegal_adult": _safe_raw_reason("InputReportReasonPornography"),
        "personal_data": _safe_raw_reason("InputReportReasonPersonalDetails"),
        "scam_fraud": _safe_raw_reason("InputReportReasonFake"),
        "copyright": _safe_raw_reason("InputReportReasonCopyright"),
        "spam": _safe_raw_reason("InputReportReasonSpam"),
        "dont_like": types.InputReportReasonOther(),
        "other": types.InputReportReasonOther(),
        "not_illegal_takedown": types.InputReportReasonOther(),
    }
    return mapping.get(reason_key, types.InputReportReasonOther())


def build_report_keyboard(per_row: int = 2) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    current_row: list[InlineKeyboardButton] = []

    for key, label in REPORT_OPTIONS:
        current_row.append(InlineKeyboardButton(sc(label), callback_data=f"rep_reason:{key}"))
        if len(current_row) == per_row:
            rows.append(current_row)
            current_row = []

    if current_row:
        rows.append(current_row)

    rows.append([InlineKeyboardButton(sc("cancel"), callback_data="rep_cancel")])
    return InlineKeyboardMarkup(rows)
