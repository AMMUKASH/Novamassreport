import html

_SMALL_CAPS_MAP = str.maketrans(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ",
    "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀꜱᴛᴜᴠᴡxʏᴢᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀꜱᴛᴜᴠᴡxʏᴢ",
)


def sc(text: str) -> str:
    """Convert alphabetic text to small caps while keeping commands/URLs/numbers intact."""
    return text.translate(_SMALL_CAPS_MAP)


def q(text: str) -> str:
    """Wrap text inside an HTML blockquote."""
    return f"<blockquote>{text}</blockquote>"


def esc(value: object) -> str:
    """Escape HTML special characters safely."""
    return html.escape(str(value if value is not None else "none"))
