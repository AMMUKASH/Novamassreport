import asyncio
import random
import re
import time
import uuid
from typing import Any
from pyrogram import Client
from pyrogram.errors import (
    ChannelPrivate,
    FloodWait,
    InviteHashExpired,
    InviteRequestSent,
    PeerIdInvalid,
    RPCError,
    UserAlreadyParticipant,
)
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message
from config import (
    API_HASH,
    API_ID,
    REPORT_INTERVAL_SECONDS,
    REPORTS_PER_ACCOUNT,
)
from database import load_sessions
from reasons import TARGET_TYPES, build_report_request, is_peer_only_target
from typography import esc, q, sc

_ACTIVE_BATCHES: dict[str, asyncio.Event] = {}


def cancel_active_batch(batch_id: str) -> bool:
    ev = _ACTIVE_BATCHES.get(batch_id)
    if ev is None:
        return False
    ev.set()
    return True


def parse_target_chat(raw: str) -> dict[str, Any]:
    text = (raw or "").strip()

    if text.isdigit():
        return {"type": "user_id", "user_id": int(text), "raw": text}

    open_id_match = re.search(r"(?:https?://)?t\.me/([A-Za-z0-9_]+)/(\d+)$", text)
    invite_match = re.search(r"(?:https?://)?t\.me/(?:\+|joinchat/)([A-Za-z0-9_-]+)", text)
    if invite_match:
        return {
            "type": "invite",
            "invite_hash": invite_match.group(1),
            "invite_url": f"https://t.me/+{invite_match.group(1)}",
            "raw": text,
        }

    private_match = re.search(r"(?:https?://)?t\.me/c/(\d+)(?:/(\d+))?", text)
    if private_match:
        channel_id = int(f"-100{private_match.group(1)}")
        msg_id = int(private_match.group(2)) if private_match.group(2) else None
        return {"type": "private", "chat_id": channel_id, "msg_id": msg_id, "raw": text}

    public_match = re.search(r"(?:https?://)?t\.me/([A-Za-z0-9_]+)(?:/(\d+))?", text)
    if public_match:
        username = public_match.group(1)
        msg_id = int(public_match.group(2)) if public_match.group(2) else None
        return {"type": "public", "username": username, "msg_id": msg_id, "raw": text}

    username = text.lstrip("@")
    if open_id_match:
        username = open_id_match.group(1)
    return {"type": "public", "username": username, "msg_id": None, "raw": text}


def parse_message_links(raw_text: str, default_chat: dict[str, Any] | None) -> list[dict[str, Any]]:
    cleaned = (raw_text or "").strip()
    if not cleaned or cleaned == "-":
        return [{"chat": default_chat, "msg_id": None}]

    tokens = re.split(r"[\s,]+", cleaned)
    items: list[dict[str, Any]] = []
    for tok in tokens:
        t = tok.strip()
        if not t:
            continue
        if t.isdigit():
            items.append({"chat": default_chat, "msg_id": int(t)})
            continue
        info = parse_target_chat(t)
        if info.get("type") == "private" and default_chat and default_chat.get("type") == "invite":
            info = {**default_chat, "chat_id": info.get("chat_id"), "msg_id": info.get("msg_id")}
        items.append({"chat": info, "msg_id": info.get("msg_id")})

    return items or [{"chat": default_chat, "msg_id": None}]


async def _warm_dialog_peer(client: Client, target_chat_id: int | None = None):
    async for dialog in client.get_dialogs(limit=50):
        chat = dialog.chat
        if target_chat_id is not None and chat.id == target_chat_id:
            return await client.resolve_peer(chat.id)
    if target_chat_id is not None:
        return await client.resolve_peer(target_chat_id)
    return None


