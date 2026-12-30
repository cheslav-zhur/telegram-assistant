"""Folder create/add with a mocked Telethon client."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from telethon.errors import FloodWaitError
from telethon.tl.functions.messages import GetDialogFiltersRequest, UpdateDialogFilterRequest
from telethon.tl.types import DialogFilter, TextWithEntities

from tg_assistant.client_factory import ConfigError
from tg_assistant.folder_cmd import _add_async, _create_async, _next_folder_id


class FakeClient:
    def __init__(self) -> None:
        self.connect = AsyncMock()
        self.is_user_authorized = AsyncMock(return_value=True)
        self.disconnect = AsyncMock()
        self.get_dialogs = AsyncMock(return_value=[])
        self.get_entity = AsyncMock()
        self.get_input_entity = AsyncMock()
        self.request = AsyncMock()

    def is_connected(self) -> bool:
        return True

    async def __call__(self, request):
        return await self.request(request)


def _entity(chat_id: int, title: str, username: str) -> SimpleNamespace:
    return SimpleNamespace(
        id=chat_id,
        title=title,
        username=username,
        first_name=None,
    )


def test_next_folder_id_skips_used():
    filters = [SimpleNamespace(id=2), SimpleNamespace(id=144)]
    assert _next_folder_id(filters) == 3


@pytest.mark.asyncio
async def test_folder_create(capsys):
    entity = _entity(1111111111, "Tennis Danang", "tennisdanang")
    peer = SimpleNamespace(channel_id=1111111111)
    client = FakeClient()
    client.get_entity.return_value = entity
    client.get_input_entity.return_value = peer

    async def request(req):
        if isinstance(req, GetDialogFiltersRequest):
            return SimpleNamespace(filters=[])
        if isinstance(req, UpdateDialogFilterRequest):
            return True
        raise AssertionError(type(req))

    client.request.side_effect = request

    with (
        patch("tg_assistant.folder_cmd.build_client", return_value=client),
        patch("tg_assistant.folder_cmd.utils.get_peer_id", return_value=-1001111111111),
    ):
        code = await _create_async(
            title="Теннис",
            chats=["tennisdanang"],
            emoticon="🎾",
        )

    assert code == 0
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["ok"] is True
    assert payload["folder"]["title"] == "Теннис"
    assert payload["folder"]["id"] == 2
    assert payload["folder"]["chats"][0]["username"] == "tennisdanang"
    update = client.request.await_args_list[-1].args[0]
    assert isinstance(update, UpdateDialogFilterRequest)
    assert isinstance(update.filter, DialogFilter)
    client.disconnect.assert_awaited()


@pytest.mark.asyncio
async def test_folder_create_duplicate_title(capsys):
    existing = DialogFilter(
        id=144,
        title=TextWithEntities(text="Теннис", entities=[]),
        pinned_peers=[],
        include_peers=[],
        exclude_peers=[],
    )
    client = FakeClient()
    client.request.return_value = SimpleNamespace(filters=[existing])

    with patch("tg_assistant.folder_cmd.build_client", return_value=client):
        code = await _create_async(title="Теннис", chats=["tennisdanang"], emoticon=None)

    assert code == 1
    payload = json.loads(capsys.readouterr().out.strip())
    assert "already exists" in payload["message"]


@pytest.mark.asyncio
async def test_folder_add(capsys):
    existing_peer = SimpleNamespace(channel_id=1)
    new_entity = _entity(222, "New Tennis", "bigtennisdanang")
    new_peer = SimpleNamespace(channel_id=222)
    existing = DialogFilter(
        id=7,
        title=TextWithEntities(text="Теннис", entities=[]),
        pinned_peers=[],
        include_peers=[existing_peer],
        exclude_peers=[],
    )
    client = FakeClient()
    client.get_entity.return_value = new_entity
    client.get_input_entity.side_effect = lambda peer: (
        new_peer if peer is new_entity else peer
    )

    async def request(req):
        if isinstance(req, GetDialogFiltersRequest):
            return SimpleNamespace(filters=[existing])
        if isinstance(req, UpdateDialogFilterRequest):
            return True
        raise AssertionError(type(req))

    client.request.side_effect = request

    with (
        patch("tg_assistant.folder_cmd.build_client", return_value=client),
        patch(
            "tg_assistant.folder_cmd.utils.get_peer_id",
            side_effect=lambda obj: -1001 if obj is existing_peer else -100222,
        ),
    ):
        code = await _add_async(folder="Теннис", chats=["bigtennisdanang"])

    assert code == 0
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["added_count"] == 1
    assert payload["added"][0]["username"] == "bigtennisdanang"


@pytest.mark.asyncio
async def test_folder_create_flood_wait(capsys):
    client = FakeClient()
    client.request.side_effect = FloodWaitError(request=None, capture=9)

    with patch("tg_assistant.folder_cmd.build_client", return_value=client):
        code = await _create_async(title="Теннис", chats=["tennisdanang"], emoticon=None)

    assert code == 1
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["error"] == "flood_wait"
    assert payload["seconds"] == 9


@pytest.mark.asyncio
async def test_folder_create_config_error(capsys):
    with patch(
        "tg_assistant.folder_cmd.build_client",
        side_effect=ConfigError("missing env"),
    ):
        code = await _create_async(title="Теннис", chats=["tennisdanang"], emoticon=None)

    assert code == 1
    payload = json.loads(capsys.readouterr().out.strip())
    assert "missing env" in payload["message"]
