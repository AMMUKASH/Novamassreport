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
from database import delete_session, load_sessions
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


def _is_usable_session(acc: dict[str, Any]) -> bool:
    if not (acc.get("session_string") or "").strip():
        return False
    status = str(acc.get("status") or "").lower()
    if status.startswith("err_") or "auth_key" in status:
        return False
    return True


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
    raw_sessions = load_sessions(actor_id=actor_id)
    sessions = [acc for acc in raw_sessions if _is_usable_session(acc)]
    if not sessions:
        await message.reply_text(q(sc("no usable accounts saved for your access. use /login")))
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
    wait_seconds = max(3.0, float(REPORT_INTERVAL_SECONDS))

    status_msg = await message.reply_text(
        f"{q(sc('batch started') + f' ({batch_id})')}\n"
        f"{q(sc('target') + ': ' + esc(target_label))}\n"
        f"{q(sc('type') + ': ' + esc(mode_label))}\n"
        f"{q(sc('reason') + ': ' + esc(reason_label))}\n"
        f"{q(sc('pacing') + f': 1/{wait_seconds:g}s | ' + sc('planned') + f': {total_planned}')}",
        reply_markup=cancel_kb,
    )

    stats: dict[str, Any] = {
        "sent": 0,
        "failed": 0,
        "flood": 0,
        "cancelled": False,
        "err_counts": {},
        "dead_removed": [],
        "skipped_issues": len(raw_sessions) - len(sessions),
    }

    def _record_err(key: str, count: int = 1) -> None:
        stats["err_counts"][key] = stats["err_counts"].get(key, 0) + count

    active_clients: list[tuple[int, dict[str, Any], Client]] = []
    for i, acc in enumerate(sessions, start=1):
        sess = acc.get("session_string") or ""
        c = Client(
            name=f"rep_{batch_id}_{i}_{random.randint(1000, 9999)}",
            api_id=API_ID,
            api_hash=API_HASH,
            session_string=sess,
            in_memory=True,
            no_updates=True,
            sleep_threshold=5,
        )
        try:
            await c.start()
            active_clients.append((i, acc, c))
        except Exception as e:
            err_name = getattr(e, "NAME", None) or type(e).__name__
            stats["failed"] += 1
            _record_err(f"START_{err_name}", 1)

            if (
                "AUTH_KEY_UNREGISTERED" in str(err_name).upper()
                or "AUTHKEYUNREGISTERED" in type(e).__name__.upper()
            ):
                uid_acc = acc.get("user_id")
                phone_acc = acc.get("phone")
                removed = delete_session(
                    user_id=uid_acc,
                    phone=phone_acc,
                    actor_id=actor_id,
                )
                label = str(uid_acc or phone_acc or f"acc_{i}")
                if removed:
                    stats["dead_removed"].append(label)
                try:
                    if c.is_connected:
                        await c.stop()
                except Exception:
                    pass

    if not active_clients:
        _ACTIVE_BATCHES.pop(batch_id, None)
        dead_msg = ""
        if stats["dead_removed"]:
            dead_msg = f"\n{q(sc('removed dead sessions') + ': ' + esc(', '.join(stats['dead_removed'])))}"
        await status_msg.edit_text(q(sc("failed to start any account session.")) + dead_msg)
        return

    peer_cache: dict[tuple[int, str], tuple[Any, str | None]] = {}

    async def get_cached_peer(client_idx: int, client: Client, chat_info: dict[str, Any] | None):
        key = (
            client_idx,
            f"{(chat_info or {}).get('type')}:{(chat_info or {}).get('username') or (chat_info or {}).get('chat_id') or (chat_info or {}).get('invite_hash')}",
        )
        if key not in peer_cache:
            peer_cache[key] = await _ensure_peer(client, chat_info, target_type=target_type)
        return peer_cache[key]

    queue: list[tuple[int, Client, dict[str, Any]]] = []
    for _ in range(REPORTS_PER_ACCOUNT):
        for item in effective_items:
            for client_idx, _, client in active_clients:
                queue.append((client_idx, client, item))

    async def progress_updater() -> None:
        while not cancel_event.is_set():
            await asyncio.sleep(3.0)
            top_errs = ""
            if stats["err_counts"]:
                top_items = sorted(stats["err_counts"].items(), key=lambda x: -x[1])[:2]
                top_errs = "\n" + q("errs: " + ", ".join(f"{k}:{v}" for k, v in top_items))
            line = (
                f"{sc('sent')}: {stats['sent']} | "
                f"{sc('failed')}: {stats['failed']} | "
                f"{sc('flood')}: {stats['flood']}"
            )
            try:
                await status_msg.edit_text(
                    f"{q(sc('batch running') + f' ({batch_id})')}\n{q(line)}{top_errs}",
                    reply_markup=cancel_kb,
                )
            except Exception:
                pass

    updater_task = asyncio.create_task(progress_updater())

    try:
        for idx_step, (client_idx, client, item) in enumerate(queue):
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
                    res = await client.invoke(req)
                    if res is False:
                        stats["failed"] += 1
                        _record_err("INVOKE_RETURNED_FALSE", 1)
                    else:
                        stats["sent"] += 1
                except FloodWait as fw:
                    stats["flood"] += 1
                    _record_err(f"FLOOD_WAIT_{fw.value}", 1)
                    await asyncio.sleep(min(float(fw.value), 10.0))
                except RPCError as e:
                    stats["failed"] += 1
                    code_prefix = f"{e.CODE}_" if getattr(e, "CODE", None) else ""
                    _record_err(f"{code_prefix}{e.NAME or type(e).__name__}", 1)

            if idx_step < len(queue) - 1 and not cancel_event.is_set():
                elapsed = time.monotonic() - tick_start
                remain = wait_seconds - elapsed
                if remain > 0:
                    await asyncio.sleep(remain)
                else:
                    await asyncio.sleep(3.0)
    finally:
        cancel_event.set()
        updater_task.cancel()
        _ACTIVE_BATCHES.pop(batch_id, None)
        for _, _, c in active_clients:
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

    dead_summary = ""
    if stats["dead_removed"]:
        dead_summary = f"\n{q(sc('removed dead sessions') + ': ' + esc(', '.join(stats['dead_removed'])))}"

    skipped_summary = ""
    if stats["skipped_issues"]:
        skipped_n = stats["skipped_issues"]
        skipped_summary = "\n" + q(sc("skipped issue accounts") + f": {skipped_n}")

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
            f"{skipped_summary}"
            f"{err_summary}"
            f"{dead_summary}"
        )
    except Exception:
        pass
