import asyncio
import random
import time

try:
    asyncio.get_event_loop()
except RuntimeError:
    asyncio.set_event_loop(asyncio.new_event_loop())

from pyrogram import Client, filters
from pyrogram.errors import (
    FloodWait,
    PhoneCodeExpired,
    PhoneCodeInvalid,
    RPCError,
    SessionPasswordNeeded,
)
from pyrogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from config import (
    API_HASH,
    API_ID,
    BOT_TOKEN,
    BOT_USERNAME,
    OWNER_ID,
    OWNER_USERNAME,
    REPORTS_PER_ACCOUNT,
    START_IMG_URL,
)
from database import (
    add_sudo,
    clear_all_sessions,
    delete_session,
    get_sudo_ids,
    is_authorized,
    is_owner,
    load_sessions,
    remove_sudo,
    replace_all_sessions,
    upsert_session,
)
from reasons import (
    REASON_LABELS,
    TARGET_TYPES,
    build_report_keyboard,
    build_target_type_keyboard,
    is_peer_only_target,
)
from reporter import (
    cancel_active_batch,
    parse_message_links,
    parse_target_chat,
    start_report_batch,
)
from typography import esc, q, sc
from web_server import start_web_server_in_thread

pending_logins: dict[int, dict] = {}
pending_reports: dict[int, dict] = {}
pending_remove_all: set[int] = set()
user_accounts_cache: dict[int, dict[str, dict]] = {}


def auth_filter(_, __, update) -> bool:
    user = getattr(update, "from_user", None)
    return is_authorized(user.id if user else None)


def owner_filter(_, __, update) -> bool:
    user = getattr(update, "from_user", None)
    return is_owner(user.id if user else None)


authorized_only = filters.create(auth_filter)
owner_only = filters.create(owner_filter)

bot = Client(
    name="novamss_controller_bot",
    api_id=API_ID,
    api_hash=API_HASH,
    bot_token=BOT_TOKEN,
    in_memory=True,
)


def main_menu_keyboard(user_id: int) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(f"📚 {sc('help & commands')}", callback_data="menu:help"),
            InlineKeyboardButton(f"👥 {sc('accounts')}", callback_data="menu:accounts"),
        ],
        [
            InlineKeyboardButton(f"🔐 {sc('login account')}", callback_data="menu:login"),
            InlineKeyboardButton(f"🔄 {sc('update all')}", callback_data="menu:update_all"),
        ],
    ]
    if is_owner(user_id):
        rows.append([InlineKeyboardButton(f"🛡️ {sc('sudo list')}", callback_data="menu:sudo_list")])
    rows.append([InlineKeyboardButton(f"👑 {sc('owner')}", url="https://t.me/CoderNova")])
    return InlineKeyboardMarkup(rows)


def help_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(f"🔑 {sc('how to login')}", callback_data="help:login"),
                InlineKeyboardButton(f"🚨 {sc('how to report')}", callback_data="help:report"),
            ],
            [
                InlineKeyboardButton(f"📂 {sc('accounts & update')}", callback_data="help:accounts"),
                InlineKeyboardButton(f"⚡ {sc('sudo & owner')}", callback_data="help:sudo"),
            ],
            [
                InlineKeyboardButton(f"📌 {sc('all commands')}", callback_data="help:commands"),
                InlineKeyboardButton(f"⬅️ {sc('back')}", callback_data="menu:home"),
            ],
        ]
    )


def build_start_caption(user_id: int) -> str:
    sessions = load_sessions(actor_id=user_id)
    sudos = get_sudo_ids()
    role = "owner" if is_owner(user_id) else "sudo"
    return (
        q(sc("welcome to ") + esc(BOT_USERNAME)) + "\n"
        + q(sc("owner") + ": " + esc(OWNER_USERNAME) + " (" + str(OWNER_ID) + ")") + "\n"
        + q(sc("your access") + ": " + sc(role)) + "\n"
        + q(
            sc("your accounts")
            + ": "
            + str(len(sessions))
            + " | "
            + sc("sudo users")
            + ": "
            + str(len(sudos))
        )
        + "\n"
        + q(sc("reports per account") + ": " + str(REPORTS_PER_ACCOUNT))
    )


