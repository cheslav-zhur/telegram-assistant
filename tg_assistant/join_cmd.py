"""Join a public chat or invite link; never runs unless the operator asks."""

from __future__ import annotations

import asyncio
import re
from typing import Any

from telethon import utils
from telethon.errors import (
    ChannelPrivateError,
    ChannelsTooMuchError,
    FloodWaitError,
    InviteHashExpiredError,
    InviteHashInvalidError,
    InviteRequestSentError,
    RPCError,
    UserAlreadyParticipantError,
    UsernameInvalidError,
    UsernameNotOccupiedError,
)
from telethon.tl.functions.channels import JoinChannelRequest
from telethon.tl.functions.messages import CheckChatInviteRequest, ImportChatInviteRequest
from telethon.tl.types import Channel, Chat, ChatInviteAlready

from tg_assistant.client_factory import ConfigError, build_client
from tg_assistant.errors import emit_json, fail, ok_payload
from tg_assistant.links import chat_username

DEFAULT_DELAY_SECONDS = 10
_INVITE_RE = re.compile(
    r"(?:https?://)?(?:t\.me|telegram\.me)/(?:joinchat/|\+)([A-Za-z0-9_-]+)",
    re.IGNORECASE,
)
_PUBLIC_RE = re.compile(
    r"(?:https?://)?(?:t\.me|telegram\.me)/([A-Za-z0-9_]+)/?$",
    re.IGNORECASE,
)


def parse_join_target(raw: str) -> tuple[str, str]:
    value = raw.strip()
    if not value:
        raise ValueError("Chat must not be empty")

    invite = _INVITE_RE.fullmatch(value) or _INVITE_RE.search(value)
    if invite and ("joinchat/" in value.lower() or "/+" in value or value.startswith("+")):
        return "invite", invite.group(1)
    if value.startswith("+") and len(value) > 1:
        return "invite", value[1:]

    public = _PUBLIC_RE.fullmatch(value)
    if public:
        name = public.group(1)
        if name.lower() in {"joinchat", "c", "addstickers", "share"}:
            raise ValueError(f"Unsupported Telegram link: {raw}")
        return "public", name

    if value.startswith("@"):
        value = value[1:]
    if value.lstrip("-").isdigit():
        raise ValueError("Join needs a username or invite link, not a numeric id")
    if re.fullmatch(r"[A-Za-z0-9_]{4,}", value):
        return "public", value
    raise ValueError(f"Unsupported join target: {raw}")


def _chat_row(entity: Any, *, already_member: bool, target: str) -> dict[str, Any]:
    chat_id = utils.get_peer_id(entity)
    username = chat_username(entity)
    title = getattr(entity, "title", None) or getattr(entity, "first_name", None) or ""
    link = f"https://t.me/{username}" if username else None
    return {
        "target": target,
        "chat_id": chat_id,
        "username": username,
        "title": title,
        "link": link,
        "already_member": already_member,
        "joined": not already_member,
    }


def _entity_from_updates(result: Any) -> Any | None:
    chats = list(getattr(result, "chats", None) or [])
    for chat in chats:
        if isinstance(chat, (Channel, Chat)):
            return chat
    return chats[0] if chats else None


async def _join_one(client, target: str) -> dict[str, Any]:
    kind, value = parse_join_target(target)
    if kind == "invite":
        checked = await client(CheckChatInviteRequest(value))
        if isinstance(checked, ChatInviteAlready):
            return _chat_row(checked.chat, already_member=True, target=target)
        try:
            result = await client(ImportChatInviteRequest(value))
        except UserAlreadyParticipantError:
            checked = await client(CheckChatInviteRequest(value))
            if isinstance(checked, ChatInviteAlready):
                return _chat_row(checked.chat, already_member=True, target=target)
            raise
        if isinstance(result, ChatInviteAlready):
            return _chat_row(result.chat, already_member=True, target=target)
        entity = _entity_from_updates(result)
        if entity is None:
            raise ValueError(f"Joined invite {target}, but Telegram returned no chat")
        return _chat_row(entity, already_member=False, target=target)

    entity = await client.get_entity(value)
    try:
        result = await client(JoinChannelRequest(entity))
    except UserAlreadyParticipantError:
        return _chat_row(entity, already_member=True, target=target)
    joined = _entity_from_updates(result) or entity
    return _chat_row(joined, already_member=False, target=target)


async def _join_async(
    *,
    chats: list[str],
    delay: float = DEFAULT_DELAY_SECONDS,
) -> int:
    if not chats:
        return fail("other", "At least one --chat is required")
    if delay < 0:
        return fail("other", "Delay must be >= 0")
    try:
        for chat in chats:
            parse_join_target(chat)
    except ValueError as exc:
        return fail("other", str(exc))

    try:
        client = build_client()
    except ConfigError as exc:
        return fail("other", str(exc))

    joined: list[dict[str, Any]] = []
    try:
        await client.connect()
        if not await client.is_user_authorized():
            return fail(
                "not_authorized",
                "No usable secondary session. Run: python -m tg_assistant auth",
            )

        for index, chat_ref in enumerate(chats):
            if index > 0 and delay > 0:
                await asyncio.sleep(delay)
            try:
                row = await _join_one(client, chat_ref)
            except FloodWaitError as exc:
                return fail(
                    "flood_wait",
                    f"Telegram rate limit: wait {exc.seconds}s",
                    seconds=exc.seconds,
                    delay=delay,
                    count=len(joined),
                    joined=joined,
                )
            except InviteRequestSentError as exc:
                return fail(
                    "access",
                    str(exc) or "Join request sent; waiting for admin approval",
                    delay=delay,
                    count=len(joined),
                    joined=joined,
                )
            except (
                ChannelPrivateError,
                InviteHashExpiredError,
                InviteHashInvalidError,
                UsernameInvalidError,
                UsernameNotOccupiedError,
                ChannelsTooMuchError,
            ) as exc:
                return fail(
                    "access",
                    str(exc),
                    delay=delay,
                    count=len(joined),
                    joined=joined,
                )
            except (ValueError, RPCError) as exc:
                name = type(exc).__name__.upper()
                kind = "access" if "ACCESS" in name or "PRIVATE" in name else "other"
                return fail(
                    kind,
                    str(exc),
                    delay=delay,
                    count=len(joined),
                    joined=joined,
                )
            joined.append(row)

        emit_json(
            ok_payload(
                delay=delay,
                count=len(joined),
                joined=joined,
            )
        )
        return 0
    except FloodWaitError as exc:
        return fail(
            "flood_wait",
            f"Telegram rate limit: wait {exc.seconds}s",
            seconds=exc.seconds,
            delay=delay,
            count=len(joined),
            joined=joined,
        )
    except (ValueError, RPCError) as exc:
        name = type(exc).__name__.upper()
        kind = "access" if "ACCESS" in name or "PRIVATE" in name else "other"
        return fail(
            kind,
            str(exc),
            delay=delay,
            count=len(joined),
            joined=joined,
        )
    finally:
        if client.is_connected():
            await client.disconnect()


def run_join(*, chats: list[str], delay: float = DEFAULT_DELAY_SECONDS) -> int:
    return asyncio.run(_join_async(chats=chats, delay=delay))
