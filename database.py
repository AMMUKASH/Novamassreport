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


def _scope_query(actor_id: int | None) -> dict[str, Any]:
    if actor_id is not None and is_owner(actor_id):
        return {}
    return {"added_by": actor_id}


def load_sessions(actor_id: int | None = None) -> list[dict[str, Any]]:
    try:
        col = _get_db()["accounts"]
        query = {} if actor_id is None else _scope_query(actor_id)
        docs = list(col.find(query, {"_id": 0}))
        return docs if isinstance(docs, list) else []
    except PyMongoError:
        return []


def upsert_session(entry: dict[str, Any], actor_id: int | None = None) -> bool:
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

        if actor_id is not None:
            if is_owner(actor_id):
                clean_update["added_by"] = existing.get("added_by", actor_id)
            else:
                clean_update["added_by"] = actor_id

        merged = {**existing, **clean_update}
        col.update_one(query, {"$set": merged}, upsert=True)
        return True
    except PyMongoError:
        return False


def delete_session(
    user_id: int | None = None,
    phone: str | None = None,
    actor_id: int | None = None,
) -> bool:
    try:
        col = _get_db()["accounts"]
        target: dict[str, Any] = {}
        if user_id is not None:
            target["user_id"] = user_id
        elif phone:
            target["phone"] = phone
        else:
            return False

        if actor_id is not None and not is_owner(actor_id):
            target["added_by"] = actor_id

        res = col.delete_one(target)
        return res.deleted_count > 0
    except PyMongoError:
        return False


def replace_all_sessions(sessions: list[dict[str, Any]], actor_id: int | None = None) -> bool:
    try:
        col = _get_db()["accounts"]
        for acc in sessions:
            query: dict[str, Any] = {}
            if acc.get("user_id") is not None:
                query = {"user_id": acc["user_id"]}
            elif acc.get("phone"):
                query = {"phone": acc["phone"]}
            else:
                continue

            if actor_id is not None and not is_owner(actor_id):
                query["added_by"] = actor_id

            existing = col.find_one(query, {"_id": 0}) or {}
            clean_update = {k: v for k, v in acc.items() if v is not None}
            if "added_by" not in clean_update and existing.get("added_by") is not None:
                clean_update["added_by"] = existing["added_by"]

            col.update_one(query, {"$set": clean_update}, upsert=False if (actor_id and not is_owner(actor_id)) else True)
        return True
    except PyMongoError:
        return False


def clear_all_sessions(actor_id: int | None = None) -> int:
    try:
        col = _get_db()["accounts"]
        query = {} if (actor_id is None or is_owner(actor_id)) else {"added_by": actor_id}
        res = col.delete_many(query)
        return int(res.deleted_count)
    except PyMongoError:
        return 0
