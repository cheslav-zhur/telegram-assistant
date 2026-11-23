"""Build t.me deep links for citeable search hits."""

from __future__ import annotations

from typing import Any


def message_link(
    *,
    message_id: int,
    chat_id: int,
    username: str | None = None,
) -> str | None:
    """Return a t.me link when Telegram allows opening the message by URL."""
    return _tme_path_link(path_id=message_id, chat_id=chat_id, username=username)


def topic_link(
    *,
    topic_id: int,
    chat_id: int,
    username: str | None = None,
) -> str | None:
    """Return a t.me link to a forum topic (same path shape as a message deep link)."""
    return _tme_path_link(path_id=topic_id, chat_id=chat_id, username=username)


def _tme_path_link(
    *,
    path_id: int,
    chat_id: int,
    username: str | None = None,
) -> str | None:
    if username:
        return f"https://t.me/{username}/{path_id}"

    # Private/supergroup/channel: https://t.me/c/<internal_id>/<msg_or_topic_id>
    # Telethon dialog ids for channels/supergroups look like -100xxxxxxxxxx.
    s = str(chat_id)
    if s.startswith("-100"):
        internal = s[4:]
        if internal.isdigit():
            return f"https://t.me/c/{internal}/{path_id}"

    return None


def excerpt(text: str | None, *, max_len: int = 500) -> str:
    if not text:
        return ""
    text = text.strip()
    if len(text) <= max_len:
        return text
    return text[: max_len - 1] + "…"


def chat_username(entity: Any) -> str | None:
    username = getattr(entity, "username", None)
    if username:
        return str(username)
    return None