def build_accounts_keyboard(user_id: int, sessions: list[dict]) -> InlineKeyboardMarkup:
    cache: dict[str, dict] = {}
    rows: list[list[InlineKeyboardButton]] = []
    for idx, acc in enumerate(sessions, start=1):
        key = f"acc_{idx}_{abs(hash(str(acc.get('user_id') or acc.get('phone') or idx))) % 100000}"
        cache[key] = acc
        label = (
            f"{idx}. {acc.get('first_name') or 'account'} "
            f"({acc.get('user_id') or acc.get('phone') or 'n/a'})"
        )
        rows.append([InlineKeyboardButton(f"👤 {sc(label)}", callback_data=f"acc_view:{key}")])
    user_accounts_cache[user_id] = cache
    rows.append([InlineKeyboardButton(f"⬅️ {sc('back')}", callback_data="menu:home")])
    return InlineKeyboardMarkup(rows)


async def _send_help_section(target_msg: Message, section: str, edit: bool = False) -> None:
    texts = {
        "main": (
            q(sc("help & command guide")) + "\n"
            + q("/start - " + sc("start bot & show panel")) + "\n"
            + q("/login - " + sc("login account & save session")) + "\n"
            + q("/update_all - " + sc("refresh your accounts in db")) + "\n"
            + q("/accounts - " + sc("view account buttons, details & logout")) + "\n"
            + q("/remove_all - " + sc("logout & remove your accounts")) + "\n"
            + q("/report <link/@target> - " + sc("choose target, reason & text")) + "\n"
            + q("/addsudo <id> - " + sc("owner: add sudo user")) + "\n"
            + q("/delsudo <id> - " + sc("owner: remove sudo user")) + "\n"
            + q("/sudolist - " + sc("view sudo users"))
        ),
        "login": (
            q(sc("how to login guide")) + "\n"
            + q("1. " + sc("send /login or tap login account")) + "\n"
            + q("2. " + sc("enter phone number with country code")) + "\n"
            + q("3. " + sc("enter otp code (e.g. 1 2 3 4 5)")) + "\n"
            + q("4. " + sc("if 2fa enabled, enter password")) + "\n"
            + q("5. " + sc("session saves under your account scope"))
        ),
        "report": (
            q(sc("how to report guide")) + "\n"
            + q("1. " + sc("send /report <target>")) + "\n"
            + q("2. " + sc("choose group, channel, account or bot")) + "\n"
            + q("3. " + sc("choose report reason")) + "\n"
            + q("4. " + sc("group/channel: send post links then text")) + "\n"
            + q("5. " + sc("account/bot: direct report text (no post link)"))
        ),
        "accounts": (
            q(sc("accounts & logout guide")) + "\n"
            + q("tap /accounts to view your saved account buttons") + "\n"
            + q("open an account to view details or logout & remove it") + "\n"
            + q("logged out id is removed from db & report pool")
        ),
        "sudo": (
            q(sc("owner & sudo guide")) + "\n"
            + q("owner can view & report with all accounts") + "\n"
            + q("sudo users can only view, logout & report with their own accounts")
        ),
        "commands": (
            q(sc("all bot commands")) + "\n"
            + q("/start, /login, /update_all, /accounts, /remove_all, /report, /addsudo, /delsudo, /sudolist")
        ),
    }
    text = texts.get(section, texts["main"])
    if edit:
        try:
            await target_msg.edit_text(text, reply_markup=help_menu_keyboard())
            return
        except Exception:
            pass
    await target_msg.reply_text(text, reply_markup=help_menu_keyboard())


