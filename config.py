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


API_ID: int = int(os.getenv("API_ID", "0"))
API_HASH: str = os.getenv("API_HASH", "")
BOT_TOKEN: str = os.getenv("BOT_TOKEN", "")

OWNER_ID: int = int(os.getenv("OWNER_ID", "8724182918"))
OWNER_USERNAME: str = os.getenv("OWNER_USERNAME", "@CoderNova")
BOT_USERNAME: str = os.getenv("BOT_USERNAME", "@Novamssbot")

MONGO_URI: str = os.getenv("MONGO_URI", "")
MONGO_DB_NAME: str = os.getenv("MONGO_DB_NAME", "nova_bot")

START_IMG_URL: str = os.getenv("START_IMG_URL", "https://files.catbox.moe/rk54x0.jpg")

REPORTS_PER_ACCOUNT: int = int(os.getenv("REPORTS_PER_ACCOUNT", "50"))
MAX_CONCURRENT_ACCOUNTS: int = int(os.getenv("MAX_CONCURRENT_ACCOUNTS", "1"))
REPORT_INTERVAL_SECONDS: float = float(os.getenv("REPORT_INTERVAL_SECONDS", "3.0"))

MIN_REPORT_DELAY: float = float(os.getenv("MIN_REPORT_DELAY", "3.0"))
MAX_REPORT_DELAY: float = float(os.getenv("MAX_REPORT_DELAY", "3.0"))
LONG_PAUSE_EVERY: int = int(os.getenv("LONG_PAUSE_EVERY", "0"))
LONG_PAUSE_MIN: float = float(os.getenv("LONG_PAUSE_MIN", "0.0"))
LONG_PAUSE_MAX: float = float(os.getenv("LONG_PAUSE_MAX", "0.0"))

INTER_LINK_MIN_DELAY: float = float(os.getenv("INTER_LINK_MIN_DELAY", "3.0"))
INTER_LINK_MAX_DELAY: float = float(os.getenv("INTER_LINK_MAX_DELAY", "3.0"))

INITIAL_SUDO_IDS: set[int] = _parse_ids(os.getenv("SUDO_IDS", ""))
PORT: int = int(os.getenv("PORT", "10000"))
