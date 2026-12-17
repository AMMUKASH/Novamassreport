import asyncio
import random
import re
from pyrogram import Client
from pyrogram.errors import FloodWait, RPCError, UserAlreadyParticipant
from pyrogram.raw import functions
from pyrogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message
from config import (
    API_HASH,
    API_ID,
    LONG_PAUSE_EVERY,
    LONG_PAUSE_MAX,
    LONG_PAUSE_MIN,
    MAX_CONCURRENT_ACCOUNTS,
    MAX_REPORT_DELAY,
    MIN_REPORT_DELAY,
    REPORTS_PER_ACCOUNT,
)
from database import load_sessions
from reasons import get_report_reason
from typography import esc, q, sc

active_batches: dict[str, asyncio.Event] = {}


def _batch_cancel_keyboard(batch_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton(sc("cancel batch"), callback_data=f"batch_cancel:{batch_id}")]]
    )


def cancel_active_batch(batch_id: str) -> bool:
    ev = active_batches.get(batch_id)
    if not ev:
        return False
    ev.set()
    return True


def parse_target_chat(raw_target: str) -> dict:
    """Parse @username, public t.me/<user>, private t.me/c/<id>, or invite link."""
    t = raw_target.strip()

    priv_match = re.match(r"^(?:https?://)?(?:t\.me|telegram\.me)/c/(\d+)(?:/(\d+))?/?$", t)
    if priv_match:
        raw_id = priv_match.group(1)
        msg_id = int(priv_match.group(2)) if priv_match.group(2) else None
        peer_id = int(f"-100{raw_id}")
        return {"kind": "peer", "peer_id": peer_id, "msg_id": msg_id}

    inv_match = re.match(
        r"^(?:https?://)?(?:t\.me|telegram\.me)/(?:\+|joinchat/)([A-Za-z0-9_-]+)/?$",
        t,
    )
    if inv_match:
        return {"kind": "invite", "hash": inv_match.group(1), "msg_id": None}

    pub_match = re.match(r"^(?:https?://)?(?:t\.me|telegram\.me)/([A-Za-z0-9_]+)(?:/(\d+))?/?$", t)
    if pub_match:
        uname = pub_match.group(1)
        msg_id = int(pub_match.group(2)) if pub_match.group(2) else None
        return {"kind": "username", "username": f"@{uname}", "msg_id": msg_id}

    return {"kind": "username", "username": t if t.startswith("@") else t, "msg_id": None}


def parse_message_links(raw_text: str, default_chat: dict) -> list[dict]:
    """Parse multiple message links (one per line, space, or comma separated)."""
    cleaned = raw_text.strip()
    if not cleaned or cleaned == "-":
        return [{"chat": default_chat, "msg_id": default_chat.get("msg_id")}]

    tokens = re.split(r"[\s,]+", cleaned)
    items: list[dict] = []

    for tok in tokens:
        tok = tok.strip()
        if not tok:
            continue

        if tok.isdigit():
            items.append({"chat": default_chat, "msg_id": int(tok)})
            continue

        parsed = parse_target_chat(tok)
        items.append({"chat": parsed, "msg_id": parsed.get("msg_id")})

    return items if items else [{"chat": default_chat, "msg_id": default_chat.get("msg_id")}]


async def _ensure_joined_and_resolve(
    app: Client,
    chat_info: dict,
    fallback_chat: dict | None = None,
):
    """Resolve peer and automatically join public/invite chats when needed."""
    kind = chat_info.get("kind")

    if kind == "invite":
        invite_hash = chat_info["hash"]
        try:
            res = await app.invoke(functions.messages.ImportChatInvite(hash=invite_hash))
            if getattr(res, "chats", None):
                chat = res.chats[0]
                is_super = bool(
                    getattr(chat, "megagroup", False) or getattr(chat, "broadcast", False)
                )
                peer_id = int(f"-100{chat.id}") if is_super else -int(chat.id)
                return await app.resolve_peer(peer_id)
        except UserAlreadyParticipant:
            pass
        except RPCError:
            return None

    if kind == "peer":
        try:
            return await app.resolve_peer(chat_info["peer_id"])
        except RPCError:
            if fallback_chat and fallback_chat.get("kind") == "invite":
                return await _ensure_joined_and_resolve(app, fallback_chat, None)
            return None

    uname = chat_info.get("username")
    if not uname:
        return None

    try:
        peer = await app.resolve_peer(uname)
        return peer
    except RPCError:
        pass

    try:
        chat = await app.join_chat(uname)
        return await app.resolve_peer(chat.id)
    except UserAlreadyParticipant:
        try:
            return await app.resolve_peer(uname)
        except RPCError:
            return None
    except RPCError:
        return None


