from pathlib import Path

import pytest

from footnote.__main__ import main, parse_args


@pytest.mark.parametrize("command", ["api", "worker", "reindex"])
def test_api_worker_and_reindex_are_commands(command: str) -> None:
    assert parse_args([command]).command == command


def test_reindex_can_be_limited_to_failed_documents() -> None:
    assert parse_args(["reindex"]).failed is False
    assert parse_args(["reindex", "--failed"]).failed is True


@pytest.mark.parametrize("argv", [[], ["serve"]])
def test_a_missing_or_unknown_command_stops_with_usage(argv: list[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        parse_args(argv)

    assert stopped.value.code == 2


def test_read_takes_a_file_path() -> None:
    args = parse_args(["read", "paper.pdf"])

    assert args.command == "read"
    assert args.path.name == "paper.pdf"


def test_chunk_takes_a_file_and_an_optional_method() -> None:
    assert parse_args(["chunk", "notes.md"]).method is None
    assert parse_args(["chunk", "notes.md", "--method", "fixed"]).method == "fixed"


def test_chunk_refuses_an_unknown_method() -> None:
    with pytest.raises(SystemExit):
        parse_args(["chunk", "notes.md", "--method", "smart"])


def test_chunk_prints_each_chunk_with_its_heading_path(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    notes = tmp_path / "notes.md"
    notes.write_text("# Locking\n\nOrders are locked.\n\n## Retry\n\nThree times.\n")

    with pytest.raises(SystemExit) as stopped:
        main(["chunk", str(notes)])

    output = capsys.readouterr().out
    assert stopped.value.code == 0
    assert "----- chunk 0 | ~10 tokens | Locking -----" in output
    assert "Locking > Retry" in output
    assert "===== 2 chunks (structured)" in output


def test_a_file_that_cannot_be_read_exits_with_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    report = tmp_path / "report.docx"
    report.write_bytes(b"PK")

    with pytest.raises(SystemExit) as stopped:
        main(["read", str(report)])

    assert stopped.value.code == 1
    assert "UnsupportedType" in capsys.readouterr().err


def test_the_worker_needs_a_switchyard_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FOOTNOTE_SWITCHYARD_KEY", "")

    with pytest.raises(SystemExit, match="FOOTNOTE_SWITCHYARD_KEY"):
        main(["worker"])


def test_the_worker_names_a_missing_key_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("FOOTNOTE_SWITCHYARD_KEY", "")
    monkeypatch.setenv("FOOTNOTE_SWITCHYARD_KEY_FILE", str(tmp_path / "switchyard-key"))

    with pytest.raises(SystemExit, match="switchyard-key"):
        main(["worker"])


def test_switchyard_key_is_a_command() -> None:
    assert parse_args(["switchyard-key"]).command == "switchyard-key"


def test_switchyard_key_says_what_it_needs(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("SWITCHYARD_ADMIN_KEY", raising=False)
    monkeypatch.setenv("FOOTNOTE_SWITCHYARD_URL", "http://127.0.0.1:1/v1")
    monkeypatch.setenv("FOOTNOTE_SWITCHYARD_KEY_FILE", str(tmp_path / "switchyard-key"))

    with pytest.raises(SystemExit, match="SWITCHYARD_ADMIN_KEY"):
        main(["switchyard-key"])