async def _ensure_peer(
    client: Client, chat_info: dict[str, Any] | None, target_type: str | None = None
) -> tuple[Any, str | None]:
    if not chat_info:
        return None, "NO_CHAT_INFO"

    ctype = chat_info.get("type")

    if ctype == "user_id":
        uid = chat_info.get("user_id")
        try:
            return await client.resolve_peer(uid), None
        except RPCError as e:
            return None, e.NAME or "USER_ID_UNRESOLVED"

    if ctype == "invite":
        invite_hash = chat_info.get("invite_hash")
        invite_url = chat_info.get("invite_url") or f"https://t.me/+{invite_hash}"
        target_chat_id = chat_info.get("chat_id")
        try:
            chat = await client.join_chat(invite_url)
            return await client.resolve_peer(chat.id), None
        except UserAlreadyParticipant:
            try:
                if target_chat_id is not None:
                    return await client.resolve_peer(target_chat_id), None
                chat = await client.get_chat(invite_url)
                return await client.resolve_peer(chat.id), None
            except RPCError:
                try:
                    peer = await _warm_dialog_peer(client, target_chat_id)
                    return peer, None
                except RPCError as e:
                    return None, e.NAME or "ALREADY_PARTICIPANT_UNRESOLVED"
        except (InviteHashExpired, InviteRequestSent, ChannelPrivate, PeerIdInvalid) as e:
            return None, e.NAME or type(e).__name__
        except RPCError as e:
            return None, e.NAME or str(e.CODE or "INVITE_JOIN_FAILED")

    if ctype == "private":
        chat_id = chat_info.get("chat_id")
        try:
            return await client.resolve_peer(chat_id), None
        except RPCError:
            try:
                peer = await _warm_dialog_peer(client, chat_id)
                return peer, None
            except (ChannelPrivate, PeerIdInvalid) as e:
                return None, e.NAME or "PRIVATE_GROUP_NOT_JOINED"
            except RPCError as e:
                return None, e.NAME or str(e.CODE or "PRIVATE_PEER_UNRESOLVED")

    username = chat_info.get("username")
    if not username:
        return None, "MISSING_USERNAME"
    try:
        return await client.resolve_peer(username), None
    except RPCError:
        if is_peer_only_target(target_type):
            return None, "PEER_UNRESOLVED"
        try:
            chat = await client.join_chat(username)
            return await client.resolve_peer(chat.id), None
        except UserAlreadyParticipant:
            try:
                return await client.resolve_peer(username), None
            except RPCError as e:
                return None, e.NAME or "PUBLIC_UNRESOLVED"
        except RPCError as e:
            return None, e.NAME or str(e.CODE or "PUBLIC_JOIN_FAILED")


