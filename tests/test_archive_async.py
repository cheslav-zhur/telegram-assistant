"""Archive/unarchive command paths with a mocked Telethon client."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from telethon.errors import FloodWaitError

from tg_assistant.archive_cmd import ARCHIVE_FOLDER_ID, MAIN_FOLDER_ID, _move_async
from tg_assistant.client_factory import ConfigError


class FakeClient:
    def __init__(self) -> None:
        self.connect = AsyncMock()
        self.is_user_authorized = AsyncMock(return_value=True)
        self.disconnect = AsyncMock()
        self.get_dialogs = AsyncMock(return_value=[])
        self.get_entity = AsyncMock()
        self.edit_folder = AsyncMock()
        self._dialogs: list[SimpleNamespace] = []

    def is_connected(self) -> bool:
        return True

    async def iter_dialogs(self):
        for dialog in self._dialogs:
            yield dialog


def _entity() -> SimpleNamespace:
    return SimpleNamespace(
        id=1111111111,
        title="Example Market",
        username="example_chat",
        first_name=None,
    )


@pytest.mark.asyncio
async def test_archive_chat(capsys):
    entity = _entity()
    dialog = SimpleNamespace(id=-1001111111111, folder_id=MAIN_FOLDER_ID)
    client = FakeClient()
    client.get_entity.return_value = entity
    client._dialogs = [dialog]

    async def edit_folder(ent, folder_id):
        dialog.folder_id = folder_id

    client.edit_folder.side_effect = edit_folder

    with (
        patch("tg_assistant.archive_cmd.build_client", return_value=client),
        patch(
            "tg_assistant.archive_cmd.utils.get_peer_id",
            return_value=-1001111111111,
        ),
    ):
        code = await _move_async(chats=["example_chat"], folder_id=ARCHIVE_FOLDER_ID)

    assert code == 0
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["ok"] is True
    assert payload["chats"][0]["archived"] is True
    assert payload["chats"][0]["already"] is False
    client.edit_folder.assert_awaited()
    client.disconnect.assert_awaited()


@pytest.mark.asyncio
async def test_archive_already_archived(capsys):
    entity = _entity()
    client = FakeClient()
    client.get_entity.return_value = entity
    client._dialogs = [SimpleNamespace(id=-1001111111111, folder_id=ARCHIVE_FOLDER_ID)]

    with (
        patch("tg_assistant.archive_cmd.build_client", return_value=client),
        patch(
            "tg_assistant.archive_cmd.utils.get_peer_id",
            return_value=-1001111111111,
        ),
    ):
        code = await _move_async(chats=["example_chat"], folder_id=ARCHIVE_FOLDER_ID)

    assert code == 0
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["chats"][0]["already"] is True
    client.edit_folder.assert_not_called()


@pytest.mark.asyncio
async def test_unarchive_chat(capsys):
    entity = _entity()
    dialog = SimpleNamespace(id=-1001111111111, folder_id=ARCHIVE_FOLDER_ID)
    client = FakeClient()
    client.get_entity.return_value = entity
    client._dialogs = [dialog]

    async def edit_folder(ent, folder_id):
        dialog.folder_id = folder_id

    client.edit_folder.side_effect = edit_folder

    with (
        patch("tg_assistant.archive_cmd.build_client", return_value=client),
        patch(
            "tg_assistant.archive_cmd.utils.get_peer_id",
            return_value=-1001111111111,
        ),
    ):
        code = await _move_async(chats=["example_chat"], folder_id=MAIN_FOLDER_ID)

    assert code == 0
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["chats"][0]["archived"] is False


@pytest.mark.asyncio
async def test_archive_flood_wait(capsys):
    entity = _entity()
    client = FakeClient()
    client.get_entity.return_value = entity
    client._dialogs = [SimpleNamespace(id=-1001111111111, folder_id=MAIN_FOLDER_ID)]
    client.edit_folder.side_effect = FloodWaitError(request=None, capture=8)

    with (
        patch("tg_assistant.archive_cmd.build_client", return_value=client),
        patch(
            "tg_assistant.archive_cmd.utils.get_peer_id",
            return_value=-1001111111111,
        ),
    ):
        code = await _move_async(chats=["example_chat"], folder_id=ARCHIVE_FOLDER_ID)

    assert code == 1
    payload = json.loads(capsys.readouterr().out.strip())
    assert payload["error"] == "flood_wait"
    assert payload["seconds"] == 8


@pytest.mark.asyncio
async def test_archive_config_error(capsys):
    with patch(
        "tg_assistant.archive_cmd.build_client",
        side_effect=ConfigError("missing env"),
    ):
        code = await _move_async(chats=["example_chat"], folder_id=ARCHIVE_FOLDER_ID)

    assert code == 1
    payload = json.loads(capsys.readouterr().out.strip())
    assert "missing env" in payload["message"]
