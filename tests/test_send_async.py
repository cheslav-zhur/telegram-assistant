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
    DEFAULT_LOG_PATH,
    _read_text_file,
    _send_async,
    resolve_log_path,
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

    with (
        patch("tg_assistant.send_cmd.build_client", return_value=client),
        patch(
            "tg_assistant.send_cmd.utils.get_peer_id",
            return_value=-1001111111111,
        ),
    ):
        code = await _send_async(
            file=str(ad),
            chats=["@example_chat"],
            log_path=log_path,
        )

    assert code == 0
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["ok"] is True
    assert payload["count"] == 1
    assert payload["posted"][0]["message_id"] == 42
    assert payload["posted"][0]["username"] == "example_chat"
    assert payload["posted"][0]["link"] == "https://t.me/example_chat/42"
    assert payload["posted"][0]["logged"] is True

    lines = log_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    entry = json.loads(lines[0])
    assert entry["message_id"] == 42
    assert entry["username"] == "example_chat"
    assert entry["by"] == "secondary"
    assert entry["source"] == str(ad)
    client.send_message.assert_awaited_once()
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
        code = await _send_async(file=str(ad), chats=["-1002"], log_path=None)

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
        code = await _send_async(file=str(ad), chats=["me"], log_path=None)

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
        code = await _send_async(file=str(ad), chats=["me"], log_path=None)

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
    )
    assert code == 1
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["error"] == "other"
    assert "not found" in payload["message"].lower()
