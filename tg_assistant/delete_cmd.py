"""Delete own messages in a chat; used to take down stale ads."""

from __future__ import annotations

import asyncio
from typing import Any

from telethon import utils
from telethon.errors import FloodWaitError, RPCError
from telethon.tl.types import Message, MessageEmpty

from tg_assistant.client_factory import ConfigError, build_client
from tg_assistant.errors import emit_json, fail, ok_payload
from tg_assistant.links import chat_username, message_link

DEFAULT_VERIFY_AFTER_SECONDS = 3


def _parse_chat_ref(chat: str) -> str | int:
    raw = chat.strip()
    if not raw:
        raise ValueError("Chat must not be empty")
    if raw.lstrip("-").isdigit():
        return int(raw)
    return raw


async def _resolve_chat(client, chat: str):
    ref = _parse_chat_ref(chat)
    try:
        return await client.get_entity(ref)
    except (ValueError, RPCError):
        await client.get_dialogs(limit=200)
        return await client.get_entity(ref)


def _normalize_ids(ids: list[int]) -> list[int]:
    cleaned: list[int] = []
    seen: set[int] = set()
    for raw in ids:
        if raw < 1:
            raise ValueError("Message id must be >= 1")
        if raw in seen:
            continue
        seen.add(raw)
        cleaned.append(raw)
    if not cleaned:
        raise ValueError("At least one --id is required")
    return cleaned


def _is_gone(message: Any, message_id: int) -> bool:
    if message is None or isinstance(message, MessageEmpty):
        return True
    return getattr(message, "id", None) != message_id


async def _delete_async(
    *,
    chat: str,
    ids: list[int],
    verify_after: float = DEFAULT_VERIFY_AFTER_SECONDS,
) -> int:
    if verify_after < 0:
        return fail("other", "Verify-after must be >= 0")
    try:
        message_ids = _normalize_ids(ids)
    except ValueError as exc:
        return fail("other", str(exc))

    try:
        client = build_client()
    except ConfigError as exc:
        return fail("other", str(exc))

    deleted: list[dict[str, Any]] = []
    try:
        await client.connect()
        if not await client.is_user_authorized():
            return fail(
                "not_authorized",
                "No usable secondary session. Run: python -m tg_assistant auth",
            )

        entity = await _resolve_chat(client, chat)
        chat_id = utils.get_peer_id(entity)
        username = chat_username(entity)
        title = getattr(entity, "title", None) or getattr(entity, "first_name", None) or ""

        to_delete: list[int] = []
        rows: dict[int, dict[str, Any]] = {}
        for message_id in message_ids:
            got = await client.get_messages(entity, ids=message_id)
            link = message_link(
                message_id=message_id, chat_id=chat_id, username=username
            )
            row = {
                "chat_id": chat_id,
                "username": username,
                "title": title,
                "message_id": message_id,
                "link": link,
                "already_gone": False,
                "deleted": False,
                "verified_gone": None,
            }
            if _is_gone(got, message_id):
                row["already_gone"] = True
                row["verified_gone"] = True
                rows[message_id] = row
                continue
            if not isinstance(got, Message) or not bool(getattr(got, "out", False)):
                return fail(
                    "access",
                    f"Message {message_id} in {chat} is not an outgoing message "
                    "from this account",
                    chat=chat,
                    deleted=deleted,
                )
            to_delete.append(message_id)
            rows[message_id] = row

        if to_delete:
            await client.delete_messages(entity, to_delete, revoke=True)
            for message_id in to_delete:
                rows[message_id]["deleted"] = True

        if verify_after > 0 and to_delete:
            await asyncio.sleep(verify_after)
            for message_id in to_delete:
                got = await client.get_messages(entity, ids=message_id)
                gone = _is_gone(got, message_id)
                rows[message_id]["verified_gone"] = gone
                if not gone:
                    deleted.extend(rows[mid] for mid in message_ids)
                    return fail(
                        "other",
                        f"Message {message_id} in {chat} still present after delete "
                        f"(checked after {verify_after}s)",
                        chat=chat,
                        count=len(deleted),
                        deleted=deleted,
                    )

        deleted = [rows[mid] for mid in message_ids]
        emit_json(
            ok_payload(
                chat=chat,
                chat_id=chat_id,
                username=username,
                title=title,
                verify_after=verify_after,
                count=len(deleted),
                deleted=deleted,
            )
        )
        return 0
    except FloodWaitError as exc:
        return fail(
            "flood_wait",
            f"Telegram rate limit: wait {exc.seconds}s",
            seconds=exc.seconds,
            chat=chat,
            count=len(deleted),
            deleted=deleted,
        )
    except (ValueError, RPCError) as exc:
        name = type(exc).__name__.upper()
        kind = "access" if "ACCESS" in name or "PEER" in name else "other"
        return fail(
            kind,
            str(exc),
            chat=chat,
            count=len(deleted),
            deleted=deleted,
        )
    finally:
        if client.is_connected():
            await client.disconnect()


def run_delete(
    *,
    chat: str,
    ids: list[int],
    verify_after: float = DEFAULT_VERIFY_AFTER_SECONDS,
) -> int:
    return asyncio.run(
        _delete_async(chat=chat, ids=ids, verify_after=verify_after)
    )
