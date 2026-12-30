"""Async delete command paths with a mocked Telethon client."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telethon.errors import FloodWaitError
from telethon.tl.types import Message as TlMessage
from telethon.tl.types import MessageEmpty

from tg_assistant.client_factory import ConfigError
from tg_assistant.delete_cmd import _delete_async, _normalize_ids


def test_normalize_ids_dedupes_and_rejects_invalid():
    assert _normalize_ids([7, 7, 8]) == [7, 8]
    with pytest.raises(ValueError):
        _normalize_ids([])
    with pytest.raises(ValueError):
        _normalize_ids([0])


def _authorized_client() -> MagicMock:
    client = MagicMock()
    client.connect = AsyncMock()
    client.is_user_authorized = AsyncMock(return_value=True)
    client.is_connected.return_value = True
    client.disconnect = AsyncMock()
    client.get_dialogs = AsyncMock(return_value=[])
    return client


def _entity() -> SimpleNamespace:
    return SimpleNamespace(
        id=1111111111,
        title="Example Market",
        username="example_chat",
        broadcast=False,
        megagroup=True,
        access_hash=1,
    )


def _outgoing(message_id: int) -> MagicMock:
    live = MagicMock(spec=TlMessage)
    live.id = message_id
    live.out = True
    return live


@pytest.mark.asyncio
async def test_delete_own_message_and_verify(capsys):
    entity = _entity()
    live = _outgoing(42)

    client = _authorized_client()
    client.get_entity = AsyncMock(return_value=entity)
    client.get_messages = AsyncMock(side_effect=[live, None])
    client.delete_messages = AsyncMock(return_value=[])

    with (
        patch("tg_assistant.delete_cmd.build_client", return_value=client),
        patch(
            "tg_assistant.delete_cmd.utils.get_peer_id",
            return_value=-1001111111111,
        ),
        patch("tg_assistant.delete_cmd.asyncio.sleep", new_callable=AsyncMock) as sleep,
    ):
        code = await _delete_async(chat="@example_chat", ids=[42], verify_after=2)

    assert code == 0
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["ok"] is True
    assert payload["count"] == 1
    row = payload["deleted"][0]
    assert row["message_id"] == 42
    assert row["deleted"] is True
    assert row["already_gone"] is False
    assert row["verified_gone"] is True
    assert row["link"] == "https://t.me/example_chat/42"
    client.delete_messages.assert_awaited_once()
    assert client.delete_messages.await_args.args[1] == [42]
    assert client.delete_messages.await_args.kwargs.get("revoke") is True
    sleep.assert_awaited_once_with(2)
    client.disconnect.assert_awaited()


@pytest.mark.asyncio
async def test_delete_already_gone_skips_api(capsys):
    entity = _entity()
    client = _authorized_client()
    client.get_entity = AsyncMock(return_value=entity)
    client.get_messages = AsyncMock(return_value=None)
    client.delete_messages = AsyncMock()

    with (
        patch("tg_assistant.delete_cmd.build_client", return_value=client),
        patch(
            "tg_assistant.delete_cmd.utils.get_peer_id",
            return_value=-1001111111111,
        ),
    ):
        code = await _delete_async(chat="@example_chat", ids=[42], verify_after=0)

    assert code == 0
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["deleted"][0]["already_gone"] is True
    assert payload["deleted"][0]["deleted"] is False
    client.delete_messages.assert_not_called()


@pytest.mark.asyncio
async def test_delete_refuses_incoming_message(capsys):
    entity = _entity()
    incoming = MagicMock(spec=TlMessage)
    incoming.id = 42
    incoming.out = False

    client = _authorized_client()
    client.get_entity = AsyncMock(return_value=entity)
    client.get_messages = AsyncMock(return_value=incoming)
    client.delete_messages = AsyncMock()

    with (
        patch("tg_assistant.delete_cmd.build_client", return_value=client),
        patch(
            "tg_assistant.delete_cmd.utils.get_peer_id",
            return_value=-1001111111111,
        ),
    ):
        code = await _delete_async(chat="@example_chat", ids=[42], verify_after=0)

    assert code == 1
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["error"] == "access"
    assert "not an outgoing" in payload["message"]
    client.delete_messages.assert_not_called()


@pytest.mark.asyncio
async def test_delete_fails_when_still_present(capsys):
    entity = _entity()
    live = _outgoing(42)

    client = _authorized_client()
    client.get_entity = AsyncMock(return_value=entity)
    client.get_messages = AsyncMock(side_effect=[live, live])
    client.delete_messages = AsyncMock(return_value=[])

    with (
        patch("tg_assistant.delete_cmd.build_client", return_value=client),
        patch(
            "tg_assistant.delete_cmd.utils.get_peer_id",
            return_value=-1001111111111,
        ),
        patch("tg_assistant.delete_cmd.asyncio.sleep", new_callable=AsyncMock),
    ):
        code = await _delete_async(chat="@example_chat", ids=[42], verify_after=1)

    assert code == 1
    payload = json.loads(capsys.readouterr().out.strip())
    assert "still present" in payload["message"]


@pytest.mark.asyncio
async def test_delete_not_authorized(capsys):
    client = MagicMock()
    client.connect = AsyncMock()
    client.is_user_authorized = AsyncMock(return_value=False)
    client.is_connected.return_value = True
    client.disconnect = AsyncMock()

    with patch("tg_assistant.delete_cmd.build_client", return_value=client):
        code = await _delete_async(chat="me", ids=[1], verify_after=0)

    assert code == 1
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["error"] == "not_authorized"


@pytest.mark.asyncio
async def test_delete_config_error(capsys):
    with patch(
        "tg_assistant.delete_cmd.build_client",
        side_effect=ConfigError("missing env"),
    ):
        code = await _delete_async(chat="me", ids=[1], verify_after=0)

    assert code == 1
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["error"] == "other"
    assert "missing env" in payload["message"]


@pytest.mark.asyncio
async def test_delete_flood_wait(capsys):
    entity = _entity()
    live = _outgoing(42)

    client = _authorized_client()
    client.get_entity = AsyncMock(return_value=entity)
    client.get_messages = AsyncMock(return_value=live)
    client.delete_messages = AsyncMock(
        side_effect=FloodWaitError(request=None, capture=12)
    )

    with (
        patch("tg_assistant.delete_cmd.build_client", return_value=client),
        patch(
            "tg_assistant.delete_cmd.utils.get_peer_id",
            return_value=-1001111111111,
        ),
    ):
        code = await _delete_async(chat="@example_chat", ids=[42], verify_after=0)

    assert code == 1
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["error"] == "flood_wait"
    assert payload["seconds"] == 12


@pytest.mark.asyncio
async def test_delete_message_empty_counts_as_gone(capsys):
    entity = _entity()
    empty = MagicMock(spec=MessageEmpty)
    empty.id = 42

    client = _authorized_client()
    client.get_entity = AsyncMock(return_value=entity)
    client.get_messages = AsyncMock(return_value=empty)
    client.delete_messages = AsyncMock()

    with (
        patch("tg_assistant.delete_cmd.build_client", return_value=client),
        patch(
            "tg_assistant.delete_cmd.utils.get_peer_id",
            return_value=-1001111111111,
        ),
    ):
        code = await _delete_async(chat="@example_chat", ids=[42], verify_after=0)

    assert code == 0
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["deleted"][0]["already_gone"] is True
    client.delete_messages.assert_not_called()
