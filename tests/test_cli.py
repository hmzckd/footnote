import pytest

from footnote.__main__ import parse_args


def test_api_is_a_command() -> None:
    assert parse_args(["api"]).command == "api"


@pytest.mark.parametrize("argv", [[], ["serve"]])
def test_a_missing_or_unknown_command_stops_with_usage(argv: list[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        parse_args(argv)

    assert stopped.value.code == 2


def test_read_takes_a_file_path() -> None:
    args = parse_args(["read", "paper.pdf"])

    assert args.command == "read"
    assert args.path.name == "paper.pdf"
