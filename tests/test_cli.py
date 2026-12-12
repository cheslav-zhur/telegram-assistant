import pytest

from tg_assistant.cli import build_parser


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
        ]
    )
    assert args.command == "send"
    assert args.file == "private/message.txt"
    assert args.chat == ["@example_chat", "-1001111111111"]
    assert args.log == "private/custom-log.jsonl"
    assert args.no_log is False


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


def test_send_log_mutex():
    with pytest.raises(SystemExit):
        build_parser().parse_args(
            ["send", "--file", "ad.txt", "--chat", "me", "--log", "x", "--no-log"]
        )
