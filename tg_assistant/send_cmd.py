"""Send text (and optional photo) from files to chats; append posting log."""

from __future__ import annotations

import asyncio
import html
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from telethon import utils
from telethon.errors import FloodWaitError, RPCError
from telethon.tl.types import MessageEmpty

from tg_assistant.client_factory import REPO_ROOT, ConfigError, build_client
from tg_assistant.errors import emit_json, fail, ok_payload
from tg_assistant.links import chat_username, message_link

DEFAULT_LOG_PATH = REPO_ROOT / "private" / "объявы" / "posting-log.jsonl"
DEFAULT_DELAY_SECONDS = 45
DEFAULT_VERIFY_AFTER_SECONDS = 3
CAPTION_MAX_CHARS = 1024
DEFAULT_PARSE_MODE = "html"
_HTML_TAG_RE = re.compile(r"<[^>]+>")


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


def _require_photo_file(path: Path) -> Path:
    if not path.is_file():
        raise FileNotFoundError(f"Photo not found: {path}")
    return path


def normalize_photo_args(photo: str | list[str] | None) -> list[str]:
    if photo is None:
        return []
    if isinstance(photo, str):
        values = [photo]
    else:
        values = list(photo)
    cleaned = [item.strip() for item in values if item and item.strip()]
    if len(cleaned) > 10:
        raise ValueError("At most 10 --photo files (Telegram album limit)")
    return cleaned


def visible_text(text: str, parse_mode: str | None) -> str:
    if parse_mode == "html":
        return html.unescape(_HTML_TAG_RE.sub("", text))
    return text


def resolve_parse_mode(raw: str | None) -> str | None:
    if raw is None:
        return DEFAULT_PARSE_MODE
    value = raw.strip().lower()
    if value in {"", "none", "plain"}:
        return None
    if value == "html":
        return "html"
    raise ValueError("parse-mode must be html or none")


def _usable_message(message: Any, *, chat_ref: str):
    if message is None or isinstance(message, MessageEmpty):
        raise ValueError(
            f"Telegram returned no usable message for {chat_ref} "
            "(likely filtered, slowmode, or restricted)"
        )
    return message


def _usable_messages(result: Any, *, chat_ref: str) -> list[Any]:
    if isinstance(result, list):
        if not result:
            raise ValueError(
                f"Telegram returned no usable message for {chat_ref} "
                "(likely filtered, slowmode, or restricted)"
            )
        return [_usable_message(item, chat_ref=chat_ref) for item in result]
    return [_usable_message(result, chat_ref=chat_ref)]


def _photo_send_file(photo_paths: list[Path]) -> str | list[str]:
    files = [str(path) for path in photo_paths]
    if len(files) == 1:
        return files[0]
    return files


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
    entry = {
        "posted_at": datetime.now().astimezone().isoformat(),
        "chat_id": posted["chat_id"],
        "username": posted["username"],
        "title": posted["title"],
        "message_id": posted["message_id"],
        "link": posted["link"],
        "source": source,
        "by": "secondary",
    }
    for key in (
        "alive",
        "photo",
        "photos",
        "photo_mode",
        "photo_message_id",
        "photo_message_ids",
        "photo_link",
        "topic_id",
    ):
        if key in posted and posted[key] is not None:
            entry[key] = posted[key]
    return entry


async def _message_alive(client, entity, message_id: int) -> bool:
    got = await client.get_messages(entity, ids=message_id)
    if got is None or isinstance(got, MessageEmpty):
        return False
    return getattr(got, "id", None) == message_id


async def _verify_messages(
    client,
    entity,
    *,
    chat_ref: str,
    message_ids: list[int],
    verify_after: float,
) -> bool:
    await asyncio.sleep(verify_after)
    for mid in message_ids:
        if not await _message_alive(client, entity, mid):
            raise ValueError(
                f"Message {mid} in {chat_ref} disappeared after send "
                f"(deleted or filtered; checked after {verify_after}s)"
            )
    return True


