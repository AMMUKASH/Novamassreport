import asyncio
import random
import re
from pyrogram import Client
from pyrogram.errors import FloodWait, RPCError, UserAlreadyParticipant
from pyrogram.raw import functions
from pyrogram.types import Message
from config import API_HASH, API_ID, MAX_CONCURRENT_ACCOUNTS, REPORTS_PER_ACCOUNT
from database import load_sessions
from reasons import get_report_reason
from typography import esc, q, sc


def parse_target_chat(raw_target: str) -> dict:
    """Parse @username, public t.me/<user>, private t.me/c/<id>, or invite link."""
    t = raw_target.strip()

    # Private supergroup link: https://t.me/c/1234567890 or https://t.me/c/1234567890/55
    priv_match = re.match(r"^(?:https?://)?(?:t\.me|telegram\.me)/c/(\d+)(?:/(\d+))?/?$", t)
    if priv_match:
        raw_id = priv_match.group(1)
        msg_id = int(priv_match.group(2)) if priv_match.group(2) else None
        peer_id = int(f"-100{raw_id}")
        return {"kind": "peer", "peer_id": peer_id, "msg_id": msg_id}

    # Invite link: https://t.me/+Hash or https://t.me/joinchat/Hash
    inv_match = re.match(
        r"^(?:https?://)?(?:t\.me|telegram\.me)/(?:\+|joinchat/)([A-Za-z0-9_-]+)/?$",
        t,
    )
    if inv_match:
        return {"kind": "invite", "hash": inv_match.group(1), "msg_id": None}

    # Public username or public message link: https://t.me/username/55 or @username
    pub_match = re.match(r"^(?:https?://)?(?:t\.me|telegram\.me)/([A-Za-z0-9_]+)(?:/(\d+))?/?$", t)
    if pub_match:
        uname = pub_match.group(1)
        msg_id = int(pub_match.group(2)) if pub_match.group(2) else None
        return {"kind": "username", "username": f"@{uname}", "msg_id": msg_id}

    return {"kind": "username", "username": t if t.startswith("@") else t, "msg_id": None}


def parse_message_links(raw_text: str, default_chat: dict) -> list[dict]:
    """
    Parse multiple message links (one per line, space, or comma separated).
    Returns list of {"peer_ref": ..., "msg_id": int | None}.
    """
    cleaned = raw_text.strip()
    if not cleaned or cleaned == "-":
        return [{"chat": default_chat, "msg_id": default_chat.get("msg_id")}]

    tokens = re.split(r"[\s,]+", cleaned)
    items: list[dict] = []

    for tok in tokens:
        tok = tok.strip()
        if not tok:
            continue

        # Direct message ID if user typed numbers
        if tok.isdigit():
            items.append({"chat": default_chat, "msg_id": int(tok)})
            continue

        parsed = parse_target_chat(tok)
        items.append({"chat": parsed, "msg_id": parsed.get("msg_id")})

    return items if items else [{"chat": default_chat, "msg_id": default_chat.get("msg_id")}]


async def _resolve_chat_peer(app: Client, chat_info: dict):
    kind = chat_info.get("kind")
    if kind == "peer":
        return await app.resolve_peer(chat_info["peer_id"])
    if kind == "invite":
        invite_hash = chat_info["hash"]
        try:
            res = await app.invoke(functions.messages.ImportChatInvite(hash=invite_hash))
            if getattr(res, "chats", None):
                chat = res.chats[0]
                return await app.resolve_peer(
                    int(f"-100{chat.id}") if getattr(chat, "megagroup", False) or getattr(chat, "broadcast", False) else -chat.id
                )
        except UserAlreadyParticipant:
            pass
        except RPCError:
            pass
        return None
    return await app.resolve_peer(chat_info["username"])


async def _safe_edit(msg: Message, text: str) -> None:
    try:
        await msg.edit_text(text)
    except Exception:
        pass


