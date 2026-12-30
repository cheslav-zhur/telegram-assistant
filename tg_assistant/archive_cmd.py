"""Archive or unarchive dialogs so they leave or return to the main chat list."""

from __future__ import annotations

import asyncio
from typing import Any

from telethon import utils
from telethon.errors import FloodWaitError, RPCError

from tg_assistant.client_factory import ConfigError, build_client
from tg_assistant.errors import emit_json, fail, ok_payload
from tg_assistant.links import chat_username

ARCHIVE_FOLDER_ID = 1
MAIN_FOLDER_ID = 0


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


def _chat_row(entity: Any, *, archived: bool, already: bool) -> dict[str, Any]:
    username = chat_username(entity)
    return {
        "id": utils.get_peer_id(entity),
        "title": getattr(entity, "title", None) or getattr(entity, "first_name", None) or "",
        "username": username,
        "link": f"https://t.me/{username}" if username else None,
        "archived": archived,
        "already": already,
    }


async def _current_folder_id(client, peer_id: int) -> int | None:
    async for dialog in client.iter_dialogs():
        if dialog.id == peer_id:
            folder_id = getattr(dialog, "folder_id", None)
            return MAIN_FOLDER_ID if folder_id is None else int(folder_id)
    return None


async def _move_async(*, chats: list[str], folder_id: int) -> int:
    if not chats:
        return fail("other", "At least one --chat is required")

    try:
        client = build_client()
    except ConfigError as exc:
        return fail("other", str(exc))

    moved: list[dict[str, Any]] = []
    try:
        await client.connect()
        if not await client.is_user_authorized():
            return fail(
                "not_authorized",
                "No usable secondary session. Run: python -m tg_assistant auth",
            )

        archived = folder_id == ARCHIVE_FOLDER_ID
        for chat_ref in chats:
            try:
                entity = await _resolve_chat(client, chat_ref)
                peer_id = utils.get_peer_id(entity)
                current = await _current_folder_id(client, peer_id)
                already = current == folder_id
                if not already:
                    await client.edit_folder(entity, folder_id)
                    current = await _current_folder_id(client, peer_id)
                    if current != folder_id:
                        return fail(
                            "other",
                            f"Chat {chat_ref} folder is {current}, expected {folder_id}",
                            count=len(moved),
                            chats=moved,
                        )
            except FloodWaitError as exc:
                return fail(
                    "flood_wait",
                    f"Telegram rate limit: wait {exc.seconds}s",
                    seconds=exc.seconds,
                    count=len(moved),
                    chats=moved,
                )
            except (ValueError, RPCError) as exc:
                name = type(exc).__name__.upper()
                kind = "access" if "ACCESS" in name or "PEER" in name else "other"
                return fail(
                    kind,
                    str(exc),
                    count=len(moved),
                    chats=moved,
                )
            moved.append(_chat_row(entity, archived=archived, already=already))

        emit_json(ok_payload(count=len(moved), chats=moved))
        return 0
    except FloodWaitError as exc:
        return fail(
            "flood_wait",
            f"Telegram rate limit: wait {exc.seconds}s",
            seconds=exc.seconds,
            count=len(moved),
            chats=moved,
        )
    finally:
        if client.is_connected():
            await client.disconnect()


def run_archive(*, chats: list[str]) -> int:
    return asyncio.run(_move_async(chats=chats, folder_id=ARCHIVE_FOLDER_ID))


def run_unarchive(*, chats: list[str]) -> int:
    return asyncio.run(_move_async(chats=chats, folder_id=MAIN_FOLDER_ID))
