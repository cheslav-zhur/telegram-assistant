"""List forum topics in a chat the secondary account can access."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

from telethon import utils
from telethon.errors import FloodWaitError, RPCError
from telethon.tl.functions.messages import GetForumTopicsRequest
from telethon.tl.types import Channel

from tg_assistant.client_factory import ConfigError, build_client
from tg_assistant.errors import emit_json, fail, ok_payload
from tg_assistant.links import chat_username, topic_link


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
        # Numeric / private peers often need the dialog cache warmed first.
        await client.get_dialogs(limit=200)
        return await client.get_entity(ref)


def _topic_row(*, topic, chat_id: int, username: str | None) -> dict[str, Any]:
    topic_id = int(topic.id)
    return {
        "id": topic_id,
        "title": topic.title or "",
        "top_message": getattr(topic, "top_message", None),
        "closed": bool(getattr(topic, "closed", False)),
        "link": topic_link(topic_id=topic_id, chat_id=chat_id, username=username),
    }


async def _list_topics(
    client,
    *,
    peer,
    chat_id: int,
    username: str | None,
    query: str | None,
    limit: int,
) -> list[dict[str, Any]]:
    topics: list[dict[str, Any]] = []
    offset_topic = 0
    offset_id = 0
    offset_date: datetime = datetime(1970, 1, 1, tzinfo=timezone.utc)
    q = query.strip() if query and query.strip() else None

    while len(topics) < limit:
        batch_limit = min(100, limit - len(topics))
        result = await client(
            GetForumTopicsRequest(
                peer=peer,
                offset_date=offset_date,
                offset_id=offset_id,
                offset_topic=offset_topic,
                limit=batch_limit,
                q=q,
            )
        )
        batch = list(getattr(result, "topics", None) or [])
        if not batch:
            break

        messages = {m.id: m for m in (getattr(result, "messages", None) or [])}
        for topic in batch:
            topics.append(_topic_row(topic=topic, chat_id=chat_id, username=username))
            if len(topics) >= limit:
                break

        if len(topics) >= limit:
            break
        if len(batch) < batch_limit:
            break

        last = batch[-1]
        # Guard against a stuck cursor returning the same page.
        if last.id == offset_topic:
            break
        offset_topic = last.id
        offset_id = getattr(last, "top_message", 0) or 0
        msg = messages.get(offset_id)
        if msg is not None and getattr(msg, "date", None) is not None:
            offset_date = msg.date

    return topics


async def _topics_async(*, chat: str, query: str | None, limit: int) -> int:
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

        entity = await _resolve_chat(client, chat)
        if not isinstance(entity, Channel) or not getattr(entity, "forum", False):
            return fail("other", "Chat is not a forum")

        peer = await client.get_input_entity(entity)
        chat_id = utils.get_peer_id(entity)
        username = chat_username(entity)
        title = getattr(entity, "title", None) or ""

        topics = await _list_topics(
            client,
            peer=peer,
            chat_id=chat_id,
            username=username,
            query=query,
            limit=limit,
        )

        emit_json(
            ok_payload(
                chat_id=chat_id,
                chat_title=title,
                username=username,
                forum=True,
                query=query.strip() if query and query.strip() else None,
                count=len(topics),
                topics=topics,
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


def run_topics(*, chat: str, query: str | None = None, limit: int = 100) -> int:
    return asyncio.run(_topics_async(chat=chat, query=query, limit=limit))