async def _run_single_account(
    acc_index: int,
    total_accounts: int,
    acc: dict,
    target_label: str,
    msg_items: list[dict],
    reason_key: str,
    reason_label: str,
    report_text: str,
    status_msg: Message,
    tracker: dict,
    edit_lock: asyncio.Lock,
) -> None:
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

    try:
        await app.start()
        me = await app.get_me()
        acc_label = str(me.id)

        # Har message item ke liye REPORTS_PER_ACCOUNT reports bhejein
        for item in msg_items:
            peer = await _resolve_chat_peer(app, item["chat"])
            if peer is None:
                async with edit_lock:
                    tracker["total_errors"] += 1
                    tracker["last_info"] = f"acc {acc_index} peer resolve failed"
                continue

            msg_id = item.get("msg_id")
            attempt = 1
            while attempt <= REPORTS_PER_ACCOUNT:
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
                        if tracker["total_sent"] % 5 == 0:
                            should_update = True
                            snapshot = (
                                f"{q(sc('target') + ': ' + esc(target_label))}\n"
                                f"{q(sc('reason') + ': ' + esc(reason_label))}\n"
                                f"{q(sc('total reports sent') + ': ' + str(tracker['total_sent']) + ' / ' + str(tracker['grand_target']))}\n"
                                f"{q(sc('latest') + ': ' + esc(tracker['last_info']))}"
                            )

                    if should_update:
                        await _safe_edit(status_msg, snapshot)

                    attempt += 1
                    await asyncio.sleep(random.uniform(2.5, 6.0))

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
                    await _safe_edit(status_msg, snapshot)
                    await asyncio.sleep(wait_sec)

                except RPCError as e:
                    async with edit_lock:
                        tracker["total_errors"] += 1
                        tracker["last_info"] = f"acc {acc_index} rpc {e.NAME or e.CODE}"
                    attempt += 1
                    await asyncio.sleep(random.uniform(2.5, 5.0))

                except Exception as e:
                    async with edit_lock:
                        tracker["total_errors"] += 1
                        tracker["last_info"] = f"acc {acc_index} err {type(e).__name__}"
                    attempt += 1
                    await asyncio.sleep(random.uniform(2.5, 5.0))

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
) -> None:
    try:
        sessions = load_sessions()
        if not sessions:
            await message.reply_text(q(sc("no saved accounts found. use /login first.")))
            return

        total_accounts = len(sessions)
        grand_target = total_accounts * len(msg_items) * REPORTS_PER_ACCOUNT

        status_msg = await message.reply_text(
            f"{q(sc('target') + ': ' + esc(target_label))}\n"
            f"{q(sc('links / items') + ': ' + str(len(msg_items)))}\n"
            f"{q(sc('reason') + ': ' + esc(reason_label))}\n"
            f"{q(sc('text') + ': ' + esc(report_text if report_text else 'none'))}\n"
            f"{q(sc('total reports sent') + ': 0 / ' + str(grand_target))}"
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
            async with sem:
                await _run_single_account(
                    acc_index=idx,
                    total_accounts=total_accounts,
                    acc=account,
                    target_label=target_label,
                    msg_items=msg_items,
                    reason_key=reason_key,
                    reason_label=reason_label,
                    report_text=report_text,
                    status_msg=status_msg,
                    tracker=tracker,
                    edit_lock=edit_lock,
                )

        tasks = [
            asyncio.create_task(_guarded(idx, acc))
            for idx, acc in enumerate(sessions, start=1)
        ]
        await asyncio.gather(*tasks, return_exceptions=True)

        await _safe_edit(
            status_msg,
            f"{q(sc('finished'))}\n"
            f"{q(sc('target') + ': ' + esc(target_label))}\n"
            f"{q(sc('reason') + ': ' + esc(reason_label))}\n"
            f"{q(sc('total reports sent') + ': ' + str(tracker['total_sent']) + ' / ' + str(grand_target))}\n"
            f"{q(sc('errors / floods') + ': ' + str(tracker['total_errors']))}\n"
            f"{q(sc('all accounts preserved in database.'))}",
        )
    except Exception as e:
        try:
            await message.reply_text(q(sc("batch error") + f": {esc(type(e).__name__)}"))
        except Exception:
            pass
