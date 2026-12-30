# Telegram assistant

[![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Telethon](https://img.shields.io/badge/Telethon-1.45-26A5E4?logo=telegram&logoColor=white)](https://docs.telethon.dev/)
[![Telegram](https://img.shields.io/badge/Telegram-MTProto-26A5E4?logo=telegram&logoColor=white)](https://core.telegram.org/)
[![Tests](https://github.com/cheslav-zhur/telegram-assistant/actions/workflows/test.yml/badge.svg)](https://github.com/cheslav-zhur/telegram-assistant/actions/workflows/test.yml)

Local CLI for a **secondary** Telegram account. Search dialogs, inspect folders, and send or delete your own messages from the terminal or from an AI assistant.

## What it does

- Auth and status for a secondary user session (Telethon / MTProto)
- List dialogs, folders, and forum topics
- Find chats and contacts by title or username
- Search messages and return citeable hits: text, chat, link
- Send text or photos from a file, with an optional posting log
- Delete own messages by chat and id
- Join a public chat or invite link
- Create folders, add chats, archive and unarchive

Machine commands print JSON on stdout. FloodWait is reported, never auto-retried.

## Safety

- Secondary account only — do not authenticate a primary personal account
- Session path: `.data/secondary.session`
- Secrets stay in gitignored `.env`; personal lists and drafts stay in gitignored `private/`

## Docs

- Setup and CLI: [docs/dev.md](docs/dev.md)
- Agent playbook: [AGENTS.md](AGENTS.md)
