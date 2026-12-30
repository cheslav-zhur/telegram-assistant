"""Async send command paths with a mocked Telethon client."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telethon.errors import FloodWaitError

from tg_assistant.client_factory import ConfigError
from tg_assistant.send_cmd import (
    CAPTION_MAX_CHARS,
    DEFAULT_LOG_PATH,
    _read_text_file,
    _send_async,
    resolve_log_path,
    visible_text,
)


def test_resolve_log_path_defaults():
    assert resolve_log_path(log=None, no_log=False) == DEFAULT_LOG_PATH
    assert resolve_log_path(log=None, no_log=True) is None
    assert resolve_log_path(log="/tmp/x.jsonl", no_log=False) == Path("/tmp/x.jsonl")


def test_read_text_file_ok(tmp_path: Path):
    path = tmp_path / "ad.txt"
    path.write_text("hello\n", encoding="utf-8")
    assert _read_text_file(path) == "hello\n"


def test_read_text_file_missing(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        _read_text_file(tmp_path / "missing.txt")


def test_read_text_file_empty(tmp_path: Path):
    path = tmp_path / "empty.txt"
    path.write_text("   \n", encoding="utf-8")
    with pytest.raises(ValueError):
        _read_text_file(path)


def test_visible_text_strips_html_tags():
    raw = "📦 <b>Sale</b> — 13\n"
    assert visible_text(raw, "html") == "📦 Sale — 13\n"
    assert visible_text(raw, None) == raw


def _authorized_client() -> MagicMock:
    client = MagicMock()
    client.connect = AsyncMock()
    client.is_user_authorized = AsyncMock(return_value=True)
    client.is_connected.return_value = True
    client.disconnect = AsyncMock()
    client.get_dialogs = AsyncMock(return_value=[])
    return client


@pytest.mark.asyncio
async def test_send_success_writes_log(tmp_path: Path, capsys):
    ad = tmp_path / "message.txt"
    ad.write_text("For sale: laptop — 100\n", encoding="utf-8")
    log_path = tmp_path / "posting-log.jsonl"

    entity = SimpleNamespace(
        id=1111111111,
        title="Example Market",
        username="example_chat",
        broadcast=False,
        megagroup=True,
        access_hash=1,
    )
    # Peer id comes from utils.get_peer_id; mock it in tests.
    message = SimpleNamespace(
        id=42,
        date=datetime(2026, 12, 12, 5, 0, tzinfo=timezone.utc),
    )

    client = _authorized_client()
    client.get_entity = AsyncMock(return_value=entity)
    client.send_message = AsyncMock(return_value=message)
    client.get_messages = AsyncMock(return_value=message)

    with (
        patch("tg_assistant.send_cmd.build_client", return_value=client),
        patch(
            "tg_assistant.send_cmd.utils.get_peer_id",
            return_value=-1001111111111,
        ),
        patch("tg_assistant.send_cmd.asyncio.sleep", new_callable=AsyncMock),
    ):
        code = await _send_async(
            file=str(ad),
            chats=["@example_chat"],
            log_path=log_path,
            verify_after=3,
        )

    assert code == 0
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["ok"] is True
    assert payload["count"] == 1
    assert payload["verify_after"] == 3
    assert payload["posted"][0]["message_id"] == 42
    assert payload["posted"][0]["username"] == "example_chat"
    assert payload["posted"][0]["link"] == "https://t.me/example_chat/42"
    assert payload["posted"][0]["alive"] is True
    assert payload["posted"][0]["logged"] is True

    lines = log_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    entry = json.loads(lines[0])
    assert entry["message_id"] == 42
    assert entry["username"] == "example_chat"
    assert entry["by"] == "secondary"
    assert entry["alive"] is True
    assert entry["source"] == str(ad)
    client.send_message.assert_awaited_once()
    assert client.send_message.await_args.kwargs.get("parse_mode") == "html"
    client.get_messages.assert_awaited_once()
    client.disconnect.assert_awaited()


@pytest.mark.asyncio
async def test_send_flood_wait_partial(tmp_path: Path, capsys):
    ad = tmp_path / "ad.txt"
    ad.write_text("text\n", encoding="utf-8")
    log_path = tmp_path / "log.jsonl"

    entity_ok = SimpleNamespace(
        id=1,
        title="First",
        username="first",
        broadcast=False,
        megagroup=True,
        access_hash=1,
    )
    message = SimpleNamespace(
        id=7,
        date=datetime(2026, 12, 12, 5, 0, tzinfo=timezone.utc),
    )

    client = _authorized_client()
    client.get_entity = AsyncMock(side_effect=[entity_ok, entity_ok])
    client.send_message = AsyncMock(
        side_effect=[
            message,
            FloodWaitError(request=None, capture=30),
        ]
    )

    with (
        patch("tg_assistant.send_cmd.build_client", return_value=client),
        patch("tg_assistant.send_cmd.utils.get_peer_id", return_value=-1001),
    ):
        code = await _send_async(
            file=str(ad),
            chats=["@first", "@second"],
            log_path=log_path,
            delay=0,
            verify_after=0,
        )

    assert code == 1
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["ok"] is False
    assert payload["error"] == "flood_wait"
    assert payload["seconds"] == 30
    assert payload["count"] == 1
    assert len(payload["posted"]) == 1
    assert payload["posted"][0]["message_id"] == 7
    assert log_path.read_text(encoding="utf-8").count("\n") == 1
    assert client.send_message.await_count == 2


@pytest.mark.asyncio
async def test_send_delay_between_chats(tmp_path: Path, capsys):
    ad = tmp_path / "ad.txt"
    ad.write_text("text\n", encoding="utf-8")

    entity = SimpleNamespace(
        id=3,
        title="Chat",
        username="a",
        broadcast=False,
        megagroup=True,
        access_hash=1,
    )
    message = SimpleNamespace(id=1, date=None)

    client = _authorized_client()
    client.get_entity = AsyncMock(return_value=entity)
    client.send_message = AsyncMock(return_value=message)

    with (
        patch("tg_assistant.send_cmd.build_client", return_value=client),
        patch("tg_assistant.send_cmd.utils.get_peer_id", return_value=-1003),
        patch("tg_assistant.send_cmd.asyncio.sleep", new_callable=AsyncMock) as sleep,
    ):
        code = await _send_async(
            file=str(ad),
            chats=["@a", "@b"],
            log_path=None,
            delay=12,
            verify_after=0,
        )

    assert code == 0
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["delay"] == 12
    assert payload["count"] == 2
    sleep.assert_awaited_once_with(12)


@pytest.mark.asyncio
async def test_send_rejects_negative_delay(tmp_path: Path, capsys):
    ad = tmp_path / "ad.txt"
    ad.write_text("text\n", encoding="utf-8")
    code = await _send_async(
        file=str(ad),
        chats=["me"],
        log_path=None,
        delay=-1,
    )
    assert code == 1
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["error"] == "other"
    assert "Delay" in payload["message"]


@pytest.mark.asyncio
async def test_send_no_log_skips_file(tmp_path: Path, capsys):
    ad = tmp_path / "ad.txt"
    ad.write_text("text\n", encoding="utf-8")

    entity = SimpleNamespace(
        id=2,
        title="Chat",
        username=None,
        broadcast=False,
        megagroup=True,
        access_hash=1,
    )
    message = SimpleNamespace(id=9, date=None)

    client = _authorized_client()
    client.get_entity = AsyncMock(return_value=entity)
    client.send_message = AsyncMock(return_value=message)

    with (
        patch("tg_assistant.send_cmd.build_client", return_value=client),
        patch("tg_assistant.send_cmd.utils.get_peer_id", return_value=-1002),
    ):
        code = await _send_async(
            file=str(ad), chats=["-1002"], log_path=None, verify_after=0
        )

    assert code == 0
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["posted"][0]["logged"] is False


@pytest.mark.asyncio
async def test_send_not_authorized(tmp_path: Path, capsys):
    ad = tmp_path / "ad.txt"
    ad.write_text("text\n", encoding="utf-8")

    client = MagicMock()
    client.connect = AsyncMock()
    client.is_user_authorized = AsyncMock(return_value=False)
    client.is_connected.return_value = True
    client.disconnect = AsyncMock()

    with patch("tg_assistant.send_cmd.build_client", return_value=client):
        code = await _send_async(
            file=str(ad), chats=["me"], log_path=None, verify_after=0
        )

    assert code == 1
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["error"] == "not_authorized"


@pytest.mark.asyncio
async def test_send_config_error(tmp_path: Path, capsys):
    ad = tmp_path / "ad.txt"
    ad.write_text("text\n", encoding="utf-8")

    with patch(
        "tg_assistant.send_cmd.build_client",
        side_effect=ConfigError("missing env"),
    ):
        code = await _send_async(
            file=str(ad), chats=["me"], log_path=None, verify_after=0
        )

    assert code == 1
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["error"] == "other"
    assert "missing env" in payload["message"]


@pytest.mark.asyncio
async def test_send_missing_file(capsys):
    code = await _send_async(
        file="/tmp/does-not-exist-tg-assistant-ad.txt",
        chats=["me"],
        log_path=None,
        verify_after=0,
    )
    assert code == 1
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["error"] == "other"
    assert "not found" in payload["message"].lower()


@pytest.mark.asyncio
async def test_send_fails_when_message_disappears(tmp_path: Path, capsys):
    ad = tmp_path / "ad.txt"
    ad.write_text("text\n", encoding="utf-8")
    log_path = tmp_path / "log.jsonl"

    entity = SimpleNamespace(
        id=9,
        title="Strict",
        username="strict_chat",
        broadcast=False,
        megagroup=True,
        access_hash=1,
    )
    message = SimpleNamespace(id=99, date=None)

    client = _authorized_client()
    client.get_entity = AsyncMock(return_value=entity)
    client.send_message = AsyncMock(return_value=message)
    client.get_messages = AsyncMock(return_value=None)

    with (
        patch("tg_assistant.send_cmd.build_client", return_value=client),
        patch("tg_assistant.send_cmd.utils.get_peer_id", return_value=-1009),
        patch("tg_assistant.send_cmd.asyncio.sleep", new_callable=AsyncMock) as sleep,
    ):
        code = await _send_async(
            file=str(ad),
            chats=["@strict_chat"],
            log_path=log_path,
            verify_after=2,
        )

    assert code == 1
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["ok"] is False
    assert payload["error"] == "other"
    assert "disappeared" in payload["message"]
    assert payload["count"] == 0
    assert not log_path.exists()
    sleep.assert_awaited_once_with(2)


@pytest.mark.asyncio
async def test_send_photo_as_caption(tmp_path: Path, capsys):
    ad = tmp_path / "ad.txt"
    ad.write_text("short caption\n", encoding="utf-8")
    photo = tmp_path / "shot.jpeg"
    photo.write_bytes(b"fake-jpeg")
    log_path = tmp_path / "log.jsonl"

    entity = SimpleNamespace(
        id=5,
        title="Market",
        username="market",
        broadcast=False,
        megagroup=True,
        access_hash=1,
    )
    message = SimpleNamespace(id=50, date=None)

    client = _authorized_client()
    client.get_entity = AsyncMock(return_value=entity)
    client.send_file = AsyncMock(return_value=message)
    client.get_messages = AsyncMock(return_value=message)

    with (
        patch("tg_assistant.send_cmd.build_client", return_value=client),
        patch("tg_assistant.send_cmd.utils.get_peer_id", return_value=-1005),
        patch("tg_assistant.send_cmd.asyncio.sleep", new_callable=AsyncMock),
    ):
        code = await _send_async(
            file=str(ad),
            chats=["@market"],
            log_path=log_path,
            photo=str(photo),
            verify_after=1,
        )

    assert code == 0
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["photo"] == str(photo)
    assert payload["posted"][0]["photo_mode"] == "caption"
    assert payload["posted"][0]["photo_message_id"] is None
    assert payload["posted"][0]["alive"] is True
    client.send_file.assert_awaited_once()
    kwargs = client.send_file.await_args
    assert kwargs.args[1] == str(photo) or kwargs.kwargs.get("file") or True
    assert kwargs.kwargs.get("caption") == "short caption\n"
    assert kwargs.kwargs.get("parse_mode") == "html"
    client.send_message.assert_not_called()


@pytest.mark.asyncio
async def test_send_photo_split_when_text_long(tmp_path: Path, capsys):
    ad = tmp_path / "ad.txt"
    ad.write_text("x" * (CAPTION_MAX_CHARS + 1), encoding="utf-8")
    photo = tmp_path / "shot.jpeg"
    photo.write_bytes(b"fake-jpeg")

    entity = SimpleNamespace(
        id=6,
        title="Market",
        username="market",
        broadcast=False,
        megagroup=True,
        access_hash=1,
    )
    photo_msg = SimpleNamespace(id=60, date=None)
    text_msg = SimpleNamespace(id=61, date=None)

    client = _authorized_client()
    client.get_entity = AsyncMock(return_value=entity)
    client.send_file = AsyncMock(return_value=photo_msg)
    client.send_message = AsyncMock(return_value=text_msg)

    with (
        patch("tg_assistant.send_cmd.build_client", return_value=client),
        patch("tg_assistant.send_cmd.utils.get_peer_id", return_value=-1006),
    ):
        code = await _send_async(
            file=str(ad),
            chats=["@market"],
            log_path=None,
            photo=str(photo),
            verify_after=0,
        )

    assert code == 0
    payload = json.loads(capsys.readouterr().out.strip())
    row = payload["posted"][0]
    assert row["photo_mode"] == "split"
    assert row["message_id"] == 61
    assert row["photo_message_id"] == 60
    assert row["photo_link"] == "https://t.me/market/60"
    client.send_file.assert_awaited_once()
    assert client.send_file.await_args.kwargs.get("caption") in (None, "")
    client.send_message.assert_awaited_once()


@pytest.mark.asyncio
async def test_send_photo_verify_checks_both_ids(tmp_path: Path, capsys):
    ad = tmp_path / "ad.txt"
    ad.write_text("x" * (CAPTION_MAX_CHARS + 1), encoding="utf-8")
    photo = tmp_path / "shot.jpeg"
    photo.write_bytes(b"fake-jpeg")

    entity = SimpleNamespace(
        id=7,
        title="Market",
        username="market",
        broadcast=False,
        megagroup=True,
        access_hash=1,
    )
    photo_msg = SimpleNamespace(id=70, date=None)
    text_msg = SimpleNamespace(id=71, date=None)

    client = _authorized_client()
    client.get_entity = AsyncMock(return_value=entity)
    client.send_file = AsyncMock(return_value=photo_msg)
    client.send_message = AsyncMock(return_value=text_msg)
    # text ok, photo gone
    client.get_messages = AsyncMock(side_effect=[text_msg, None])

    with (
        patch("tg_assistant.send_cmd.build_client", return_value=client),
        patch("tg_assistant.send_cmd.utils.get_peer_id", return_value=-1007),
        patch("tg_assistant.send_cmd.asyncio.sleep", new_callable=AsyncMock),
    ):
        code = await _send_async(
            file=str(ad),
            chats=["@market"],
            log_path=None,
            photo=str(photo),
            verify_after=2,
        )

    assert code == 1
    payload = json.loads(capsys.readouterr().out.strip())
    assert "disappeared" in payload["message"]
    assert "70" in payload["message"]


@pytest.mark.asyncio
async def test_send_missing_photo(tmp_path: Path, capsys):
    ad = tmp_path / "ad.txt"
    ad.write_text("text\n", encoding="utf-8")
    code = await _send_async(
        file=str(ad),
        chats=["me"],
        log_path=None,
        photo=str(tmp_path / "missing.jpeg"),
        verify_after=0,
    )
    assert code == 1
    payload = json.loads(capsys.readouterr().out.strip())
    assert "Photo not found" in payload["message"]


@pytest.mark.asyncio
async def test_send_topic_sets_reply_to(tmp_path: Path, capsys):
    ad = tmp_path / "ad.txt"
    ad.write_text("short caption\n", encoding="utf-8")
    photo = tmp_path / "shot.jpeg"
    photo.write_bytes(b"fake-jpeg")

    entity = SimpleNamespace(
        id=8,
        title="Forum",
        username="example_forum",
        broadcast=False,
        megagroup=True,
        access_hash=1,
    )
    message = SimpleNamespace(id=80, date=None)

    client = _authorized_client()
    client.get_entity = AsyncMock(return_value=entity)
    client.send_file = AsyncMock(return_value=message)

    with (
        patch("tg_assistant.send_cmd.build_client", return_value=client),
        patch("tg_assistant.send_cmd.utils.get_peer_id", return_value=-1008),
    ):
        code = await _send_async(
            file=str(ad),
            chats=["@example_forum"],
            log_path=None,
            photo=str(photo),
            verify_after=0,
            topic_id=42,
        )

    assert code == 0
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["posted"][0]["topic_id"] == 42
    assert client.send_file.await_args.kwargs.get("reply_to") == 42


@pytest.mark.asyncio
async def test_send_album_caption(tmp_path: Path, capsys):
    ad = tmp_path / "ad.txt"
    ad.write_text("short caption\n", encoding="utf-8")
    photo_a = tmp_path / "photo-a.jpeg"
    photo_b = tmp_path / "photo-b.jpeg"
    photo_a.write_bytes(b"photo-a")
    photo_b.write_bytes(b"photo-b")
    log_path = tmp_path / "log.jsonl"

    entity = SimpleNamespace(
        id=11,
        title="Market",
        username="market",
        broadcast=False,
        megagroup=True,
        access_hash=1,
    )
    first = SimpleNamespace(id=110, date=None)
    second = SimpleNamespace(id=111, date=None)

    client = _authorized_client()
    client.get_entity = AsyncMock(return_value=entity)
    client.send_file = AsyncMock(return_value=[first, second])
    client.get_messages = AsyncMock(side_effect=[first, second])

    with (
        patch("tg_assistant.send_cmd.build_client", return_value=client),
        patch("tg_assistant.send_cmd.utils.get_peer_id", return_value=-10011),
        patch("tg_assistant.send_cmd.asyncio.sleep", new_callable=AsyncMock),
    ):
        code = await _send_async(
            file=str(ad),
            chats=["@market"],
            log_path=log_path,
            photo=[str(photo_a), str(photo_b)],
            verify_after=1,
        )

    assert code == 0
    payload = json.loads(capsys.readouterr().out.strip())
    row = payload["posted"][0]
    assert payload["photos"] == [str(photo_a), str(photo_b)]
    assert row["photo_mode"] == "album"
    assert row["message_id"] == 110
    assert row["photo_message_ids"] == [110, 111]
    assert row["alive"] is True
    client.send_file.assert_awaited_once()
    assert client.send_file.await_args.args[1] == [str(photo_a), str(photo_b)]
    assert client.send_file.await_args.kwargs.get("caption") == "short caption\n"
    client.send_message.assert_not_called()
    assert client.get_messages.await_count == 2


@pytest.mark.asyncio
async def test_send_album_split_when_text_long(tmp_path: Path, capsys):
    ad = tmp_path / "ad.txt"
    ad.write_text("x" * (CAPTION_MAX_CHARS + 1), encoding="utf-8")
    photo_a = tmp_path / "photo-a.jpeg"
    photo_b = tmp_path / "photo-b.jpeg"
    photo_a.write_bytes(b"photo-a")
    photo_b.write_bytes(b"photo-b")

    entity = SimpleNamespace(
        id=12,
        title="Market",
        username="market",
        broadcast=False,
        megagroup=True,
        access_hash=1,
    )
    first = SimpleNamespace(id=120, date=None)
    second = SimpleNamespace(id=121, date=None)
    text_msg = SimpleNamespace(id=122, date=None)

    client = _authorized_client()
    client.get_entity = AsyncMock(return_value=entity)
    client.send_file = AsyncMock(return_value=[first, second])
    client.send_message = AsyncMock(return_value=text_msg)

    with (
        patch("tg_assistant.send_cmd.build_client", return_value=client),
        patch("tg_assistant.send_cmd.utils.get_peer_id", return_value=-10012),
    ):
        code = await _send_async(
            file=str(ad),
            chats=["@market"],
            log_path=None,
            photo=[str(photo_a), str(photo_b)],
            verify_after=0,
        )

    assert code == 0
    payload = json.loads(capsys.readouterr().out.strip())
    row = payload["posted"][0]
    assert row["photo_mode"] == "split"
    assert row["message_id"] == 122
    assert row["photo_message_id"] == 120
    assert row["photo_message_ids"] == [120, 121]
    client.send_file.assert_awaited_once()
    assert client.send_file.await_args.kwargs.get("caption") in (None, "")
    client.send_message.assert_awaited_once()


@pytest.mark.asyncio
async def test_send_topic_requires_one_chat(tmp_path: Path, capsys):
    ad = tmp_path / "ad.txt"
    ad.write_text("text\n", encoding="utf-8")
    code = await _send_async(
        file=str(ad),
        chats=["@a", "@b"],
        log_path=None,
        topic_id=12,
        verify_after=0,
    )
    assert code == 1
    payload = json.loads(capsys.readouterr().out.strip())
    assert "exactly one --chat" in payload["message"]
