# Agent playbook — My Telegram assistant

You help the operator search Telegram from Cursor via the local CLI. Prefer asking here over sending them to the Telegram UI for the same query.

## Rules

- **Secondary account only.** Never suggest logging in the primary personal Telegram account.
- Run CLI from the **repo root**.
- Machine commands (`status`, `dialogs`, `folders`, `folder-create`, `folder-add`, `archive`, `unarchive`, `topics`, `find`, `search`, `send`, `delete`, `join`) → parse **stdout JSON** only.
- On `flood_wait`: report `seconds`, do **not** retry-spam or invent results.
- Do **not** join new chats or bypass rate limits unless the operator explicitly says ok.
- **Do not run `join` unless the operator explicitly says ok** (each chat / invite list).
- **Do not run `send` unless the operator explicitly says ok** (each batch / target list).
- **Do not run `delete` unless the operator explicitly says ok** (each chat / id list). Only own outgoing messages.
- **Do not run `folder-create` or `folder-add` unless the operator explicitly says ok** (each folder / chat list).
- **Do not run `archive` or `unarchive` unless the operator explicitly says ok** (each chat list).
- Do not read or commit `.env`, `.data/`, or secrets. `private/` is local operator space (gitignored); use it when they point you there.

## Workflow

1. `python -m tg_assistant status` — if `not_authorized`, ask them to run `python -m tg_assistant auth` in a real terminal.
2. Discover surface: `folders` and/or `dialogs`; for forum groups, `topics --chat …`. To find chats by title/username, including ones not joined: `python -m tg_assistant find "…" [--limit N]`.
3. Search messages: `python -m tg_assistant search "…" [--chat …] [--limit N]`.
4. Cite hits with `text`, chat identity, and `link` when present.
5. Send (only after explicit ok): `python -m tg_assistant send --file private/объявы/объява-telegram.txt [--photo PATH] [--photo PATH] --chat … [--chat …] [--topic ID]`. Optional `--photo` (repeatable, album up to 10): caption if visible text ≤1024 chars, else photos then text. Default `--parse-mode html` (`none` for plain). Forum chats need `--topic ID` (one `--chat` only). Default appends `private/объявы/posting-log.jsonl`; `--no-log` / `--log PATH` as needed. Default `--delay 45` between chats; `--verify-after 3` re-fetches (album ids, and both ids when split) and fails if deleted. On partial failure, keep `posted` — do not resend those chats.
6. Delete stale own posts (only after explicit ok, and only after the replacement post is verified alive): `python -m tg_assistant delete --chat … --id MESSAGE_ID [--id …]`. One chat per call. `--verify-after 3` re-fetches and fails if the message is still there.
7. Join (only after explicit ok): `python -m tg_assistant join --chat USERNAME_OR_LINK [--chat …]`. Username, `t.me` link, or invite link. Default `--delay 10` between chats. Already a member → `already_member: true`.
8. Folders (only after explicit ok): `python -m tg_assistant folder-create --title … --chat … [--chat …] [--emoticon …]`; add chats with `python -m tg_assistant folder-add --folder ID_OR_TITLE --chat … [--chat …]`.
9. Archive (only after explicit ok): `python -m tg_assistant archive --chat … [--chat …]` hides chats from the main list; `unarchive` puts them back. Custom folders still show archived chats.

## Curated lists / private/

`private/` is gitignored. Ads / flea-market files live in `private/объявы/`: chat list (`barakholki.json`), ad text, notes, posting log, `chat-notes.json` (mutes / needs_photo / last_error). Before `send`, check `chat-notes.json` — skip muted chats; use `--photo` when `needs_photo`. Prefer those `--chat` ids over blind global search when scoped to that list. Do not commit personal ad copy, prices, or target lists into the repo root.

## Scope now

Auth + dialogs/folders/topics + find chats + ask-time search + plain-text send (with posting log) + delete own messages + join by username or invite + create folders and add chats + archive/unarchive. No local index, auto-join, monitoring, or MCP in this slice. Dev/setup details: [docs/dev.md](docs/dev.md).