async def start_report_batch(
    message: Message,
    target_label: str,
    msg_items: list[dict[str, Any]],
    reason_key: str,
    reason_label: str,
    report_text: str,
    default_chat: dict[str, Any] | None = None,
    caller_id: int | None = None,
    target_type: str | None = "group",
) -> None:
    actor_id = (
        caller_id
        if caller_id is not None
        else (message.from_user.id if message.from_user else None)
    )
    sessions = load_sessions(actor_id=actor_id)
    if not sessions:
        await message.reply_text(q(sc("no accounts saved for your access. use /login")))
        return

    batch_id = uuid.uuid4().hex[:8]
    cancel_event = asyncio.Event()
    _ACTIVE_BATCHES[batch_id] = cancel_event

    cancel_kb = InlineKeyboardMarkup(
        [[InlineKeyboardButton(f"🛑 {sc('cancel batch')}", callback_data=f"batch_cancel:{batch_id}")]]
    )

    icon, sc_name = TARGET_TYPES.get(target_type or "group", ("👥", "ɢʀᴏᴜᴩ"))
    mode_label = f"{icon} {sc_name}"
    effective_items = (
        [{"chat": default_chat, "msg_id": None}]
        if is_peer_only_target(target_type)
        else msg_items
    )
    total_planned = len(sessions) * len(effective_items) * REPORTS_PER_ACCOUNT

    status_msg = await message.reply_text(
        f"{q(sc('batch started') + f' ({batch_id})')}\n"
        f"{q(sc('target') + ': ' + esc(target_label))}\n"
        f"{q(sc('type') + ': ' + esc(mode_label))}\n"
        f"{q(sc('reason') + ': ' + esc(reason_label))}\n"
        f"{q(sc('pacing') + f': 1/{REPORT_INTERVAL_SECONDS:g}s | ' + sc('planned') + f': {total_planned}')}",
        reply_markup=cancel_kb,
    )

    clients: list[Client] = []
    for idx, acc in enumerate(sessions, start=1):
        sess = acc.get("session_string") or ""
        if not sess:
            continue
        clients.append(
            Client(
                name=f"rep_{batch_id}_{idx}_{random.randint(1000, 9999)}",
                api_id=API_ID,
                api_hash=API_HASH,
                session_string=sess,
                in_memory=True,
                no_updates=True,
                sleep_threshold=5,
            )
        )

    if not clients:
        _ACTIVE_BATCHES.pop(batch_id, None)
        await status_msg.edit_text(q(sc("no valid session strings found.")))
        return

    stats: dict[str, Any] = {
        "sent": 0,
        "failed": 0,
        "flood": 0,
        "cancelled": False,
        "err_counts": {},
    }

    def _record_err(key: str, count: int = 1) -> None:
        stats["err_counts"][key] = stats["err_counts"].get(key, 0) + count

    active_clients: list[tuple[int, Client]] = []
    for i, c in enumerate(clients, start=1):
        try:
            await c.start()
            active_clients.append((i, c))
        except Exception as e:
            stats["failed"] += 1
            _record_err(f"START_{type(e).__name__}", 1)

    if not active_clients:
        _ACTIVE_BATCHES.pop(batch_id, None)
        await status_msg.edit_text(q(sc("failed to start any account session.")))
        return

    peer_cache: dict[tuple[int, str], tuple[Any, str | None]] = {}

    async def get_cached_peer(client_idx: int, client: Client, chat_info: dict[str, Any] | None):
        key = (client_idx, str(chat_info))
        if key not in peer_cache:
            peer_cache[key] = await _ensure_peer(client, chat_info, target_type=target_type)
        return peer_cache[key]

    queue: list[tuple[int, Client, dict[str, Any]]] = []
    for _ in range(REPORTS_PER_ACCOUNT):
        for item in effective_items:
            for client_idx, client in active_clients:
                queue.append((client_idx, client, item))

    async def progress_updater() -> None:
        while not cancel_event.is_set():
            await asyncio.sleep(2.0)
            line = (
                f"{sc('sent')}: {stats['sent']} | "
                f"{sc('failed')}: {stats['failed']} | "
                f"{sc('flood')}: {stats['flood']}"
            )
            try:
                await status_msg.edit_text(
                    f"{q(sc('batch running') + f' ({batch_id})')}\n{q(line)}",
                    reply_markup=cancel_kb,
                )
            except Exception:
                pass

    updater_task = asyncio.create_task(progress_updater())
    interval = max(0.2, float(REPORT_INTERVAL_SECONDS))

    try:
        for client_idx, client, item in queue:
            if cancel_event.is_set():
                stats["cancelled"] = True
                break

            tick_start = time.monotonic()
            chat_info = item.get("chat") or default_chat
            peer, peer_err = await get_cached_peer(client_idx, client, chat_info)
            if peer is None:
                stats["failed"] += 1
                _record_err(peer_err or "PEER_UNRESOLVED", 1)
            else:
                msg_id = item.get("msg_id")
                msg_ids = (
                    [msg_id]
                    if (isinstance(msg_id, int) and not is_peer_only_target(target_type))
                    else None
                )
                req = build_report_request(
                    peer,
                    msg_ids,
                    reason_key,
                    report_text,
                    target_type=target_type,
                )
                try:
                    await client.invoke(req)
                    stats["sent"] += 1
                except FloodWait as fw:
                    stats["flood"] += 1
                    _record_err(f"FLOOD_WAIT_{fw.value}", 1)
                    await asyncio.sleep(min(float(fw.value), 10.0))
                except RPCError as e:
                    stats["failed"] += 1
                    _record_err(str(e.NAME or e.CODE or type(e).__name__), 1)

            elapsed = time.monotonic() - tick_start
            remain = interval - elapsed
            if remain > 0 and not cancel_event.is_set():
                await asyncio.sleep(remain)
    finally:
        cancel_event.set()
        updater_task.cancel()
        _ACTIVE_BATCHES.pop(batch_id, None)
        for _, c in active_clients:
            try:
                if c.is_connected:
                    await c.stop()
            except Exception:
                pass

    state_label = "cancelled" if stats["cancelled"] else "completed"
    err_summary = ""
    if stats["err_counts"]:
        parts = [f"{k}:{v}" for k, v in stats["err_counts"].items()]
        err_summary = f"\n{q(sc('errors') + ': ' + esc(', '.join(parts)))}"

    sent_n = stats["sent"]
    failed_n = stats["failed"]
    flood_n = stats["flood"]

    try:
        await status_msg.edit_text(
            f"{q(sc(f'batch {state_label}') + f' ({batch_id})')}\n"
            f"{q(sc('type') + ': ' + esc(mode_label))}\n"
            f"{q(sc('sent') + f': {sent_n}')}\n"
            f"{q(sc('failed') + f': {failed_n}')}\n"
            f"{q(sc('floodwaits') + f': {flood_n}')}"
            f"{err_summary}"
        )
    except Exception:
        pass
