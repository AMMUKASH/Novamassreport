import html

_SMALL_CAPS_MAP = str.maketrans(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ",
    "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀꜱᴛᴜᴠᴡxʏᴢᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀꜱᴛᴜᴠᴡxʏᴢ",
)


def sc(text: object) -> str:
    """Convert ASCII letters to Unicode small caps."""
    return str(text or "").translate(_SMALL_CAPS_MAP)


def esc(text: object) -> str:
    """Escape HTML special characters safely."""
    return html.escape(str(text if text is not None else ""), quote=False)


def q(text: object) -> str:
    """Wrap text in a Telegram HTML blockquote."""
    return f"<blockquote>{text}</blockquote>"
