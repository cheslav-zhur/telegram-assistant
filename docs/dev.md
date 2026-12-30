# Development

## Environment

- Python 3.12 (devcontainer: `mcr.microsoft.com/devcontainers/python:3.12-bookworm`)
- Deps: `requirements.txt` (`telethon`, `python-dotenv`)
- Dev/test: `requirements-dev.txt` (`pytest`, `pytest-asyncio`)
- Secrets: `.env` (gitignored). Session: `.data/secondary.session` (gitignored)
- Local operator space (gitignored): `private/` — ads/barakholki in `private/объявы/`, job lists in `private/job/`, personal scripts. Keep personal drafts out of the repo root.
- Dev Container: commit [`.devcontainer/devcontainer.json.example`](../.devcontainer/devcontainer.json.example). Local [`.devcontainer/devcontainer.json`](../.devcontainer/devcontainer.json) is gitignored (personal host mounts). First setup: `cp .devcontainer/devcontainer.json.example .devcontainer/devcontainer.json`

## Setup

```bash
pip install -r requirements.txt   # only after explicit ok / go ahead
pip install -r requirements-dev.txt   # tests; after ok / go ahead
cp .env.example .env              # TELEGRAM_API_ID / TELEGRAM_API_HASH from my.telegram.org
cp .devcontainer/devcontainer.json.example .devcontainer/devcontainer.json   # then add personal mounts if needed
python -m tg_assistant auth       # interactive terminal; secondary account only
python -m tg_assistant status
```

`postCreateCommand` in the local `.devcontainer/devcontainer.json` runs `pip install -r requirements.txt` on container create.

## Tests

Unit/async tests mock Telethon — no live Telegram, no `.env` / session reads.

```bash
python -m pytest
```

CI: [`.github/workflows/test.yml`](../.github/workflows/test.yml) runs the same on push/PR to `main` (Python 3.12, `requirements-dev.txt`).

## Commands

```bash
python -m tg_assistant status
python -m tg_assistant dialogs [--limit N]
python -m tg_assistant folders
python -m tg_assistant folder-create --title TITLE --chat ID_OR_USERNAME [--chat ...] [--emoticon EMOJI]
python -m tg_assistant folder-add --folder ID_OR_TITLE --chat ID_OR_USERNAME [--chat ...]
python -m tg_assistant archive --chat ID_OR_USERNAME [--chat ...]
python -m tg_assistant unarchive --chat ID_OR_USERNAME [--chat ...]
python -m tg_assistant topics --chat ID_OR_USERNAME [--query TEXT] [--limit N]
python -m tg_assistant find "query" [--limit N]
python -m tg_assistant search "query" [--chat ID_OR_USERNAME ...] [--limit N]
python -m tg_assistant send --file PATH [--photo PATH ...] --chat ID_OR_USERNAME [--chat ...] [--topic ID] [--log PATH | --no-log] [--delay SECONDS] [--verify-after SECONDS] [--parse-mode html|none]
python -m tg_assistant delete --chat ID_OR_USERNAME --id MESSAGE_ID [--id MESSAGE_ID ...] [--verify-after SECONDS]
python -m tg_assistant join --chat USERNAME_OR_LINK [--chat ...] [--delay SECONDS]
```

| Command | stdout |
|---|---|
| `auth` | human text; persists `.data/secondary.session` |
| `status` | JSON identity / authorization |
| `dialogs` | JSON dialog list |
| `folders` | JSON chat folders + resolved chats |
| `folder-create` | JSON created folder (id, title, chats); `--chat` repeatable; optional `--emoticon` |
| `folder-add` | JSON `added[]` / `already[]`; `--folder` id or exact title; `--chat` repeatable |
| `archive` | JSON `chats[]` (id, title, username, archived, already); `--chat` repeatable; moves dialogs to Telegram archive |
| `unarchive` | JSON `chats[]`; `--chat` repeatable; moves dialogs back to the main list |
| `topics` | JSON forum topics in a chat |
| `find` | JSON chats/contacts by title or username: id, title, type, username, link, joined |
| `search` | JSON hits: text, chat, link |
| `send` | JSON `posted[]` (message_id, link, alive; optional photo_mode / photo_message_id / photos); `--photo` repeatable album, caption if visible text ≤1024 else split; `--parse-mode html` by default; `--topic` for forums (one chat); `--delay` 45; `--verify-after` 3; default log `private/объявы/posting-log.jsonl` |
| `delete` | JSON `deleted[]` (message_id, link, already_gone, deleted, verified_gone); one `--chat`; `--id` repeatable; refuses messages that are not outgoing from this account; `--verify-after` 3 |
| `join` | JSON `joined[]` (chat_id, username, title, link, already_member, joined); `--chat` username / t.me / invite, repeatable; `--delay` 10 |

Machine commands print **JSON only** on stdout. Errors:

```json
{"ok": false, "error": "flood_wait|not_authorized|access|other", "message": "…", "seconds": null}
```

`flood_sleep_threshold = 0` — FloodWait is reported, never auto-retried.

## Package layout

```
tg_assistant/
  cli.py              # argparse entry
  client_factory.py   # .env + TelegramClient
  auth_cmd.py         # auth + status
  dialogs_cmd.py      # iter_dialogs
  folders_cmd.py      # GetDialogFilters
  folder_cmd.py       # create folders / add chats
  archive_cmd.py      # archive / unarchive dialogs
  topics_cmd.py       # GetForumTopics
  find_cmd.py         # contacts.Search for chats and usernames
  search_cmd.py       # scoped / SearchGlobalRequest
  send_cmd.py         # send_message / send_file + posting-log JSONL
  delete_cmd.py       # delete own messages in one chat
  join_cmd.py         # join public chats or invite links
  links.py            # t.me deep links
  errors.py           # JSON error envelope
```

## Product plan

[plans/2026-11-07-0915-feat-telegram-auth-search-mvp-plan.md](plans/2026-11-07-0915-feat-telegram-auth-search-mvp-plan.md)
