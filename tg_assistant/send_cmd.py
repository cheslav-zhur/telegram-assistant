"""Send plain text from a file to one or more chats; append posting log."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from telethon import utils
from telethon.errors import FloodWaitError, RPCError

from tg_assistant.client_factory import REPO_ROOT, ConfigError, build_client
from tg_assistant.errors import emit_json, fail, ok_payload
from tg_assistant.links import chat_username, message_link

DEFAULT_LOG_PATH = REPO_ROOT / "private" / "posting-log.jsonl"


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


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def _read_text_file(path: Path) -> str:
    if not path.is_file():
        raise FileNotFoundError(f"File not found: {path}")
    text = path.read_text(encoding="utf-8")
    if not text.strip():
        raise ValueError(f"File is empty: {path}")
    return text


def _append_log(log_path: Path, entry: dict[str, Any]) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False, default=str))
        fh.write("\n")


def _log_entry(
    *,
    posted: dict[str, Any],
    source: str,
) -> dict[str, Any]:
    return {
        "posted_at": datetime.now().astimezone().isoformat(),
        "chat_id": posted["chat_id"],
        "username": posted["username"],
        "title": posted["title"],
        "message_id": posted["message_id"],
        "link": posted["link"],
        "source": source,
        "by": "secondary",
    }


async def _send_one(
    client,
    *,
    chat_ref: str,
    text: str,
    source: str,
    log_path: Path | None,
) -> dict[str, Any]:
    entity = await _resolve_chat(client, chat_ref)
    message = await client.send_message(entity, text)
    chat_id = utils.get_peer_id(entity)
    username = chat_username(entity)
    title = getattr(entity, "title", None) or getattr(entity, "first_name", None) or ""
    row: dict[str, Any] = {
        "chat_id": chat_id,
        "username": username,
        "title": title,
        "message_id": message.id,
        "date": _iso(getattr(message, "date", None)),
        "link": message_link(
            message_id=message.id,
            chat_id=chat_id,
            username=username,
        ),
        "logged": False,
    }
    if log_path is not None:
        _append_log(log_path, _log_entry(posted=row, source=source))
        row["logged"] = True
    return row


async def _send_async(
    *,
    file: str,
    chats: list[str],
    log_path: Path | None,
) -> int:
    if not chats:
        return fail("other", "At least one --chat is required")

    path = Path(file)
    try:
        text = _read_text_file(path)
    except FileNotFoundError as exc:
        return fail("other", str(exc))
    except ValueError as exc:
        return fail("other", str(exc))

    source = str(path)
    posted: list[dict[str, Any]] = []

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

        for chat_ref in chats:
            try:
                row = await _send_one(
                    client,
                    chat_ref=chat_ref,
                    text=text,
                    source=source,
                    log_path=log_path,
                )
            except FloodWaitError as exc:
                return fail(
                    "flood_wait",
                    f"Telegram rate limit: wait {exc.seconds}s",
                    seconds=exc.seconds,
                    source=source,
                    count=len(posted),
                    posted=posted,
                )
            except (ValueError, RPCError) as exc:
                name = type(exc).__name__.upper()
                kind = "access" if "ACCESS" in name or "PEER" in name else "other"
                return fail(
                    kind,
                    str(exc),
                    source=source,
                    count=len(posted),
                    posted=posted,
                )
            posted.append(row)

        emit_json(
            ok_payload(
                source=source,
                count=len(posted),
                posted=posted,
            )
        )
        return 0
    except FloodWaitError as exc:
        return fail(
            "flood_wait",
            f"Telegram rate limit: wait {exc.seconds}s",
            seconds=exc.seconds,
            source=source,
            count=len(posted),
            posted=posted,
        )
    except (ValueError, RPCError) as exc:
        name = type(exc).__name__.upper()
        kind = "access" if "ACCESS" in name or "PEER" in name else "other"
        return fail(
            kind,
            str(exc),
            source=source,
            count=len(posted),
            posted=posted,
        )
    finally:
        if client.is_connected():
            await client.disconnect()


def resolve_log_path(*, log: str | None, no_log: bool) -> Path | None:
    if no_log:
        return None
    if log is not None:
        return Path(log)
    return DEFAULT_LOG_PATH


def run_send(
    *,
    file: str,
    chats: list[str],
    log: str | None = None,
    no_log: bool = False,
) -> int:
    return asyncio.run(
        _send_async(
            file=file,
            chats=chats,
            log_path=resolve_log_path(log=log, no_log=no_log),
        )
    )
