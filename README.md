# My Telegram assistant

[![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Telethon](https://img.shields.io/badge/Telethon-1.45-26A5E4?logo=telegram&logoColor=white)](https://docs.telethon.dev/)
[![Telegram](https://img.shields.io/badge/Telegram-MTProto-26A5E4?logo=telegram&logoColor=white)](https://core.telegram.org/)

Local Telegram helper.

- Secondary user account (MTProto / Telethon)
- Ask-time search across joined dialogs
- Find chats and contacts by title or username
- Dialog and folder listing
- Create folders and add chats
- Archive and unarchive chats
- Citeable hits: text, chat, link
- Plain-text send from a file (optional posting log)
- Delete own messages by chat and id
- Join a public chat or invite link

## Not in this slice

- Local message index
- Auto-join
- Monitoring
- MCP

## Safety

- Do not authenticate a primary personal account
- Session path: `.data/secondary.session`

## Docs

- Setup / CLI: [docs/dev.md](docs/dev.md)
- Agent playbook: [AGENTS.md](AGENTS.md)