async def _send_one(
    client,
    *,
    chat_ref: str,
    text: str,
    source: str,
    log_path: Path | None,
    verify_after: float,
    photo_paths: list[Path],
    parse_mode: str | None,
    topic_id: int | None,
) -> dict[str, Any]:
    entity = await _resolve_chat(client, chat_ref)
    photo_messages: list[Any] = []
    photo_mode = None
    send_kwargs: dict[str, Any] = {}
    if parse_mode:
        send_kwargs["parse_mode"] = parse_mode
    if topic_id is not None:
        send_kwargs["reply_to"] = topic_id

    if not photo_paths:
        message = _usable_message(
            await client.send_message(entity, text, **send_kwargs),
            chat_ref=chat_ref,
        )
    elif len(visible_text(text, parse_mode)) <= CAPTION_MAX_CHARS:
        photo_mode = "album" if len(photo_paths) > 1 else "caption"
        photo_messages = _usable_messages(
            await client.send_file(
                entity,
                _photo_send_file(photo_paths),
                caption=text,
                **send_kwargs,
            ),
            chat_ref=chat_ref,
        )
        message = photo_messages[0]
    else:
        photo_mode = "split"
        photo_kwargs: dict[str, Any] = {}
        if topic_id is not None:
            photo_kwargs["reply_to"] = topic_id
        photo_messages = _usable_messages(
            await client.send_file(
                entity, _photo_send_file(photo_paths), **photo_kwargs
            ),
            chat_ref=chat_ref,
        )
        message = _usable_message(
            await client.send_message(entity, text, **send_kwargs),
            chat_ref=chat_ref,
        )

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
        "photo": str(photo_paths[0]) if photo_paths else None,
        "photos": [str(path) for path in photo_paths] or None,
        "photo_mode": photo_mode,
        "photo_message_id": (
            photo_messages[0].id
            if photo_mode == "split" and photo_messages
            else None
        ),
        "photo_message_ids": (
            [item.id for item in photo_messages] if photo_messages else None
        ),
        "photo_link": (
            message_link(
                message_id=photo_messages[0].id,
                chat_id=chat_id,
                username=username,
            )
            if photo_mode == "split" and photo_messages
            else None
        ),
        "topic_id": topic_id,
        "alive": None,
        "logged": False,
    }

    if verify_after > 0:
        ids = [message.id]
        if photo_mode == "split":
            ids.extend(item.id for item in photo_messages)
        elif photo_mode == "album":
            ids.extend(item.id for item in photo_messages[1:])
        row["alive"] = await _verify_messages(
            client,
            entity,
            chat_ref=chat_ref,
            message_ids=ids,
            verify_after=verify_after,
        )

    if log_path is not None:
        _append_log(log_path, _log_entry(posted=row, source=source))
        row["logged"] = True
    return row


async def _send_async(
    *,
    file: str,
    chats: list[str],
    log_path: Path | None,
    delay: float = DEFAULT_DELAY_SECONDS,
    verify_after: float = DEFAULT_VERIFY_AFTER_SECONDS,
    photo: str | list[str] | None = None,
    parse_mode: str | None = DEFAULT_PARSE_MODE,
    topic_id: int | None = None,
) -> int:
    if not chats:
        return fail("other", "At least one --chat is required")
    if delay < 0:
        return fail("other", "Delay must be >= 0")
    if verify_after < 0:
        return fail("other", "Verify-after must be >= 0")
    if topic_id is not None and topic_id < 1:
        return fail("other", "Topic must be >= 1")
    if topic_id is not None and len(chats) != 1:
        return fail("other", "--topic requires exactly one --chat")
    try:
        parse_mode = resolve_parse_mode(parse_mode)
    except ValueError as exc:
        return fail("other", str(exc))

    path = Path(file)
    try:
        text = _read_text_file(path)
        photo_paths = [
            _require_photo_file(Path(item)) for item in normalize_photo_args(photo)
        ]
    except FileNotFoundError as exc:
        return fail("other", str(exc))
    except ValueError as exc:
        return fail("other", str(exc))

    source = str(path)
    photo_label = [str(item) for item in photo_paths] or None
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

        for index, chat_ref in enumerate(chats):
            if index > 0 and delay > 0:
                await asyncio.sleep(delay)
            try:
                row = await _send_one(
                    client,
                    chat_ref=chat_ref,
                    text=text,
                    source=source,
                    log_path=log_path,
                    verify_after=verify_after,
                    photo_paths=photo_paths,
                    parse_mode=parse_mode,
                    topic_id=topic_id,
                )
            except FloodWaitError as exc:
                return fail(
                    "flood_wait",
                    f"Telegram rate limit: wait {exc.seconds}s",
                    seconds=exc.seconds,
                    source=source,
                    photo=photo_label[0] if photo_label else None,
                    photos=photo_label,
                    delay=delay,
                    verify_after=verify_after,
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
                    photo=photo_label[0] if photo_label else None,
                    photos=photo_label,
                    delay=delay,
                    verify_after=verify_after,
                    count=len(posted),
                    posted=posted,
                )
            posted.append(row)

        emit_json(
            ok_payload(
                source=source,
                photo=photo_label[0] if photo_label else None,
                photos=photo_label,
                delay=delay,
                verify_after=verify_after,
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
            photo=photo_label[0] if photo_label else None,
            photos=photo_label,
            delay=delay,
            verify_after=verify_after,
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
            photo=photo_label[0] if photo_label else None,
            photos=photo_label,
            delay=delay,
            verify_after=verify_after,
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
    delay: float = DEFAULT_DELAY_SECONDS,
    verify_after: float = DEFAULT_VERIFY_AFTER_SECONDS,
    photo: str | list[str] | None = None,
    parse_mode: str | None = DEFAULT_PARSE_MODE,
    topic_id: int | None = None,
) -> int:
    return asyncio.run(
        _send_async(
            file=file,
            chats=chats,
            log_path=resolve_log_path(log=log, no_log=no_log),
            delay=delay,
            verify_after=verify_after,
            photo=photo,
            parse_mode=parse_mode,
            topic_id=topic_id,
        )
    )
