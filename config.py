import os
from dotenv import load_dotenv

load_dotenv()


def _parse_ids(raw: str) -> set[int]:
    ids: set[int] = set()
    for part in raw.split(","):
        part = part.strip()
        if part.isdigit():
            ids.add(int(part))
    return ids


API_ID: int = int(os.getenv("API_ID", "33295292"))
API_HASH: str = os.getenv("API_HASH", "30b8feaf998eebd94ae1853550fed543")
BOT_TOKEN: str = os.getenv("BOT_TOKEN", "9249873208:AAE9_uisarGxf8aK5v5LBhORcUL0nxZUL1g")

OWNER_ID: int = int(os.getenv("OWNER_ID", "8724182918"))
OWNER_USERNAME: str = os.getenv("OWNER_USERNAME", "@CoderNova")
BOT_USERNAME: str = os.getenv("BOT_USERNAME", "@Novamssbot")

MONGO_URI: str = os.getenv(
    "MONGO_URI",
    "mongodb+srv://gyt31202_db_user:B3WGTyQXfiu4N17D@nova.xrm7mhz.mongodb.net/nova_bot?retryWrites=true&w=majority",
)
MONGO_DB_NAME: str = os.getenv("MONGO_DB_NAME", "nova_bot")

START_IMG_URL: str = os.getenv("START_IMG_URL", "https://files.catbox.moe/rk54x0.jpg")
REPORTS_PER_ACCOUNT: int = int(os.getenv("REPORTS_PER_ACCOUNT", "50"))
MAX_CONCURRENT_ACCOUNTS: int = int(os.getenv("MAX_CONCURRENT_ACCOUNTS", "4"))

MIN_REPORT_DELAY: float = float(os.getenv("MIN_REPORT_DELAY", "8.0"))
MAX_REPORT_DELAY: float = float(os.getenv("MAX_REPORT_DELAY", "18.0"))
LONG_PAUSE_EVERY: int = int(os.getenv("LONG_PAUSE_EVERY", "12"))
LONG_PAUSE_MIN: float = float(os.getenv("LONG_PAUSE_MIN", "25.0"))
LONG_PAUSE_MAX: float = float(os.getenv("LONG_PAUSE_MAX", "45.0"))

INITIAL_SUDO_IDS: set[int] = _parse_ids(os.getenv("SUDO_IDS", ""))
PORT: int = int(os.getenv("PORT", "10000"))