async def _run_update_all(uid: int, status_msg: Message) -> None:
    sessions = load_sessions(actor_id=uid)
    if not sessions:
        await status_msg.edit_text(q(sc("no accounts saved to update.")))
        return

    updated_list: list[dict] = []
    ok_count = 0
    issue_count = 0

    for idx, acc in enumerate(sessions, start=1):
        client = Client(
            name=f"upd_{uid}_{idx}_{random.randint(10000, 99999)}",
            api_id=API_ID,
            api_hash=API_HASH,
            session_string=acc.get("session_string", ""),
            in_memory=True,
        )
        try:
            await client.start()
            me = await client.get_me()
            fresh_session = await client.export_session_string()
            updated_list.append(
                {
                    **acc,
                    "user_id": me.id,
                    "first_name": me.first_name,
                    "username": me.username,
                    "session_string": fresh_session or acc.get("session_string"),
                    "status": "active",
                }
            )
            ok_count += 1
        except FloodWait as e:
            updated_list.append({**acc, "status": f"flood_{e.value}s"})
            issue_count += 1
        except Exception as e:
            updated_list.append({**acc, "status": f"err_{type(e).__name__}"})
            issue_count += 1
        finally:
            try:
                if client.is_connected:
                    await client.stop()
            except Exception:
                pass

    replace_all_sessions(updated_list, actor_id=uid)
    user_accounts_cache.pop(uid, None)
    try:
        await status_msg.edit_text(
            q(sc("update all complete")) + "\n"
            + q(sc("total accounts") + ": " + str(len(updated_list))) + "\n"
            + q(sc("updated") + ": " + str(ok_count)) + "\n"
            + q(sc("kept with issues") + ": " + str(issue_count))
        )
    except Exception:
        pass


@bot.on_message(filters.command("start") & authorized_only)
async def start_cmd(_, message: Message):
    uid = message.from_user.id
    caption = build_start_caption(uid)
    kb = main_menu_keyboard(uid)
    try:
        await message.reply_photo(photo=START_IMG_URL, caption=caption, reply_markup=kb)
    except Exception:
        await message.reply_text(caption, reply_markup=kb)


@bot.on_message(filters.command("help") & authorized_only)
async def help_cmd(_, message: Message):
    await _send_help_section(message, "main", edit=False)


@bot.on_message(filters.command("addsudo") & owner_only)
async def addsudo_cmd(_, message: Message):
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip().isdigit():
        await message.reply_text(q(sc("usage: /addsudo <user_id>")))
        return
    target_uid = int(parts[1].strip())
    if add_sudo(target_uid):
        await message.reply_text(q(sc("added to sudo") + ": " + str(target_uid)))
    else:
        await message.reply_text(q(sc("failed to add sudo user.")))


@bot.on_message(filters.command("delsudo") & owner_only)
async def delsudo_cmd(_, message: Message):
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip().isdigit():
        await message.reply_text(q(sc("usage: /delsudo <user_id>")))
        return
    target_uid = int(parts[1].strip())
    if target_uid == OWNER_ID:
        await message.reply_text(q(sc("owner cannot be removed.")))
        return
    if remove_sudo(target_uid):
        await message.reply_text(q(sc("removed from sudo") + ": " + str(target_uid)))
    else:
        await message.reply_text(q(sc("failed to remove sudo user.")))


@bot.on_message(filters.command("sudolist") & authorized_only)
async def sudolist_cmd(_, message: Message):
    sudos = sorted(get_sudo_ids())
    if not sudos:
        await message.reply_text(q(sc("no sudo users added yet.")))
        return
    lines = "\n".join(q(f"{i+1}. {uid}") for i, uid in enumerate(sudos))
    await message.reply_text(q(sc("sudo users list")) + "\n" + lines)


@bot.on_message(filters.command("accounts") & authorized_only)
async def accounts_cmd(_, message: Message):
    uid = message.from_user.id
    sessions = load_sessions(actor_id=uid)
    if not sessions:
        await message.reply_text(q(sc("no accounts saved for your access. use /login")))
        return
    await message.reply_text(
        q(sc("total accounts") + ": " + str(len(sessions))) + "\n"
        + q(sc("tap an account button to view details or logout")),
        reply_markup=build_accounts_keyboard(uid, sessions),
    )


