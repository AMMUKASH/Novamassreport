import os

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass


def _parse_ids(raw: str) -> set[int]:
    ids: set[int] = set()
    for part in (raw or "").split(","):
        part = part.strip()
        if part.isdigit():
            ids.add(int(part))
    return ids


API_ID: int = int(os.getenv("API_ID", "33295292"))
API_HASH: str = os.getenv("API_HASH", "30b8feaf998eebd94ae1853550fed543")
BOT_TOKEN: str = os.getenv("BOT_TOKEN", "9067112837:AAFIBk9AKmyR-W4VMa0ZQyWnEvnwFXiW-iw")

OWNER_ID: int = int(os.getenv("OWNER_ID", "8724182918"))
OWNER_USERNAME: str = os.getenv("OWNER_USERNAME", "@CoderNova")
BOT_USERNAME: str = os.getenv("BOT_USERNAME", "@Novamassreportbot")

MONGO_URI: str = os.getenv("MONGO_URI", "")
MONGO_DB_NAME: str = os.getenv("MONGO_DB_NAME", "nova_bot")

START_IMG_URL: str = os.getenv("START_IMG_URL", "https://files.catbox.moe/rk54x0.jpg")

REPORTS_PER_ACCOUNT: int = int(os.getenv("REPORTS_PER_ACCOUNT", "50"))
MAX_CONCURRENT_ACCOUNTS: int = int(os.getenv("MAX_CONCURRENT_ACCOUNTS", "10"))

MIN_REPORT_DELAY: float = float(os.getenv("MIN_REPORT_DELAY", "0.4"))
MAX_REPORT_DELAY: float = float(os.getenv("MAX_REPORT_DELAY", "1.2"))
LONG_PAUSE_EVERY: int = int(os.getenv("LONG_PAUSE_EVERY", "20"))
LONG_PAUSE_MIN: float = float(os.getenv("LONG_PAUSE_MIN", "3.0"))
LONG_PAUSE_MAX: float = float(os.getenv("LONG_PAUSE_MAX", "7.0"))

INTER_LINK_MIN_DELAY: float = float(os.getenv("INTER_LINK_MIN_DELAY", "0.6"))
INTER_LINK_MAX_DELAY: float = float(os.getenv("INTER_LINK_MAX_DELAY", "1.5"))

INITIAL_SUDO_IDS: set[int] = _parse_ids(os.getenv("SUDO_IDS", ""))
PORT: int = int(os.getenv("PORT", "10000"))
