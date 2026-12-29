import asyncio
import random
import re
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
    INTER_LINK_MAX_DELAY,
    INTER_LINK_MIN_DELAY,
    LONG_PAUSE_EVERY,
    LONG_PAUSE_MAX,
    LONG_PAUSE_MIN,
    MAX_CONCURRENT_ACCOUNTS,
    MAX_REPORT_DELAY,
    MIN_REPORT_DELAY,
    REPORTS_PER_ACCOUNT,
)
from database import load_sessions
from reasons import TAKEDOWN_MODES, build_report_request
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
    client: Client, chat_info: dict[str, Any] | None
) -> tuple[Any, str | None]:
    if not chat_info:
        return None, "NO_CHAT_INFO"

    ctype = chat_info.get("type")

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
    takedown_mode: str | None = None,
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

    mode_label = TAKEDOWN_MODES.get(takedown_mode or "", "Standard")
    total_planned = len(sessions) * len(msg_items) * REPORTS_PER_ACCOUNT
    status_msg = await message.reply_text(
        f"{q(sc('batch started') + f' ({batch_id})')}\n"
        f"{q(sc('target') + ': ' + esc(target_label))}\n"
        f"{q(sc('type') + ': ' + esc(mode_label))}\n"
        f"{q(sc('reason') + ': ' + esc(reason_label))}\n"
        f"{q(sc('accounts') + f': {len(sessions)} | ' + sc('planned') + f': {total_planned}')}",
        reply_markup=cancel_kb,
    )

    sem = asyncio.Semaphore(max(1, MAX_CONCURRENT_ACCOUNTS))
    stats_lock = asyncio.Lock()
    stats: dict[str, Any] = {
        "sent": 0,
        "failed": 0,
        "flood": 0,
        "cancelled": False,
        "last_err": "",
        "err_counts": {},
    }

    def _record_err(key: str, count: int = 1) -> None:
        stats["last_err"] = key
        stats["err_counts"][key] = stats["err_counts"].get(key, 0) + count

    async def worker(idx: int, acc: dict[str, Any]) -> None:
        async with sem:
            if cancel_event.is_set():
                async with stats_lock:
                    stats["cancelled"] = True
                return

            client = Client(
                name=f"rep_{batch_id}_{idx}_{random.randint(1000, 9999)}",
                api_id=API_ID,
                api_hash=API_HASH,
                session_string=acc.get("session_string", ""),
                in_memory=True,
                no_updates=True,
                sleep_threshold=5,
            )
            try:
                await client.start()
                for item in msg_items:
                    if cancel_event.is_set():
                        async with stats_lock:
                            stats["cancelled"] = True
                        break

                    chat_info = item.get("chat") or default_chat
                    peer, peer_err = await _ensure_peer(client, chat_info)
                    if peer is None:
                        async with stats_lock:
                            stats["failed"] += REPORTS_PER_ACCOUNT
                            _record_err(peer_err or "PEER_UNRESOLVED", REPORTS_PER_ACCOUNT)
                        continue

                    msg_id = item.get("msg_id")
                    msg_ids = [msg_id] if isinstance(msg_id, int) else None

                    for r_num in range(1, REPORTS_PER_ACCOUNT + 1):
                        if cancel_event.is_set():
                            async with stats_lock:
                                stats["cancelled"] = True
                            break

                        req = build_report_request(
                            peer,
                            msg_ids,
                            reason_key,
                            report_text,
                            takedown_mode=takedown_mode,
                        )
                        try:
                            await client.invoke(req)
                            async with stats_lock:
                                stats["sent"] += 1
                        except FloodWait as fw:
                            async with stats_lock:
                                stats["flood"] += 1
                                _record_err(f"FLOOD_WAIT_{fw.value}", 1)
                            await asyncio.sleep(min(float(fw.value), 12.0))
                        except RPCError as e:
                            async with stats_lock:
                                stats["failed"] += 1
                                _record_err(str(e.NAME or e.CODE or type(e).__name__), 1)

                        if r_num < REPORTS_PER_ACCOUNT and not cancel_event.is_set():
                            if LONG_PAUSE_EVERY > 0 and r_num % LONG_PAUSE_EVERY == 0:
                                await asyncio.sleep(random.uniform(LONG_PAUSE_MIN, LONG_PAUSE_MAX))
                            else:
                                await asyncio.sleep(random.uniform(MIN_REPORT_DELAY, MAX_REPORT_DELAY))

                    if not cancel_event.is_set():
                        await asyncio.sleep(random.uniform(INTER_LINK_MIN_DELAY, INTER_LINK_MAX_DELAY))
            except Exception as e:
                async with stats_lock:
                    stats["failed"] += 1
                    _record_err(type(e).__name__, 1)
            finally:
                try:
                    if client.is_connected:
                        await client.stop()
                except Exception:
                    pass

    async def progress_updater() -> None:
        while not cancel_event.is_set():
            await asyncio.sleep(1.5)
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
    tasks = [asyncio.create_task(worker(i, acc)) for i, acc in enumerate(sessions, start=1)]
    await asyncio.gather(*tasks, return_exceptions=True)
    cancel_event.set()
    updater_task.cancel()
    _ACTIVE_BATCHES.pop(batch_id, None)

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