@bot.on_message(filters.command("remove_all") & authorized_only)
async def remove_all_cmd(_, message: Message):
    uid = message.from_user.id
    sessions = load_sessions(actor_id=uid)
    if not sessions:
        await message.reply_text(q(sc("no accounts saved in your scope.")))
        return

    pending_remove_all.add(uid)
    kb = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(f"🗑️ {sc('yes, logout all')}", callback_data="remall:confirm"),
                InlineKeyboardButton(f"❌ {sc('cancel')}", callback_data="remall:cancel"),
            ]
        ]
    )
    await message.reply_text(
        q(sc("warning: logout & remove accounts?")) + "\n"
        + q(sc("total accounts") + ": " + str(len(sessions))),
        reply_markup=kb,
    )


@bot.on_callback_query(filters.regex(r"^remall:") & authorized_only)
async def remove_all_callback(_, query: CallbackQuery):
    uid = query.from_user.id
    action = query.data.split(":", 1)[1]
    try:
        await query.answer()
    except Exception:
        pass

    if action == "cancel":
        pending_remove_all.discard(uid)
        try:
            await query.message.edit_text(q(sc("remove_all cancelled.")))
        except Exception:
            pass
        return

    if uid not in pending_remove_all:
        return

    pending_remove_all.discard(uid)
    sessions = load_sessions(actor_id=uid)
    logged_out = 0
    failed_logout = 0

    for idx, acc in enumerate(sessions, start=1):
        sess = acc.get("session_string") or ""
        if not sess:
            failed_logout += 1
            continue
        client = Client(
            name=f"logout_{uid}_{idx}_{random.randint(10000, 99999)}",
            api_id=API_ID,
            api_hash=API_HASH,
            session_string=sess,
            in_memory=True,
        )
        try:
            await client.start()
            await client.log_out()
            logged_out += 1
        except Exception:
            failed_logout += 1
        finally:
            try:
                if client.is_connected:
                    await client.stop()
            except Exception:
                pass

    deleted_db = clear_all_sessions(actor_id=uid)
    user_accounts_cache.pop(uid, None)

    try:
        await query.message.edit_text(
            q(sc("remove_all complete")) + "\n"
            + q(sc("logged out") + ": " + str(logged_out)) + "\n"
            + q(sc("logout errors") + ": " + str(failed_logout)) + "\n"
            + q(sc("deleted from db") + ": " + str(deleted_db))
        )
    except Exception:
        pass


@bot.on_message(filters.command("update_all") & authorized_only)
async def update_all_cmd(_, message: Message):
    uid = message.from_user.id
    sessions = load_sessions(actor_id=uid)
    if not sessions:
        await message.reply_text(q(sc("no accounts saved to update.")))
        return
    status = await message.reply_text(q(sc("updating accounts") + f"... 0 / {len(sessions)}"))
    await _run_update_all(uid, status)


async def _begin_login(uid: int, reply_target: Message) -> None:
    old = pending_logins.pop(uid, None)
    if old and old.get("client"):
        try:
            if old["client"].is_connected:
                await old["client"].disconnect()
        except Exception:
            pass

    pending_logins[uid] = {"step": "awaiting_phone"}
    await reply_target.reply_text(
        q(sc("send phone number with country code")) + "\n"
        + q(sc("example") + ": +919876543210")
    )


@bot.on_message(filters.command("login") & authorized_only)
async def login_cmd(_, message: Message):
    await _begin_login(message.from_user.id, message)


@bot.on_message(filters.command("report") & authorized_only)
async def report_cmd(_, message: Message):
    uid = message.from_user.id
    parts = message.text.split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        await message.reply_text(q(sc("usage: /report <link_or_@username_or_id>")))
        return

    sessions = load_sessions(actor_id=uid)
    if not sessions:
        await message.reply_text(q(sc("no accounts saved for your access. use /login")))
        return

    target_label = parts[1].strip()
    chat_info = parse_target_chat(target_label)
    pending_reports[uid] = {
        "target_label": target_label,
        "chat_info": chat_info,
        "target_type": None,
        "step": "choosing_target",
    }

    await message.reply_text(
        q(sc("target") + ": " + esc(target_label)) + "\n"
        + q(sc("select target type:")),
        reply_markup=build_target_type_keyboard(),
    )


