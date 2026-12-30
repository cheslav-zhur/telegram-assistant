"""Chat discovery via mocked contacts.Search."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telethon.errors import FloodWaitError
from telethon.tl.types import Channel, PeerChannel

from tg_assistant.client_factory import ConfigError
from tg_assistant.find_cmd import _find_async, _hits_from_found


class FakeClient:
    def __init__(self) -> None:
        self.connect = AsyncMock()
        self.is_user_authorized = AsyncMock(return_value=True)
        self.disconnect = AsyncMock()
        self.request = AsyncMock()

    def is_connected(self) -> bool:
        return True

    async def __call__(self, request):
        return await self.request(request)


def _channel(*, channel_id: int, title: str, username: str) -> MagicMock:
    entity = MagicMock(spec=Channel)
    entity.id = channel_id
    entity.title = title
    entity.username = username
    entity.megagroup = True
    entity.broadcast = False
    entity.participants_count = 42
    entity.first_name = None
    return entity


def test_hits_from_found_marks_joined_and_global():
    joined = _channel(channel_id=111, title="Joined Market", username="joined_market")
    other = _channel(channel_id=222, title="Other Market", username="other_market")
    result = SimpleNamespace(
        my_results=[PeerChannel(channel_id=111)],
        results=[PeerChannel(channel_id=222), PeerChannel(channel_id=111)],
        chats=[joined, other],
        users=[],
    )

    with patch("tg_assistant.find_cmd.utils.get_peer_id", side_effect=[-100111, -100222]):
        hits = _hits_from_found(result, limit=20)

    assert [h["username"] for h in hits] == ["joined_market", "other_market"]
    assert hits[0]["joined"] is True
    assert hits[1]["joined"] is False
    assert hits[0]["link"] == "https://t.me/joined_market"
    assert hits[1]["type"] == "supergroup"


@pytest.mark.asyncio
async def test_find_returns_hits(capsys):
    entity = _channel(channel_id=1111111111, title="Example Market", username="example_chat")
    client = FakeClient()
    client.request.return_value = SimpleNamespace(
        my_results=[PeerChannel(channel_id=1111111111)],
        results=[],
        chats=[entity],
        users=[],
    )

    with (
        patch("tg_assistant.find_cmd.build_client", return_value=client),
        patch("tg_assistant.find_cmd.utils.get_peer_id", return_value=-1001111111111),
    ):
        code = await _find_async(query="example market", limit=10)

    assert code == 0
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["ok"] is True
    assert payload["count"] == 1
    hit = payload["hits"][0]
    assert hit["username"] == "example_chat"
    assert hit["joined"] is True
    client.disconnect.assert_awaited()


@pytest.mark.asyncio
async def test_find_rejects_empty_query(capsys):
    code = await _find_async(query="  ", limit=10)
    assert code == 1
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["error"] == "other"


@pytest.mark.asyncio
async def test_find_flood_wait(capsys):
    client = FakeClient()
    client.request.side_effect = FloodWaitError(request=None, capture=11)

    with patch("tg_assistant.find_cmd.build_client", return_value=client):
        code = await _find_async(query="market", limit=5)

    assert code == 1
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["error"] == "flood_wait"
    assert payload["seconds"] == 11


@pytest.mark.asyncio
async def test_find_not_authorized(capsys):
    client = FakeClient()
    client.is_user_authorized.return_value = False

    with patch("tg_assistant.find_cmd.build_client", return_value=client):
        code = await _find_async(query="market", limit=5)

    assert code == 1
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["error"] == "not_authorized"


@pytest.mark.asyncio
async def test_find_config_error(capsys):
    with patch(
        "tg_assistant.find_cmd.build_client",
        side_effect=ConfigError("missing env"),
    ):
        code = await _find_async(query="market", limit=5)

    assert code == 1
    payload = json.loads(capsys.readouterr().out.strip())
    assert "missing env" in payload["message"]
