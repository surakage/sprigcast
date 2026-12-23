"""Whether this build has the chat bot, asked without loading its window (Hemlock 2026-12-23: the Tools menu's
check pulled all of chat_bot_window in at start)."""

from __future__ import annotations


def has_chat_bot() -> bool:
    """Tools → Chat Bot shows once the bot itself (sprigcast/chat_bot.py) is in this build."""
    import importlib.util

    return importlib.util.find_spec("sprigcast.chat_bot") is not None
