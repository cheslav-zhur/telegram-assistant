"""Find public chats and contacts by title or username."""

from __future__ import annotations

import asyncio
from typing import Any

from telethon import utils
from telethon.errors import FloodWaitError, RPCError
from telethon.tl.functions.contacts import SearchRequest
from telethon.tl.types import Channel, Chat, PeerChannel, PeerChat, PeerUser, User

from tg_assistant.client_factory import ConfigError, build_client
from tg_assistant.dialogs_cmd import _dialog_type
from tg_assistant.errors import emit_json, fail, ok_payload
from tg_assistant.links import chat_username


def _peer_key(peer: Any) -> tuple[str, int] | None:
    if isinstance(peer, PeerChannel):
        return ("channel", peer.channel_id)
    if isinstance(peer, PeerChat):
        return ("chat", peer.chat_id)
    if isinstance(peer, PeerUser):
        return ("user", peer.user_id)
    return None


def _entity_key(entity: Any) -> tuple[str, int] | None:
    if isinstance(entity, Channel):
        return ("channel", entity.id)
    if isinstance(entity, Chat):
        return ("chat", entity.id)
    if isinstance(entity, User):
        return ("user", entity.id)
    return None


def _title(entity: Any) -> str:
    if isinstance(entity, User):
        parts = [getattr(entity, "first_name", None), getattr(entity, "last_name", None)]
        name = " ".join(p for p in parts if p)
        return name or (chat_username(entity) or "")
    return getattr(entity, "title", None) or ""


def _row(entity: Any, *, joined: bool) -> dict[str, Any]:
    username = chat_username(entity)
    chat_id = utils.get_peer_id(entity)
    return {
        "id": chat_id,
        "title": _title(entity),
        "type": _dialog_type(entity),
        "username": username,
        "link": f"https://t.me/{username}" if username else None,
        "participants_count": getattr(entity, "participants_count", None),
        "joined": joined,
    }


def _index_entities(result: Any) -> dict[tuple[str, int], Any]:
    indexed: dict[tuple[str, int], Any] = {}
    for entity in list(getattr(result, "chats", None) or []) + list(
        getattr(result, "users", None) or []
    ):
        key = _entity_key(entity)
        if key is not None:
            indexed[key] = entity
    return indexed


def _hits_from_found(result: Any, *, limit: int) -> list[dict[str, Any]]:
    indexed = _index_entities(result)
    hits: list[dict[str, Any]] = []
    seen: set[tuple[str, int]] = set()

    def add(peers: list[Any], *, joined: bool) -> None:
        for peer in peers:
            if len(hits) >= limit:
                return
            key = _peer_key(peer)
            if key is None or key in seen:
                continue
            entity = indexed.get(key)
            if entity is None:
                continue
            seen.add(key)
            hits.append(_row(entity, joined=joined))

    add(list(getattr(result, "my_results", None) or []), joined=True)
    add(list(getattr(result, "results", None) or []), joined=False)
    return hits


async def _find_async(*, query: str, limit: int) -> int:
    if not query.strip():
        return fail("other", "Query must not be empty")
    if limit < 1:
        return fail("other", "Limit must be >= 1")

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

        result = await client(SearchRequest(q=query.strip(), limit=limit))
        hits = _hits_from_found(result, limit=limit)
        emit_json(
            ok_payload(
                query=query.strip(),
                count=len(hits),
                hits=hits,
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
        name = type(exc).__name__.upper()
        kind = "access" if "ACCESS" in name or "PEER" in name else "other"
        return fail(kind, str(exc))
    finally:
        if client.is_connected():
            await client.disconnect()


def run_find(*, query: str, limit: int) -> int:
    return asyncio.run(_find_async(query=query, limit=limit))
