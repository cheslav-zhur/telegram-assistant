import pytest

from tg_assistant.cli import build_parser


def test_find_args():
    args = build_parser().parse_args(["find", "example market", "--limit", "8"])
    assert args.command == "find"
    assert args.query == "example market"
    assert args.limit == 8


def test_find_default_limit():
    args = build_parser().parse_args(["find", "market"])
    assert args.limit == 20


def test_search_args():
    args = build_parser().parse_args(
        ["search", "iphone", "--chat", "123", "--chat", "me", "--limit", "5"]
    )
    assert args.command == "search"
    assert args.query == "iphone"
    assert args.chat == ["123", "me"]
    assert args.limit == 5


def test_dialogs_default_limit():
    args = build_parser().parse_args(["dialogs"])
    assert args.command == "dialogs"
    assert args.limit == 100


def test_topics_args():
    args = build_parser().parse_args(
        ["topics", "--chat", "-1001111111111", "--query", "general", "--limit", "5"]
    )
    assert args.command == "topics"
    assert args.chat == "-1001111111111"
    assert args.query == "general"
    assert args.limit == 5


def test_topics_requires_chat():
    with pytest.raises(SystemExit):
        build_parser().parse_args(["topics"])


def test_status_command():
    args = build_parser().parse_args(["status"])
    assert args.command == "status"


def test_send_args():
    args = build_parser().parse_args(
        [
            "send",
            "--file",
            "private/message.txt",
            "--chat",
            "@example_chat",
            "--chat",
            "-1001111111111",
            "--log",
            "private/custom-log.jsonl",
            "--delay",
            "30",
            "--verify-after",
            "5",
            "--photo",
            "private/photo.jpeg",
        ]
    )
    assert args.command == "send"
    assert args.file == "private/message.txt"
    assert args.chat == ["@example_chat", "-1001111111111"]
    assert args.log == "private/custom-log.jsonl"
    assert args.no_log is False
    assert args.delay == 30.0
    assert args.verify_after == 5.0
    assert args.photo == ["private/photo.jpeg"]
    assert args.parse_mode == "html"
    assert args.topic is None


def test_send_photo_repeatable():
    args = build_parser().parse_args(
        [
            "send",
            "--file",
            "private/message.txt",
            "--chat",
            "@example_chat",
            "--photo",
            "private/photo-a.jpeg",
            "--photo",
            "private/photo-b.jpeg",
        ]
    )
    assert args.photo == ["private/photo-a.jpeg", "private/photo-b.jpeg"]


def test_send_topic_args():
    args = build_parser().parse_args(
        [
            "send",
            "--file",
            "private/message.txt",
            "--chat",
            "@example_forum",
            "--topic",
            "42",
        ]
    )
    assert args.topic == 42
    assert args.chat == ["@example_forum"]


def test_send_delay_default():
    args = build_parser().parse_args(
        ["send", "--file", "ad.txt", "--chat", "me"]
    )
    assert args.delay == 45.0
    assert args.verify_after == 3.0
    assert args.parse_mode == "html"


def test_send_parse_mode_none():
    args = build_parser().parse_args(
        ["send", "--file", "ad.txt", "--chat", "me", "--parse-mode", "none"]
    )
    assert args.parse_mode == "none"


def test_send_no_log():
    args = build_parser().parse_args(
        ["send", "--file", "ad.txt", "--chat", "me", "--no-log"]
    )
    assert args.no_log is True
    assert args.log is None


def test_send_requires_file_and_chat():
    with pytest.raises(SystemExit):
        build_parser().parse_args(["send", "--chat", "me"])
    with pytest.raises(SystemExit):
        build_parser().parse_args(["send", "--file", "ad.txt"])


def test_delete_args():
    args = build_parser().parse_args(
        [
            "delete",
            "--chat",
            "@example_chat",
            "--id",
            "42",
            "--id",
            "43",
            "--verify-after",
            "5",
        ]
    )
    assert args.command == "delete"
    assert args.chat == "@example_chat"
    assert args.ids == [42, 43]
    assert args.verify_after == 5.0


def test_delete_requires_chat_and_id():
    with pytest.raises(SystemExit):
        build_parser().parse_args(["delete", "--chat", "me"])
    with pytest.raises(SystemExit):
        build_parser().parse_args(["delete", "--id", "1"])


def test_join_args():
    args = build_parser().parse_args(
        [
            "join",
            "--chat",
            "@example_chat",
            "--chat",
            "https://t.me/+AbCdEf",
            "--delay",
            "10",
        ]
    )
    assert args.command == "join"
    assert args.chat == ["@example_chat", "https://t.me/+AbCdEf"]
    assert args.delay == 10.0


def test_join_delay_default():
    args = build_parser().parse_args(["join", "--chat", "@example_chat"])
    assert args.delay == 10.0


def test_folder_create_args():
    args = build_parser().parse_args(
        [
            "folder-create",
            "--title",
            "Market",
            "--chat",
            "example_chat",
            "--chat",
            "other_chat",
            "--emoticon",
            "📁",
        ]
    )
    assert args.command == "folder-create"
    assert args.title == "Market"
    assert args.chat == ["example_chat", "other_chat"]
    assert args.emoticon == "📁"


def test_folder_add_args():
    args = build_parser().parse_args(
        ["folder-add", "--folder", "Market", "--chat", "@example_chat"]
    )
    assert args.command == "folder-add"
    assert args.folder == "Market"
    assert args.chat == ["@example_chat"]


def test_archive_args():
    args = build_parser().parse_args(
        ["archive", "--chat", "example_chat", "--chat", "other_chat"]
    )
    assert args.command == "archive"
    assert args.chat == ["example_chat", "other_chat"]


def test_unarchive_requires_chat():
    with pytest.raises(SystemExit):
        build_parser().parse_args(["unarchive"])


def test_join_requires_chat():
    with pytest.raises(SystemExit):
        build_parser().parse_args(["join"])


def test_send_log_mutex():
    with pytest.raises(SystemExit):
        build_parser().parse_args(
            ["send", "--file", "ad.txt", "--chat", "me", "--log", "x", "--no-log"]
        )