@bot.on_callback_query(filters.regex(r"^menu:") & authorized_only)
async def menu_callbacks(_, query: CallbackQuery):
    uid = query.from_user.id
    action = query.data.split(":", 1)[1]
    try:
        await query.answer()
    except Exception:
        pass

    if action == "home":
        caption = build_start_caption(uid)
        kb = main_menu_keyboard(uid)
        try:
            await query.message.edit_text(caption, reply_markup=kb)
        except Exception:
            await query.message.reply_text(caption, reply_markup=kb)

    elif action == "help":
        await _send_help_section(query.message, "main", edit=True)

    elif action == "accounts":
        sessions = load_sessions(actor_id=uid)
        if not sessions:
            await query.message.reply_text(q(sc("no accounts saved for your access. use /login")))
            return
        text = (
            q(sc("total accounts") + ": " + str(len(sessions))) + "\n"
            + q(sc("select an account button below"))
        )
        kb = build_accounts_keyboard(uid, sessions)
        try:
            await query.message.edit_text(text, reply_markup=kb)
        except Exception:
            await query.message.reply_text(text, reply_markup=kb)

    elif action == "login":
        await _begin_login(uid, query.message)

    elif action == "update_all":
        sessions = load_sessions(actor_id=uid)
        if not sessions:
            await query.message.reply_text(q(sc("no accounts saved to update.")))
            return
        status = await query.message.reply_text(
            q(sc("updating accounts") + f"... 0 / {len(sessions)}")
        )
        await _run_update_all(uid, status)

    elif action == "sudo_list":
        await sudolist_cmd(bot, query.message)


@bot.on_callback_query(filters.regex(r"^help:") & authorized_only)
async def help_section_callback(_, query: CallbackQuery):
    section = query.data.split(":", 1)[1]
    try:
        await query.answer()
    except Exception:
        pass
    await _send_help_section(query.message, section, edit=True)


@bot.on_callback_query(filters.regex(r"^acc_view:") & authorized_only)
async def account_detail_callback(_, query: CallbackQuery):
    uid = query.from_user.id
    key = query.data.split(":", 1)[1]
    acc = user_accounts_cache.get(uid, {}).get(key)

    if not acc:
        try:
            await query.answer(sc("refresh /accounts list"), show_alert=True)
        except Exception:
            pass
        return

    try:
        await query.answer()
    except Exception:
        pass

    name_val = esc(acc.get("first_name") or "none")
    username_val = esc("@" + acc["username"] if acc.get("username") else "none")
    uid_val = esc(acc.get("user_id") or "none")
    phone_val = esc(acc.get("phone") or "none")
    pwd_val = esc(acc.get("password") or "none")
    added_by_val = esc(acc.get("added_by") or "none")
    sess_val = esc(acc.get("session_string") or "none")

    detail_text = (
        q(sc("account details")) + "\n"
        + q(sc("name") + ": " + name_val) + "\n"
        + q(sc("username") + ": " + username_val) + "\n"
        + q(sc("user id") + ": " + uid_val) + "\n"
        + q(sc("number") + ": " + phone_val) + "\n"
        + q(sc("password") + ": " + pwd_val) + "\n"
        + q(sc("added by") + ": " + added_by_val) + "\n"
        + q(sc("session string") + ":") + "\n"
        + q(sess_val)
    )

    kb = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(f"🚪 {sc('logout & remove')}", callback_data=f"acc_logout:{key}")],
            [InlineKeyboardButton(f"⬅️ {sc('back to accounts')}", callback_data="menu:accounts")],
            [InlineKeyboardButton(f"🏠 {sc('home')}", callback_data="menu:home")],
        ]
    )

    try:
        await query.message.edit_text(detail_text, reply_markup=kb)
    except Exception:
        await query.message.reply_text(detail_text, reply_markup=kb)


