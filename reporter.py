import asyncio
import random
from pyrogram import Client
from pyrogram.errors import FloodWait, RPCError
from pyrogram.raw import functions
from pyrogram.types import Message
from config import API_HASH, API_ID, MAX_CONCURRENT_ACCOUNTS, REPORTS_PER_ACCOUNT
from database import load_sessions
from reasons import get_report_reason
from typography import esc, q, sc


async def _safe_edit(msg: Message, text: str) -> None:
    try:
        await msg.edit_text(text)
    except Exception:
        pass


async def _run_single_account(
    acc_index: int,
    total_accounts: int,
    acc: dict,
    target: str,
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
        peer = await app.resolve_peer(target)

        attempt = 1
        while attempt <= REPORTS_PER_ACCOUNT:
            try:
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
                        f"acc {acc_index}/{total_accounts} ({acc_label}) -> "
                        f"{sent_for_acc}/{REPORTS_PER_ACCOUNT}"
                    )
                    if tracker["total_sent"] % 5 == 0 or tracker["total_sent"] == tracker["grand_target"]:
                        should_update = True
                        snapshot = (
                            f"{q(sc('target') + ': ' + esc(target))}\n"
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
                        f"{q(sc('target') + ': ' + esc(target))}\n"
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
    target: str,
    reason_key: str,
    reason_label: str,
    report_text: str,
) -> None:
    try:
        sessions = load_sessions()
        if not sessions:
            await message.reply_text(
                q(sc("no saved accounts found. use /login first."))
            )
            return

        total_accounts = len(sessions)
        grand_target = total_accounts * REPORTS_PER_ACCOUNT

        status_msg = await message.reply_text(
            f"{q(sc('target') + ': ' + esc(target))}\n"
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
                    target=target,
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
            f"{q(sc('target') + ': ' + esc(target))}\n"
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
