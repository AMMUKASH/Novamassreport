import threading
from typing import Any
from pymongo import MongoClient
from pymongo.errors import PyMongoError
from config import INITIAL_SUDO_IDS, MONGO_DB_NAME, MONGO_URI, OWNER_ID

_lock = threading.Lock()
_client: MongoClient | None = None


def _get_db():
    global _client
    with _lock:
        if _client is None:
            _client = MongoClient(
                MONGO_URI,
                serverSelectionTimeoutMS=8000,
                connectTimeoutMS=8000,
                retryWrites=True,
            )
        return _client[MONGO_DB_NAME]


def is_owner(user_id: int | None) -> bool:
    return bool(user_id is not None and user_id == OWNER_ID)


def get_sudo_ids() -> set[int]:
    sudo_set = set(INITIAL_SUDO_IDS)
    try:
        col = _get_db()["sudo_users"]
        for doc in col.find({}, {"_id": 0, "user_id": 1}):
            uid = doc.get("user_id")
            if isinstance(uid, int):
                sudo_set.add(uid)
    except PyMongoError:
        pass
    return sudo_set


def is_authorized(user_id: int | None) -> bool:
    if user_id is None:
        return False
    if user_id == OWNER_ID:
        return True
    return user_id in get_sudo_ids()


def add_sudo(user_id: int) -> bool:
    if user_id == OWNER_ID:
        return True
    try:
        col = _get_db()["sudo_users"]
        col.update_one(
            {"user_id": user_id},
            {"$set": {"user_id": user_id}},
            upsert=True,
        )
        return True
    except PyMongoError:
        return False


def remove_sudo(user_id: int) -> bool:
    if user_id == OWNER_ID:
        return False
    try:
        col = _get_db()["sudo_users"]
        col.delete_one({"user_id": user_id})
        return True
    except PyMongoError:
        return False


def load_sessions() -> list[dict[str, Any]]:
    try:
        col = _get_db()["accounts"]
        docs = list(col.find({}, {"_id": 0}))
        return docs if isinstance(docs, list) else []
    except PyMongoError:
        return []


def upsert_session(entry: dict[str, Any]) -> bool:
    try:
        col = _get_db()["accounts"]
        query: dict[str, Any] = {}
        if entry.get("user_id") is not None:
            query = {"user_id": entry["user_id"]}
        elif entry.get("phone"):
            query = {"phone": entry["phone"]}
        else:
            return False

        existing = col.find_one(query, {"_id": 0}) or {}
        clean_update = {k: v for k, v in entry.items() if v is not None}
        merged = {**existing, **clean_update}

        col.update_one(query, {"$set": merged}, upsert=True)
        return True
    except PyMongoError:
        return False


def replace_all_sessions(sessions: list[dict[str, Any]]) -> bool:
    try:
        col = _get_db()["accounts"]
        for acc in sessions:
            if acc.get("user_id") is not None:
                col.update_one(
                    {"user_id": acc["user_id"]},
                    {"$set": {k: v for k, v in acc.items() if v is not None}},
                    upsert=True,
                )
            elif acc.get("phone"):
                col.update_one(
                    {"phone": acc["phone"]},
                    {"$set": {k: v for k, v in acc.items() if v is not None}},
                    upsert=True,
                )
        return True
    except PyMongoError:
        return False


def clear_all_sessions() -> int:
    try:
        col = _get_db()["accounts"]
        res = col.delete_many({})
        return int(res.deleted_count)
    except PyMongoError:
        return 0
