"""Create Telegram chat folders and add chats to them."""

from __future__ import annotations

import asyncio
from typing import Any

from telethon import utils
from telethon.errors import FloodWaitError, RPCError
from telethon.tl.functions.messages import GetDialogFiltersRequest, UpdateDialogFilterRequest
from telethon.tl.types import DialogFilter, DialogFilterChatlist, DialogFilterDefault, TextWithEntities

from tg_assistant.client_factory import ConfigError, build_client
from tg_assistant.errors import emit_json, fail, ok_payload
from tg_assistant.folders_cmd import _filter_title, _folder_type
from tg_assistant.links import chat_username


def _parse_chat_ref(chat: str) -> str | int:
    raw = chat.strip()
    if not raw:
        raise ValueError("Chat must not be empty")
    if raw.lstrip("-").isdigit():
        return int(raw)
    return raw


async def _resolve_input_peer(client, chat: str):
    ref = _parse_chat_ref(chat)
    try:
        entity = await client.get_entity(ref)
    except (ValueError, RPCError):
        await client.get_dialogs(limit=200)
        entity = await client.get_entity(ref)
    peer = await client.get_input_entity(entity)
    return entity, peer


def _chat_row(entity: Any) -> dict[str, Any]:
    return {
        "id": utils.get_peer_id(entity),
        "title": getattr(entity, "title", None) or getattr(entity, "first_name", None) or "",
        "username": chat_username(entity),
    }


def _used_ids(filters: list[Any]) -> set[int]:
    used: set[int] = set()
    for filt in filters:
        fid = getattr(filt, "id", None)
        if isinstance(fid, int):
            used.add(fid)
    return used


def _next_folder_id(filters: list[Any]) -> int:
    used = _used_ids(filters)
    for folder_id in range(2, 256):
        if folder_id not in used:
            return folder_id
    raise ValueError("No free Telegram folder id")


def _custom_filters(result: Any) -> list[Any]:
    out: list[Any] = []
    for filt in getattr(result, "filters", None) or []:
        if isinstance(filt, DialogFilterDefault):
            continue
        if isinstance(filt, (DialogFilter, DialogFilterChatlist)):
            out.append(filt)
    return out


def _find_filter(filters: list[Any], ref: str) -> Any:
    raw = ref.strip()
    if not raw:
        raise ValueError("Folder must not be empty")
    if raw.isdigit():
        folder_id = int(raw)
        for filt in filters:
            if getattr(filt, "id", None) == folder_id:
                return filt
        raise ValueError(f"Folder id {folder_id} not found")
    matches = [filt for filt in filters if _filter_title(filt).lower() == raw.lower()]
    if not matches:
        raise ValueError(f"Folder not found: {raw}")
    if len(matches) > 1:
        raise ValueError(f"Folder title is ambiguous: {raw}")
    return matches[0]


async def _input_peers(client, peers: list[Any]) -> list[Any]:
    resolved: list[Any] = []
    for peer in peers:
        resolved.append(await client.get_input_entity(peer))
    return resolved


def _folder_payload(filt: DialogFilter, chats: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "id": filt.id,
        "title": _filter_title(filt),
        "type": _folder_type(filt),
        "emoticon": getattr(filt, "emoticon", None),
        "chats": chats,
        "chat_count": len(chats),
    }


async def _create_async(*, title: str, chats: list[str], emoticon: str | None) -> int:
    name = title.strip()
    if not name:
        return fail("other", "Title must not be empty")
    if not chats:
        return fail("other", "At least one --chat is required")

    try:
        client = build_client()
    except ConfigError as exc:
        return fail("other", str(exc))

    try:
        await client.connect()
        if not await client.is_user_authorized():
            return fail(
                "not_authorized",
                "No usable secondary session. Run: python -m tg_assistant auth",
            )

        result = await client(GetDialogFiltersRequest())
        filters = _custom_filters(result)
        if any(_filter_title(filt).lower() == name.lower() for filt in filters):
            return fail("other", f"Folder already exists: {name}")

        rows: list[dict[str, Any]] = []
        include_peers: list[Any] = []
        seen: set[int] = set()
        for chat_ref in chats:
            entity, peer = await _resolve_input_peer(client, chat_ref)
            peer_id = utils.get_peer_id(entity)
            if peer_id in seen:
                continue
            seen.add(peer_id)
            include_peers.append(peer)
            rows.append(_chat_row(entity))

        folder_id = _next_folder_id(filters)
        filt = DialogFilter(
            id=folder_id,
            title=TextWithEntities(text=name, entities=[]),
            pinned_peers=[],
            include_peers=include_peers,
            exclude_peers=[],
            emoticon=emoticon,
        )
        await client(UpdateDialogFilterRequest(id=folder_id, filter=filt))
        emit_json(ok_payload(folder=_folder_payload(filt, rows)))
        return 0
    except FloodWaitError as exc:
        return fail(
            "flood_wait",
            f"Telegram rate limit: wait {exc.seconds}s",
            seconds=exc.seconds,
        )
    except (ValueError, RPCError) as exc:
        name_err = type(exc).__name__.upper()
        kind = "access" if "ACCESS" in name_err or "PEER" in name_err else "other"
        return fail(kind, str(exc))
    finally:
        if client.is_connected():
            await client.disconnect()