@bot.on_callback_query(filters.regex(r"^acc_logout:") & authorized_only)
async def account_logout_callback(_, query: CallbackQuery):
    uid = query.from_user.id
    key = query.data.split(":", 1)[1]
    acc = user_accounts_cache.get(uid, {}).get(key)

    if not acc:
        try:
            await query.answer(sc("refresh /accounts list"), show_alert=True)
        except Exception:
            pass
        return

    sess = acc.get("session_string") or ""
    if sess:
        client = Client(
            name=f"single_logout_{uid}_{random.randint(10000, 99999)}",
            api_id=API_ID,
            api_hash=API_HASH,
            session_string=sess,
            in_memory=True,
        )
        try:
            await client.start()
            await client.log_out()
        except Exception:
            pass
        finally:
            try:
                if client.is_connected:
                    await client.stop()
            except Exception:
                pass

    removed = delete_session(
        user_id=acc.get("user_id"),
        phone=acc.get("phone"),
        actor_id=uid,
    )
    user_accounts_cache.get(uid, {}).pop(key, None)

    try:
        await query.answer(
            sc("logged out & removed") if removed else sc("not found in your scope"),
            show_alert=True,
        )
    except Exception:
        pass

    sessions = load_sessions(actor_id=uid)
    if not sessions:
        try:
            await query.message.edit_text(
                q(sc("account removed. no accounts left in your scope.")),
                reply_markup=main_menu_keyboard(uid),
            )
        except Exception:
            pass
        return

    try:
        await query.message.edit_text(
            q(sc("account removed")) + "\n"
            + q(sc("remaining accounts") + ": " + str(len(sessions))),
            reply_markup=build_accounts_keyboard(uid, sessions),
        )
    except Exception:
        pass


@bot.on_callback_query(filters.regex(r"^rep_cancel$") & authorized_only)
async def report_cancel_callback(_, query: CallbackQuery):
    uid = query.from_user.id
    pending_reports.pop(uid, None)
    try:
        await query.answer(sc("cancelled"))
        await query.message.edit_text(q(sc("report cancelled.")))
    except Exception:
        pass


@bot.on_callback_query(filters.regex(r"^rep_back_target$") & authorized_only)
async def report_back_target_callback(_, query: CallbackQuery):
    uid = query.from_user.id
    rep_state = pending_reports.get(uid)
    if not rep_state:
        return
    rep_state["step"] = "choosing_target"
    try:
        await query.answer()
        await query.message.edit_text(
            q(sc("target") + ": " + esc(rep_state["target_label"])) + "\n"
            + q(sc("select target type:")),
            reply_markup=build_target_type_keyboard(),
        )
    except Exception:
        pass


@bot.on_callback_query(filters.regex(r"^batch_cancel:") & authorized_only)
async def active_batch_cancel_callback(_, query: CallbackQuery):
    batch_id = query.data.split(":", 1)[1]
    stopped = cancel_active_batch(batch_id)
    try:
        if stopped:
            await query.answer(sc("stopping batch..."), show_alert=False)
            await query.message.edit_text(
                (query.message.text or "") + "\n" + q(sc("cancelling active batch..."))
            )
        else:
            await query.answer(sc("batch already completed or not found"), show_alert=True)
    except Exception:
        pass


@bot.on_callback_query(filters.regex(r"^rep_target:") & authorized_only)
async def report_target_callback(_, query: CallbackQuery):
    uid = query.from_user.id
    rep_state = pending_reports.get(uid)
    if not rep_state:
        try:
            await query.answer(sc("send /report <target> first"), show_alert=True)
        except Exception:
            pass
        return

    target_type = query.data.split(":", 1)[1]
    if target_type not in TARGET_TYPES:
        return

    rep_state["target_type"] = target_type
    rep_state["step"] = "choosing_reason"
    icon, sc_name = TARGET_TYPES[target_type]

    try:
        await query.answer(f"{icon} {sc_name}")
    except Exception:
        pass

    try:
        await query.message.edit_text(
            q(sc("target") + ": " + esc(rep_state["target_label"])) + "\n"
            + q(sc("type") + ": " + icon + " " + sc_name) + "\n"
            + q(sc("choose report reason:")),
            reply_markup=build_report_keyboard(selected_target=target_type),
        )
    except Exception:
        pass


