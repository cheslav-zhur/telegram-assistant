"""Async topics command paths with a mocked Telethon client."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telethon.errors import FloodWaitError
from telethon.tl.types import Channel, ChatPhotoEmpty

from tg_assistant.client_factory import ConfigError
from tg_assistant.topics_cmd import _list_topics, _parse_chat_ref, _topics_async


def _channel(*, channel_id: int, title: str, forum: bool) -> Channel:
    return Channel(
        id=channel_id,
        title=title,
        photo=ChatPhotoEmpty(),
        date=datetime(2020, 1, 1, tzinfo=timezone.utc),
        forum=forum,
        megagroup=True,
    )


def test_parse_chat_ref_int_and_title():
    assert _parse_chat_ref("-1001111111111") == -1001111111111
    assert _parse_chat_ref(" Example Forum ") == "Example Forum"


@pytest.mark.asyncio
async def test_topics_rejects_bad_limit(capsys):
    code = await _topics_async(chat="x", query=None, limit=0)
    assert code == 1
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["error"] == "other"


@pytest.mark.asyncio
async def test_topics_config_error(capsys):
    with patch(
        "tg_assistant.topics_cmd.build_client",
        side_effect=ConfigError("missing env"),
    ):
        code = await _topics_async(chat="x", query=None, limit=10)
    assert code == 1
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["error"] == "other"
    assert "missing env" in payload["message"]


@pytest.mark.asyncio
async def test_topics_not_forum(capsys):
    entity = _channel(channel_id=1, title="Not Forum", forum=False)
    client = MagicMock()
    client.connect = AsyncMock()
    client.is_user_authorized = AsyncMock(return_value=True)
    client.is_connected.return_value = True
    client.disconnect = AsyncMock()

    with (
        patch("tg_assistant.topics_cmd.build_client", return_value=client),
        patch(
            "tg_assistant.topics_cmd._resolve_chat",
            AsyncMock(return_value=entity),
        ),
    ):
        code = await _topics_async(chat="-1001", query=None, limit=10)

    assert code == 1
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["ok"] is False
    assert "not a forum" in payload["message"]


@pytest.mark.asyncio
async def test_topics_success(capsys):
    entity = _channel(channel_id=1111111111, title="Example Forum", forum=True)
    client = MagicMock()
    client.connect = AsyncMock()
    client.is_user_authorized = AsyncMock(return_value=True)
    client.is_connected.return_value = True
    client.disconnect = AsyncMock()
    client.get_input_entity = AsyncMock(return_value="peer")

    with (
        patch("tg_assistant.topics_cmd.build_client", return_value=client),
        patch(
            "tg_assistant.topics_cmd._resolve_chat",
            AsyncMock(return_value=entity),
        ),
        patch(
            "tg_assistant.topics_cmd._list_topics",
            AsyncMock(
                return_value=[
                    {
                        "id": 42,
                        "title": "General",
                        "top_message": 100,
                        "closed": False,
                        "link": "https://t.me/c/1111111111/42",
                    }
                ]
            ),
        ),
        patch("tg_assistant.topics_cmd.utils.get_peer_id", return_value=-1001111111111),
    ):
        code = await _topics_async(chat="-1001111111111", query="general", limit=5)

    assert code == 0
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["ok"] is True
    assert payload["forum"] is True
    assert payload["chat_id"] == -1001111111111
    assert payload["query"] == "general"
    assert payload["count"] == 1
    assert payload["topics"][0]["id"] == 42
    assert payload["topics"][0]["title"] == "General"
    client.disconnect.assert_awaited()


@pytest.mark.asyncio
async def test_topics_flood_wait(capsys):
    entity = _channel(channel_id=1111111111, title="Example Forum", forum=True)
    client = MagicMock()
    client.connect = AsyncMock()
    client.is_user_authorized = AsyncMock(return_value=True)
    client.is_connected.return_value = True
    client.disconnect = AsyncMock()
    client.get_input_entity = AsyncMock(return_value="peer")

    with (
        patch("tg_assistant.topics_cmd.build_client", return_value=client),
        patch(
            "tg_assistant.topics_cmd._resolve_chat",
            AsyncMock(return_value=entity),
        ),
        patch("tg_assistant.topics_cmd.utils.get_peer_id", return_value=-1001111111111),
        patch(
            "tg_assistant.topics_cmd._list_topics",
            AsyncMock(side_effect=FloodWaitError(request=None, capture=9)),
        ),
    ):
        code = await _topics_async(chat="-1001111111111", query=None, limit=5)

    assert code == 1
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["error"] == "flood_wait"
    assert payload["seconds"] == 9


@pytest.mark.asyncio
async def test_list_topics_paginates_until_limit():
    page1 = [
        SimpleNamespace(id=i, title=str(i), top_message=i * 10, closed=False)
        for i in range(1, 101)
    ]
    page2 = [SimpleNamespace(id=101, title="B", top_message=1010, closed=True)]
    client = AsyncMock(
        side_effect=[
            SimpleNamespace(topics=page1, messages=[]),
            SimpleNamespace(topics=page2, messages=[]),
        ]
    )

    rows = await _list_topics(
        client,
        peer="peer",
        chat_id=-1001111111111,
        username=None,
        query=None,
        limit=101,
    )
    assert len(rows) == 101
    assert rows[0]["id"] == 1
    assert rows[-1]["id"] == 101
    assert rows[-1]["closed"] is True
    assert rows[0]["link"] == "https://t.me/c/1111111111/1"
    assert client.await_count == 2