async def _add_async(*, folder: str, chats: list[str]) -> int:
    if not chats:
        return fail("other", "At least one --chat is required")

    try:
        client = build_client()
    except ConfigError as exc:
        return fail("other", str(exc))

    try:
        await client.connect()
        if not await client.is_user_authorized():
            return fail(
                "not_authorized",
                "No usable secondary session. Run: python -m tg_assistant auth",
            )

        result = await client(GetDialogFiltersRequest())
        filters = _custom_filters(result)
        filt = _find_filter(filters, folder)
        if isinstance(filt, DialogFilterChatlist):
            return fail("other", "Cannot edit a shared chatlist folder")
        if not isinstance(filt, DialogFilter):
            return fail("other", "Unsupported folder type")

        include_peers = await _input_peers(client, list(filt.include_peers or []))
        pinned_peers = await _input_peers(client, list(filt.pinned_peers or []))
        exclude_peers = await _input_peers(client, list(filt.exclude_peers or []))
        seen = {utils.get_peer_id(peer) for peer in include_peers + pinned_peers}

        added: list[dict[str, Any]] = []
        already: list[dict[str, Any]] = []
        for chat_ref in chats:
            entity, peer = await _resolve_input_peer(client, chat_ref)
            row = _chat_row(entity)
            peer_id = utils.get_peer_id(entity)
            if peer_id in seen:
                already.append(row)
                continue
            seen.add(peer_id)
            include_peers.append(peer)
            added.append(row)

        title = filt.title
        if not isinstance(title, TextWithEntities):
            title = TextWithEntities(text=_filter_title(filt), entities=[])

        updated = DialogFilter(
            id=filt.id,
            title=title,
            pinned_peers=pinned_peers,
            include_peers=include_peers,
            exclude_peers=exclude_peers,
            contacts=filt.contacts,
            non_contacts=filt.non_contacts,
            groups=filt.groups,
            broadcasts=filt.broadcasts,
            bots=filt.bots,
            exclude_muted=filt.exclude_muted,
            exclude_read=filt.exclude_read,
            exclude_archived=filt.exclude_archived,
            title_noanimate=getattr(filt, "title_noanimate", None),
            emoticon=getattr(filt, "emoticon", None),
            color=getattr(filt, "color", None),
        )
        if added:
            await client(UpdateDialogFilterRequest(id=filt.id, filter=updated))

        emit_json(
            ok_payload(
                folder={
                    "id": filt.id,
                    "title": _filter_title(filt),
                    "type": _folder_type(filt),
                },
                added=added,
                already=already,
                added_count=len(added),
            )
        )
        return 0
    except FloodWaitError as exc:
        return fail(
            "flood_wait",
            f"Telegram rate limit: wait {exc.seconds}s",
            seconds=exc.seconds,
        )
    except (ValueError, RPCError) as exc:
        name_err = type(exc).__name__.upper()
        kind = "access" if "ACCESS" in name_err or "PEER" in name_err else "other"
        return fail(kind, str(exc))
    finally:
        if client.is_connected():
            await client.disconnect()


def run_folder_create(*, title: str, chats: list[str], emoticon: str | None = None) -> int:
    return asyncio.run(_create_async(title=title, chats=chats, emoticon=emoticon))


def run_folder_add(*, folder: str, chats: list[str]) -> int:
    return asyncio.run(_add_async(folder=folder, chats=chats))
