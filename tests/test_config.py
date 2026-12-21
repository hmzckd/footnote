from datetime import timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from footnote.config import KeyFileMissing, Settings
from footnote.retrieval.hybrid import Candidates


def test_defaults_match_the_documented_local_setup() -> None:
    settings = Settings(_env_file=None)

    assert settings.host == "127.0.0.1"
    assert settings.port == 8710
    assert settings.log_level == "info"
    assert settings.database_url == (
        "postgresql+psycopg://footnote:footnote@127.0.0.1:5460/footnote"
    )


def test_environment_variables_override_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FOOTNOTE_PORT", "9010")
    monkeypatch.setenv("FOOTNOTE_LOG_LEVEL", "debug")

    settings = Settings(_env_file=None)

    assert settings.port == 9010
    assert settings.log_level == "debug"


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("FOOTNOTE_PORT", "eighty"),
        ("FOOTNOTE_PORT", "70000"),
        ("FOOTNOTE_LOG_LEVEL", "verbose"),
        ("FOOTNOTE_CHUNKER", "smart"),
        ("FOOTNOTE_CHUNK_OVERLAP_TOKENS", "400"),
        ("FOOTNOTE_CHUNK_TARGET_TOKENS", "600"),
        ("FOOTNOTE_RETRY_DELAYS_SECONDS", "[10, 0]"),
        ("FOOTNOTE_RERANK_CANDIDATES", "0"),
        ("FOOTNOTE_MIN_RERANK_SCORE", "1.5"),
        ("FOOTNOTE_MAX_VECTOR_DISTANCE", "-0.1"),
    ],
)
def test_invalid_values_stop_the_app_from_starting(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_the_admin_key_is_optional_but_long_when_given(monkeypatch: pytest.MonkeyPatch) -> None:
    assert Settings(_env_file=None).admin_key is None

    monkeypatch.setenv("FOOTNOTE_ADMIN_KEY", "short")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_chunking_defaults_follow_the_spec() -> None:
    options = Settings(_env_file=None).chunking()

    assert (options.method, options.target_tokens, options.max_tokens, options.overlap_tokens) == (
        "structured",
        400,
        512,
        60,
    )


def test_retry_delays_come_from_a_json_list(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FOOTNOTE_RETRY_DELAYS_SECONDS", "[1, 2.5]")

    retries = Settings(_env_file=None).retries()

    assert retries.delays == (timedelta(seconds=1), timedelta(seconds=2.5))
    assert retries.max_attempts == 3


def test_the_default_retries_wait_ten_seconds_a_minute_and_five_minutes() -> None:
    retries = Settings(_env_file=None).retries()

    assert retries.delays == (timedelta(seconds=10), timedelta(minutes=1), timedelta(minutes=5))


def test_search_defaults_follow_the_spec() -> None:
    options = Settings(_env_file=None).search()

    assert options.candidates == Candidates(vector=40, text=40, rrf_k=60)
    assert options.rerank_candidates == 30
    assert options.threshold.min_rerank_score == 0.2
    assert options.threshold.max_vector_distance == 0.55


def test_the_question_is_embedded_without_an_instruction_by_default() -> None:
    assert Settings(_env_file=None).query_instruction == ""


def test_the_rules_are_repeated_after_the_sources_unless_turned_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert Settings(_env_file=None).answering().repeat_rules is True

    monkeypatch.setenv("FOOTNOTE_ANSWER_REPEAT_RULES", "false")

    assert Settings(_env_file=None).answering().repeat_rules is False


def test_the_worker_serves_metrics_on_8711_unless_turned_off() -> None:
    assert Settings(_env_file=None).worker_metrics_port == 8711
    assert Settings(_env_file=None, worker_metrics_port=0).worker_metrics_port == 0


def test_the_switchyard_key_is_the_variable_without_a_key_file(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FOOTNOTE_SWITCHYARD_KEY", "sk-sy-direct")

    assert Settings(_env_file=None).switchyard_api_key() == "sk-sy-direct"


def test_the_switchyard_key_can_come_from_a_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    key_file = tmp_path / "switchyard-key"
    key_file.write_text("sk-sy-from-file\n")
    monkeypatch.setenv("FOOTNOTE_SWITCHYARD_KEY_FILE", str(key_file))

    assert Settings(_env_file=None).switchyard_api_key() == "sk-sy-from-file"


def test_a_missing_key_file_is_named_when_the_key_is_needed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    key_file = tmp_path / "not-written-yet"
    monkeypatch.setenv("FOOTNOTE_SWITCHYARD_KEY_FILE", str(key_file))
    settings = Settings(_env_file=None)

    with pytest.raises(KeyFileMissing, match="not-written-yet"):
        settings.switchyard_api_key()


def test_a_key_and_a_key_file_together_stop_the_app_from_starting(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("FOOTNOTE_SWITCHYARD_KEY", "sk-sy-direct")
    monkeypatch.setenv("FOOTNOTE_SWITCHYARD_KEY_FILE", str(tmp_path / "switchyard-key"))

    with pytest.raises(ValidationError, match="not both"):
        Settings(_env_file=None)


def test_an_empty_admin_key_means_no_admin_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FOOTNOTE_ADMIN_KEY", "")

    assert Settings(_env_file=None).admin_key is None
