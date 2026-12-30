"""Join target parsing and mocked Telethon join paths."""

from __future__ import annotations

import json
from types import SimpleNamespace
from contextlib import ExitStack
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telethon.errors import FloodWaitError, UserAlreadyParticipantError
from telethon.tl.types import Channel, ChatInviteAlready

from tg_assistant.client_factory import ConfigError
from tg_assistant.join_cmd import _join_async, parse_join_target


def test_parse_join_target_public_and_invite():
    assert parse_join_target("@example_chat") == ("public", "example_chat")
    assert parse_join_target("https://t.me/example_chat") == ("public", "example_chat")
    assert parse_join_target("https://t.me/+AbCdEf") == ("invite", "AbCdEf")
    assert parse_join_target("https://t.me/joinchat/AbCdEf") == ("invite", "AbCdEf")
    with pytest.raises(ValueError):
        parse_join_target("-1001111111111")
    with pytest.raises(ValueError):
        parse_join_target("https://t.me/c/1111111111/5")


class FakeClient:
    def __init__(self) -> None:
        self.connect = AsyncMock()
        self.is_user_authorized = AsyncMock(return_value=True)
        self.disconnect = AsyncMock()
        self.get_entity = AsyncMock()
        self.request = AsyncMock()

    def is_connected(self) -> bool:
        return True

    async def __call__(self, request):
        return await self.request(request)


def _channel() -> MagicMock:
    entity = MagicMock(spec=Channel)
    entity.id = 1111111111
    entity.title = "Example Market"
    entity.username = "example_chat"
    entity.first_name = None
    return entity


def _patch_client(client: FakeClient) -> ExitStack:
    stack = ExitStack()
    stack.enter_context(patch("tg_assistant.join_cmd.build_client", return_value=client))
    stack.enter_context(
        patch(
            "tg_assistant.join_cmd.utils.get_peer_id",
            return_value=-1001111111111,
        )
    )
    return stack


@pytest.mark.asyncio
async def test_join_public_chat(capsys):
    entity = _channel()
    client = FakeClient()
    client.get_entity.return_value = entity
    client.request.return_value = SimpleNamespace(chats=[entity])

    with _patch_client(client):
        code = await _join_async(chats=["@example_chat"], delay=0)

    assert code == 0
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["ok"] is True
    row = payload["joined"][0]
    assert row["username"] == "example_chat"
    assert row["already_member"] is False
    assert row["joined"] is True
    assert row["link"] == "https://t.me/example_chat"
    client.disconnect.assert_awaited()


@pytest.mark.asyncio
async def test_join_already_member(capsys):
    entity = _channel()
    client = FakeClient()
    client.get_entity.return_value = entity
    client.request.side_effect = UserAlreadyParticipantError(request=None)

    with _patch_client(client):
        code = await _join_async(chats=["example_chat"], delay=0)

    assert code == 0
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["joined"][0]["already_member"] is True
    assert payload["joined"][0]["joined"] is False


@pytest.mark.asyncio
async def test_join_delay_between_chats(capsys):
    entity = _channel()
    client = FakeClient()
    client.get_entity.return_value = entity
    client.request.return_value = SimpleNamespace(chats=[entity])

    with (
        _patch_client(client),
        patch("tg_assistant.join_cmd.asyncio.sleep", new_callable=AsyncMock) as sleep,
    ):
        code = await _join_async(
            chats=["@example_chat", "@other_chat"], delay=12
        )

    assert code == 0
    sleep.assert_awaited_once_with(12)
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["count"] == 2


@pytest.mark.asyncio
async def test_join_flood_wait_partial(capsys):
    entity = _channel()
    client = FakeClient()
    client.get_entity.return_value = entity
    client.request.side_effect = [
        SimpleNamespace(chats=[entity]),
        FloodWaitError(request=None, capture=20),
    ]

    with _patch_client(client):
        code = await _join_async(
            chats=["@example_chat", "@other_chat"], delay=0
        )

    assert code == 1
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["error"] == "flood_wait"
    assert payload["seconds"] == 20
    assert payload["count"] == 1


@pytest.mark.asyncio
async def test_join_not_authorized(capsys):
    client = FakeClient()
    client.is_user_authorized.return_value = False

    with patch("tg_assistant.join_cmd.build_client", return_value=client):
        code = await _join_async(chats=["@example_chat"], delay=0)

    assert code == 1
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["error"] == "not_authorized"


@pytest.mark.asyncio
async def test_join_config_error(capsys):
    with patch(
        "tg_assistant.join_cmd.build_client",
        side_effect=ConfigError("missing env"),
    ):
        code = await _join_async(chats=["@example_chat"], delay=0)

    assert code == 1
    payload = json.loads(capsys.readouterr().out.strip())
    assert "missing env" in payload["message"]


@pytest.mark.asyncio
async def test_join_invite_already_member(capsys):
    entity = _channel()
    client = FakeClient()
    client.request.return_value = ChatInviteAlready(chat=entity)

    with _patch_client(client):
        code = await _join_async(chats=["https://t.me/+AbCdEf"], delay=0)

    assert code == 0
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["joined"][0]["already_member"] is True
    assert payload["joined"][0]["joined"] is False


@pytest.mark.asyncio
async def test_join_invite_imports_hash(capsys):
    entity = _channel()
    client = FakeClient()
    client.request.side_effect = [
        SimpleNamespace(title="Example Market"),
        SimpleNamespace(chats=[entity]),
    ]

    with _patch_client(client):
        code = await _join_async(chats=["https://t.me/joinchat/AbCdEf"], delay=0)

    assert code == 0
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["joined"][0]["joined"] is True
    assert client.request.await_count == 2


@pytest.mark.asyncio
async def test_join_rejects_numeric_id(capsys):
    code = await _join_async(chats=["-1001111111111"], delay=0)
    assert code == 1
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["ok"] is False
    assert "numeric id" in payload["message"]