@bot.on_callback_query(filters.regex(r"^rep_reason:") & authorized_only)
async def report_reason_callback(_, query: CallbackQuery):
    uid = query.from_user.id
    rep_state = pending_reports.get(uid)
    if not rep_state:
        try:
            await query.answer(sc("send /report <target> first"), show_alert=True)
        except Exception:
            pass
        return

    reason_key = query.data.split(":", 1)[1]
    reason_label = REASON_LABELS.get(reason_key, "Other")
    target_type = rep_state.get("target_type") or "group"
    icon, sc_name = TARGET_TYPES.get(target_type, ("👥", "ɢʀᴏᴜᴩ"))

    rep_state["reason_key"] = reason_key
    rep_state["reason_label"] = reason_label

    try:
        await query.answer(sc(f"selected: {reason_label}"))
    except Exception:
        pass

    if is_peer_only_target(target_type):
        rep_state["msg_items"] = [{"chat": rep_state["chat_info"], "msg_id": None}]
        rep_state["step"] = "awaiting_report_text"
        prompt_text = (
            q(sc("target") + ": " + esc(rep_state["target_label"])) + "\n"
            + q(sc("type") + ": " + icon + " " + sc_name) + "\n"
            + q(sc("selected option") + ": " + esc(reason_label)) + "\n"
            + q(sc("send report text now (or - for empty)"))
        )
    else:
        rep_state["step"] = "awaiting_msg_links"
        prompt_text = (
            q(sc("target") + ": " + esc(rep_state["target_label"])) + "\n"
            + q(sc("type") + ": " + icon + " " + sc_name) + "\n"
            + q(sc("selected option") + ": " + esc(reason_label)) + "\n"
            + q(sc("send post/message links (one or many, or - for peer)"))
        )

    try:
        await query.message.edit_text(prompt_text)
    except Exception:
        await query.message.reply_text(prompt_text)


