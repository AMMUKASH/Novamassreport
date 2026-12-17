import html

_SMALL_CAPS_MAP = str.maketrans(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ",
    "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀꜱᴛᴜᴠᴡxʏᴢᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀꜱᴛᴜᴠᴡxʏᴢ",
)


def sc(text: str) -> str:
    """Convert alphabetic characters to small caps."""
    return text.translate(_SMALL_CAPS_MAP)


def q(text: str) -> str:
    """Wrap text in an HTML blockquote."""
    return f"<blockquote>{text}</blockquote>"


def esc(value: object) -> str:
    """Escape HTML characters safely."""
    return html.escape(str(value if value is not None else "none"))