async def _safe_edit(
    msg: Message,
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> None:
    try:
        if reply_markup is not None:
            await msg.edit_text(text, reply_markup=reply_markup)
        else:
            await msg.edit_text(text)
    except Exception:
        pass


async def _sleep_cancellable(seconds: float, cancel_event: asyncio.Event) -> bool:
    """Sleep in small chunks so batch cancellation responds quickly. Returns True if cancelled."""
    remaining = max(0.0, float(seconds))
    step = 0.5
    while remaining > 0:
        if cancel_event.is_set():
            return True
        chunk = min(step, remaining)
        await asyncio.sleep(chunk)
        remaining -= chunk
    return cancel_event.is_set()


async def _run_single_account(
    acc_index: int,
    total_accounts: int,
    acc: dict,
    target_label: str,
    default_chat: dict,
    msg_items: list[dict],
    reason_key: str,
    reason_label: str,
    report_text: str,
    status_msg: Message,
    tracker: dict,
    edit_lock: asyncio.Lock,
    cancel_event: asyncio.Event,
    batch_id: str,
) -> None:
    if cancel_event.is_set():
        return

    session_str = acc.get("session_string")
    if not session_str:
        async with edit_lock:
            tracker["total_errors"] += 1
        return

    app = Client(
        name=f"rep_{acc_index}_{random.randint(10000, 99999)}",
        api_id=API_ID,
        api_hash=API_HASH,
        session_string=session_str,
        in_memory=True,
    )

    acc_label = str(acc.get("user_id") or acc.get("phone") or f"acc#{acc_index}")
    sent_for_acc = 0
    reason_obj = get_report_reason(reason_key)
    kb = _batch_cancel_keyboard(batch_id)

    try:
        await app.start()
        me = await app.get_me()
        acc_label = str(me.id)

        # Agar /report mein invite link diya gaya tha to pehle join kar lein
        if default_chat.get("kind") == "invite":
            await _ensure_joined_and_resolve(app, default_chat, None)
            await asyncio.sleep(random.uniform(1.5, 3.0))

        for item in msg_items:
            if cancel_event.is_set():
                break

            peer = await _ensure_joined_and_resolve(app, item["chat"], default_chat)
            if peer is None:
                async with edit_lock:
                    tracker["total_errors"] += 1
                    tracker["last_info"] = f"acc {acc_index} peer resolve failed"
                continue

            msg_id = item.get("msg_id")
            attempt = 1
            while attempt <= REPORTS_PER_ACCOUNT:
                if cancel_event.is_set():
                    break

                try:
                    if msg_id is not None:
                        await app.invoke(
                            functions.messages.Report(
                                peer=peer,
                                id=[int(msg_id)],
                                reason=reason_obj,
                                message=report_text,
                            )
                        )
                    else:
                        await app.invoke(
                            functions.account.ReportPeer(
                                peer=peer,
                                reason=reason_obj,
                                message=report_text,
                            )
                        )

                    sent_for_acc += 1
                    should_update = False
                    async with edit_lock:
                        tracker["total_sent"] += 1
                        tracker["last_info"] = (
                            f"acc {acc_index}/{total_accounts} ({acc_label}) "
                            f"msg={msg_id or 'peer'} -> {sent_for_acc}"
                        )
                        if tracker["total_sent"] % 5 == 0 or tracker["total_sent"] == tracker["grand_target"]:
                            should_update = True
                            snapshot = (
                                f"{q(sc('target') + ': ' + esc(target_label))}\n"
                                f"{q(sc('reason') + ': ' + esc(reason_label))}\n"
                                f"{q(sc('total reports sent') + ': ' + str(tracker['total_sent']) + ' / ' + str(tracker['grand_target']))}\n"
                                f"{q(sc('latest') + ': ' + esc(tracker['last_info']))}"
                            )

                    if should_update and not cancel_event.is_set():
                        await _safe_edit(status_msg, snapshot, reply_markup=kb)

                    attempt += 1
                    if attempt <= REPORTS_PER_ACCOUNT and not cancel_event.is_set():
                        if LONG_PAUSE_EVERY > 0 and sent_for_acc % LONG_PAUSE_EVERY == 0:
                            pause_sec = random.uniform(LONG_PAUSE_MIN, LONG_PAUSE_MAX)
                            async with edit_lock:
                                tracker["last_info"] = (
                                    f"acc {acc_index} ({acc_label}) slow pause {pause_sec:.1f}s"
                                )
                            if await _sleep_cancellable(pause_sec, cancel_event):
                                break
                        else:
                            low = min(MIN_REPORT_DELAY, MAX_REPORT_DELAY)
                            high = max(MIN_REPORT_DELAY, MAX_REPORT_DELAY)
                            if await _sleep_cancellable(random.uniform(low, high), cancel_event):
                                break

                except FloodWait as e:
                    wait_sec = min(int(e.value), 60)
                    async with edit_lock:
                        tracker["total_errors"] += 1
                        tracker["last_info"] = f"acc {acc_index} floodwait {e.value}s (wait {wait_sec}s)"
                        snapshot = (
                            f"{q(sc('target') + ': ' + esc(target_label))}\n"
                            f"{q(sc('reason') + ': ' + esc(reason_label))}\n"
                            f"{q(sc('total reports sent') + ': ' + str(tracker['total_sent']) + ' / ' + str(tracker['grand_target']))}\n"
                            f"{q(sc('status') + ': ' + esc(tracker['last_info']))}"
                        )
                    if not cancel_event.is_set():
                        await _safe_edit(status_msg, snapshot, reply_markup=kb)
                    if await _sleep_cancellable(wait_sec, cancel_event):
                        break

                except RPCError as e:
                    async with edit_lock:
                        tracker["total_errors"] += 1
                        tracker["last_info"] = f"acc {acc_index} rpc {e.NAME or e.CODE}"
                    attempt += 1
                    if await _sleep_cancellable(random.uniform(3.0, 6.0), cancel_event):
                        break

                except Exception as e:
                    async with edit_lock:
                        tracker["total_errors"] += 1
                        tracker["last_info"] = f"acc {acc_index} err {type(e).__name__}"
                    attempt += 1
                    if await _sleep_cancellable(random.uniform(3.0, 6.0), cancel_event):
                        break

            if not cancel_event.is_set() and item is not msg_items[-1]:
                if await _sleep_cancellable(random.uniform(10.0, 20.0), cancel_event):
                    break

    except Exception as e:
        async with edit_lock:
            tracker["total_errors"] += 1
            tracker["last_info"] = f"acc {acc_index} ({acc_label}) err {type(e).__name__}"
    finally:
        try:
            if app.is_connected:
                await app.stop()
        except Exception:
            pass


async def start_report_batch(
    message: Message,
    target_label: str,
    msg_items: list[dict],
    reason_key: str,
    reason_label: str,
    report_text: str,
    default_chat: dict | None = None,
) -> None:
    batch_id = f"b_{message.chat.id}_{message.id}_{random.randint(1000, 9999)}"
    cancel_event = asyncio.Event()
    active_batches[batch_id] = cancel_event
    resolved_default_chat = default_chat or (msg_items[0]["chat"] if msg_items else {"kind": "username", "username": target_label})

    try:
        sessions = load_sessions()
        if not sessions:
            await message.reply_text(q(sc("no saved accounts found. use /login first.")))
            return

        total_accounts = len(sessions)
        grand_target = total_accounts * len(msg_items) * REPORTS_PER_ACCOUNT
        kb = _batch_cancel_keyboard(batch_id)

        status_msg = await message.reply_text(
            f"{q(sc('target') + ': ' + esc(target_label))}\n"
            f"{q(sc('links / items') + ': ' + str(len(msg_items)))}\n"
            f"{q(sc('reason') + ': ' + esc(reason_label))}\n"
            f"{q(sc('text') + ': ' + esc(report_text if report_text else 'none'))}\n"
            f"{q(sc('total reports sent') + ': 0 / ' + str(grand_target))}",
            reply_markup=kb,
        )

        tracker = {
            "total_sent": 0,
            "total_errors": 0,
            "grand_target": grand_target,
            "last_info": "starting...",
        }
        edit_lock = asyncio.Lock()
        sem = asyncio.Semaphore(max(1, MAX_CONCURRENT_ACCOUNTS))

        async def _guarded(idx: int, account: dict):
            if cancel_event.is_set():
                return
            async with sem:
                if cancel_event.is_set():
                    return
                await _run_single_account(
                    acc_index=idx,
                    total_accounts=total_accounts,
                    acc=account,
                    target_label=target_label,
                    default_chat=resolved_default_chat,
                    msg_items=msg_items,
                    reason_key=reason_key,
                    reason_label=reason_label,
                    report_text=report_text,
                    status_msg=status_msg,
                    tracker=tracker,
                    edit_lock=edit_lock,
                    cancel_event=cancel_event,
                    batch_id=batch_id,
                )

        tasks = [
            asyncio.create_task(_guarded(idx, acc))
            for idx, acc in enumerate(sessions, start=1)
        ]
        await asyncio.gather(*tasks, return_exceptions=True)

        final_title = "batch cancelled" if cancel_event.is_set() else "finished"
        await _safe_edit(
            status_msg,
            f"{q(sc(final_title))}\n"
            f"{q(sc('target') + ': ' + esc(target_label))}\n"
            f"{q(sc('reason') + ': ' + esc(reason_label))}\n"
            f"{q(sc('total reports sent') + ': ' + str(tracker['total_sent']) + ' / ' + str(grand_target))}\n"
            f"{q(sc('errors / floods') + ': ' + str(tracker['total_errors']))}\n"
            f"{q(sc('all accounts preserved in database.'))}",
            reply_markup=InlineKeyboardMarkup([]),
        )
    except Exception as e:
        try:
            await message.reply_text(q(sc("batch error") + f": {esc(type(e).__name__)}"))
        except Exception:
            pass
    finally:
        active_batches.pop(batch_id, None)
