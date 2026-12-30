"""CLI entry: auth | status | dialogs | folders | folder-create | folder-add | archive | unarchive | topics | find | search | send | delete | join."""

from __future__ import annotations

import argparse


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m tg_assistant",
        description=(
            "Local Telegram tools for a SECONDARY user account "
            "(auth, list dialogs/folders/topics, find chats, ask-time search, send, delete, join, edit folders, archive)."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("auth", help="Interactive login; persist session under .data/")
    sub.add_parser("status", help="JSON: whether the secondary session is usable")

    dialogs = sub.add_parser("dialogs", help="JSON: list accessible dialogs")
    dialogs.add_argument("--limit", type=int, default=100, help="Max dialogs (default 100)")

    sub.add_parser("folders", help="JSON: list Telegram chat folders and their chats")

    folder_create = sub.add_parser(
        "folder-create", help="JSON: create a chat folder and include chats"
    )
    folder_create.add_argument("--title", required=True, help="Folder title")
    folder_create.add_argument(
        "--chat",
        action="append",
        default=[],
        required=True,
        metavar="ID_OR_USERNAME",
        help="Chat to include (repeatable)",
    )
    folder_create.add_argument(
        "--emoticon",
        default=None,
        help="Optional folder emoji",
    )

    folder_add = sub.add_parser(
        "folder-add", help="JSON: add chats to an existing folder"
    )
    folder_add.add_argument(
        "--folder",
        required=True,
        metavar="ID_OR_TITLE",
        help="Folder id or exact title",
    )
    folder_add.add_argument(
        "--chat",
        action="append",
        default=[],
        required=True,
        metavar="ID_OR_USERNAME",
        help="Chat to add (repeatable)",
    )

    archive = sub.add_parser(
        "archive", help="JSON: archive chats so they leave the main list"
    )
    archive.add_argument(
        "--chat",
        action="append",
        default=[],
        required=True,
        metavar="ID_OR_USERNAME",
        help="Chat to archive (repeatable)",
    )

    unarchive = sub.add_parser(
        "unarchive", help="JSON: move archived chats back to the main list"
    )
    unarchive.add_argument(
        "--chat",
        action="append",
        default=[],
        required=True,
        metavar="ID_OR_USERNAME",
        help="Chat to unarchive (repeatable)",
    )

    topics = sub.add_parser("topics", help="JSON: list forum topics in a chat")
    topics.add_argument(
        "--chat",
        required=True,
        metavar="ID_OR_USERNAME",
        help="Forum chat id, username, or title",
    )
    topics.add_argument(
        "--query",
        default=None,
        help="Optional filter by topic title (Telegram server-side q)",
    )
    topics.add_argument("--limit", type=int, default=100, help="Max topics (default 100)")

    find = sub.add_parser("find", help="JSON: find chats and contacts by title or username")
    find.add_argument("query", help="Chat title or username query")
    find.add_argument("--limit", type=int, default=20, help="Max hits (default 20)")

    search = sub.add_parser("search", help="JSON: native Telegram search")
    search.add_argument("query", help="Search query")
    search.add_argument(
        "--chat",
        action="append",
        default=[],
        metavar="ID_OR_USERNAME",
        help="Limit search to this chat (repeatable)",
    )
    search.add_argument("--limit", type=int, default=20, help="Max hits (default 20)")

    send = sub.add_parser(
        "send", help="JSON: send text from a file to chat(s), optional photo"
    )
    send.add_argument(
        "--file",
        required=True,
        metavar="PATH",
        help="UTF-8 text file to post (e.g. private/message.txt)",
    )
    send.add_argument(
        "--photo",
        action="append",
        default=[],
        metavar="PATH",
        help=(
            "Optional image; repeat for an album. "
            "Caption if text ≤1024 chars, else photos then text"
        ),
    )
    send.add_argument(
        "--chat",
        action="append",
        default=[],
        required=True,
        metavar="ID_OR_USERNAME",
        help="Target chat id, username, or title (repeatable)",
    )
    log_group = send.add_mutually_exclusive_group()
    log_group.add_argument(
        "--log",
        default=None,
        metavar="PATH",
        help="Append JSONL posting log here (default: private/объявы/posting-log.jsonl)",
    )
    log_group.add_argument(
        "--no-log",
        action="store_true",
        help="Do not append a posting log",
    )
    send.add_argument(
        "--delay",
        type=float,
        default=45,
        metavar="SECONDS",
        help="Pause between chats after each successful send (default 45; 0 to disable)",
    )
    send.add_argument(
        "--verify-after",
        type=float,
        default=3,
        metavar="SECONDS",
        help=(
            "Re-fetch the message after this many seconds; fail if gone "
            "(default 3; 0 to skip)"
        ),
    )
    send.add_argument(
        "--parse-mode",
        default="html",
        choices=["html", "none"],
        help="Telegram text formatting (default html; none for plain text)",
    )
    send.add_argument(
        "--topic",
        type=int,
        default=None,
        metavar="ID",
        help="Forum topic id (requires exactly one --chat)",
    )

    delete = sub.add_parser(
        "delete", help="JSON: delete own messages in one chat"
    )
    delete.add_argument(
        "--chat",
        required=True,
        metavar="ID_OR_USERNAME",
        help="Target chat id, username, or title",
    )
    delete.add_argument(
        "--id",
        dest="ids",
        action="append",
        type=int,
        required=True,
        metavar="MESSAGE_ID",
        help="Outgoing message id to delete (repeatable)",
    )
    delete.add_argument(
        "--verify-after",
        type=float,
        default=3,
        metavar="SECONDS",
        help=(
            "Re-fetch each deleted message after this many seconds; "
            "fail if still present (default 3; 0 to skip)"
        ),
    )

    join = sub.add_parser("join", help="JSON: join a public chat or invite link")
    join.add_argument(
        "--chat",
        action="append",
        default=[],
        required=True,
        metavar="USERNAME_OR_LINK",
        help="Username, t.me link, or invite link (repeatable)",
    )
    join.add_argument(
        "--delay",
        type=float,
        default=10,
        metavar="SECONDS",
        help="Pause between joins after each success (default 10; 0 to disable)",
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "auth":
        from tg_assistant.auth_cmd import run_auth

        return run_auth()
    if args.command == "status":
        from tg_assistant.auth_cmd import run_status

        return run_status()
    if args.command == "dialogs":
        from tg_assistant.dialogs_cmd import run_dialogs

        return run_dialogs(limit=args.limit)
    if args.command == "folders":
        from tg_assistant.folders_cmd import run_folders

        return run_folders()
    if args.command == "folder-create":
        from tg_assistant.folder_cmd import run_folder_create

        return run_folder_create(
            title=args.title,
            chats=args.chat,
            emoticon=args.emoticon,
        )
    if args.command == "folder-add":
        from tg_assistant.folder_cmd import run_folder_add

        return run_folder_add(folder=args.folder, chats=args.chat)
    if args.command == "archive":
        from tg_assistant.archive_cmd import run_archive

        return run_archive(chats=args.chat)
    if args.command == "unarchive":
        from tg_assistant.archive_cmd import run_unarchive

        return run_unarchive(chats=args.chat)
    if args.command == "topics":
        from tg_assistant.topics_cmd import run_topics

        return run_topics(chat=args.chat, query=args.query, limit=args.limit)
    if args.command == "find":
        from tg_assistant.find_cmd import run_find

        return run_find(query=args.query, limit=args.limit)
    if args.command == "search":
        from tg_assistant.search_cmd import run_search

        return run_search(query=args.query, chats=args.chat, limit=args.limit)
    if args.command == "send":
        from tg_assistant.send_cmd import run_send

        return run_send(
            file=args.file,
            chats=args.chat,
            log=args.log,
            no_log=args.no_log,
            delay=args.delay,
            verify_after=args.verify_after,
            photo=args.photo or None,
            parse_mode=args.parse_mode,
            topic_id=args.topic,
        )
    if args.command == "delete":
        from tg_assistant.delete_cmd import run_delete

        return run_delete(
            chat=args.chat,
            ids=args.ids,
            verify_after=args.verify_after,
        )
    if args.command == "join":
        from tg_assistant.join_cmd import run_join

        return run_join(chats=args.chat, delay=args.delay)
    parser.error(f"unknown command: {args.command}")
    return 2