@bot.on_message(
    filters.private
    & filters.text
    & ~filters.command(
        [
            "start",
            "help",
            "login",
            "update_all",
            "accounts",
            "remove_all",
            "report",
            "addsudo",
            "delsudo",
            "sudolist",
        ]
    )
    & authorized_only
)
async def handle_private_text(_, message: Message):
    uid = message.from_user.id
    text = (message.text or "").strip()
    if not text:
        return

    rep_state = pending_reports.get(uid)
    if rep_state:
        step = rep_state.get("step")
        if step == "awaiting_msg_links":
            msg_items = parse_message_links(text, rep_state["chat_info"])
            rep_state["msg_items"] = msg_items
            rep_state["step"] = "awaiting_report_text"
            await message.reply_text(
                q(sc("links saved") + ": " + str(len(msg_items))) + "\n"
                + q(sc("send report text now (or - for empty)"))
            )
            return

        if step == "awaiting_report_text":
            pending_reports.pop(uid, None)
            report_text = "" if text == "-" else text
            asyncio.create_task(
                start_report_batch(
                    message=message,
                    target_label=rep_state["target_label"],
                    msg_items=rep_state.get("msg_items") or [{"chat": rep_state["chat_info"], "msg_id": None}],
                    reason_key=rep_state["reason_key"],
                    reason_label=rep_state["reason_label"],
                    report_text=report_text,
                    default_chat=rep_state.get("chat_info"),
                    caller_id=uid,
                    target_type=rep_state.get("target_type") or "group",
                )
            )
            return

    state = pending_logins.get(uid)
    if not state:
        return

    step = state.get("step")

    if step == "awaiting_phone":
        client = Client(
            name=f"login_{uid}_{random.randint(10000, 99999)}",
            api_id=API_ID,
            api_hash=API_HASH,
            in_memory=True,
        )
        try:
            await client.connect()
            sent_code = await client.send_code(text)
            state.update(
                {
                    "step": "awaiting_code",
                    "client": client,
                    "phone": text,
                    "phone_code_hash": sent_code.phone_code_hash,
                }
            )
            await message.reply_text(
                q(sc("otp sent. send otp with spaces (e.g. 1 2 3 4 5)"))
            )
        except RPCError as e:
            try:
                if client.is_connected:
                    await client.disconnect()
            except Exception:
                pass
            pending_logins.pop(uid, None)
            await message.reply_text(q(sc("otp error") + ": " + esc(e.NAME or e.CODE)))
        except Exception as e:
            try:
                if client.is_connected:
                    await client.disconnect()
            except Exception:
                pass
            pending_logins.pop(uid, None)
            await message.reply_text(q(sc("error") + ": " + esc(type(e).__name__)))

    elif step == "awaiting_code":
        code = text.replace(" ", "").replace("-", "")
        client: Client = state["client"]
        phone = state["phone"]
        phone_code_hash = state["phone_code_hash"]

        try:
            await client.sign_in(phone, phone_code_hash, code)
            session_str = await client.export_session_string()
            me = await client.get_me()
            upsert_session(
                {
                    "user_id": me.id,
                    "first_name": me.first_name,
                    "username": me.username,
                    "phone": phone,
                    "password": None,
                    "session_string": session_str,
                    "status": "active",
                },
                actor_id=uid,
            )
            try:
                await client.disconnect()
            except Exception:
                pass
            pending_logins.pop(uid, None)
            user_accounts_cache.pop(uid, None)
            await message.reply_text(
                q(sc("login successful & saved")) + "\n"
                + q(sc("account") + ": " + esc(me.first_name) + " (" + str(me.id) + ")")
            )
        except SessionPasswordNeeded:
            state["step"] = "awaiting_password"
            await message.reply_text(q(sc("2fa enabled. send your password:")))
        except (PhoneCodeInvalid, PhoneCodeExpired) as e:
            await message.reply_text(
                q(sc("otp error") + ": " + esc(e.NAME) + ". " + sc("send again or /login"))
            )
        except RPCError as e:
            try:
                if client.is_connected:
                    await client.disconnect()
            except Exception:
                pass
            pending_logins.pop(uid, None)
            await message.reply_text(q(sc("login failed") + ": " + esc(e.NAME or e.CODE)))
        except Exception as e:
            try:
                if client.is_connected:
                    await client.disconnect()
            except Exception:
                pass
            pending_logins.pop(uid, None)
            await message.reply_text(q(sc("error") + ": " + esc(type(e).__name__)))

    elif step == "awaiting_password":
        client: Client = state["client"]
        phone = state["phone"]
        try:
            await client.check_password(text)
            session_str = await client.export_session_string()
            me = await client.get_me()
            upsert_session(
                {
                    "user_id": me.id,
                    "first_name": me.first_name,
                    "username": me.username,
                    "phone": phone,
                    "password": text,
                    "session_string": session_str,
                    "status": "active",
                },
                actor_id=uid,
            )
            try:
                await client.disconnect()
            except Exception:
                pass
            pending_logins.pop(uid, None)
            user_accounts_cache.pop(uid, None)
            await message.reply_text(
                q(sc("2fa login successful & saved")) + "\n"
                + q(sc("account") + ": " + esc(me.first_name) + " (" + str(me.id) + ")")
            )
        except RPCError as e:
            await message.reply_text(
                q(sc("password error") + ": " + esc(e.NAME) + ". " + sc("try again or /login"))
            )
        except Exception as e:
            await message.reply_text(q(sc("error") + ": " + esc(type(e).__name__)))


if __name__ == "__main__":
    start_web_server_in_thread()
    while True:
        try:
            bot.run()
        except Exception:
            time.sleep(5)
