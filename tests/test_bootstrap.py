import json
import stat
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from httpx2 import MockTransport, Request, Response

from footnote.bootstrap import BootstrapError, ensure_key, gateway_root, needed_aliases
from footnote.config import Settings

ADMIN_KEY = "admin-key-0123456789"
ALIASES = {"embed", "rerank", "chat-smart", "chat-fast"}


@dataclass
class FakeSwitchyard:
    keys: dict[str, list[str]] = field(default_factory=dict)
    created: list[dict[str, Any]] = field(default_factory=list)

    def handle(self, request: Request) -> Response:
        key = request.headers.get("authorization", "").removeprefix("Bearer ")
        if request.method == "POST" and request.url.path == "/admin/keys":
            return self.create(key, json.loads(request.content))
        if request.method == "GET" and request.url.path == "/v1/models":
            return self.models(key)
        return Response(404)

    def create(self, admin_key: str, body: dict[str, Any]) -> Response:
        if admin_key != ADMIN_KEY:
            return Response(401, json={"error": {"message": "admin key required"}})
        if not set(body["allowed_aliases"]) <= ALIASES:
            return Response(400, json={"error": {"message": "unknown alias"}})
        self.created.append(body)
        key = f"sk-sy-{len(self.created)}"
        self.keys[key] = body["allowed_aliases"]
        return Response(201, json={"id": str(len(self.created)), "key": key})

    def models(self, key: str) -> Response:
        aliases = self.keys.get(key)
        if aliases is None:
            return Response(401, json={"error": {"message": "invalid key"}})
        return Response(200, json={"data": [{"id": alias} for alias in aliases]})


@pytest.fixture
def switchyard() -> FakeSwitchyard:
    return FakeSwitchyard()


@pytest.fixture
def key_file(tmp_path: Path) -> Path:
    return tmp_path / "keys" / "switchyard-key"


def settings_for(key_file: Path | None, **values: Any) -> Settings:
    return Settings(
        _env_file=None,
        switchyard_url="http://switchyard:8700/v1",
        switchyard_key_file=key_file,
        **values,
    )


def bootstrap(switchyard: FakeSwitchyard, settings: Settings, admin_key: str = ADMIN_KEY) -> str:
    return ensure_key(settings, admin_key, MockTransport(switchyard.handle))


def test_a_new_key_is_created_and_written_when_there_is_no_file(
    switchyard: FakeSwitchyard, key_file: Path
) -> None:
    outcome = bootstrap(switchyard, settings_for(key_file))

    assert outcome == "created"
    assert key_file.read_text() == "sk-sy-1\n"
    assert stat.S_IMODE(key_file.stat().st_mode) == 0o600
    assert switchyard.created[0]["name"] == "footnote"
    assert switchyard.created[0]["allowed_aliases"] == ["chat-smart", "embed", "rerank"]
    assert switchyard.created[0]["rpm_limit"] == 6000


def test_a_saved_key_that_still_works_is_kept(switchyard: FakeSwitchyard, key_file: Path) -> None:
    settings = settings_for(key_file)
    bootstrap(switchyard, settings)

    outcome = bootstrap(switchyard, settings)

    assert outcome == "kept"
    assert len(switchyard.created) == 1
    assert key_file.read_text() == "sk-sy-1\n"


def test_a_key_switchyard_no_longer_knows_is_replaced(
    switchyard: FakeSwitchyard, key_file: Path
) -> None:
    key_file.parent.mkdir()
    key_file.write_text("sk-sy-from-an-old-database\n")

    outcome = bootstrap(switchyard, settings_for(key_file))

    assert outcome == "created"
    assert key_file.read_text() == "sk-sy-1\n"


def test_a_key_that_lacks_an_alias_footnote_needs_is_replaced(
    switchyard: FakeSwitchyard, key_file: Path
) -> None:
    switchyard.keys["sk-sy-embed-only"] = ["embed"]
    key_file.parent.mkdir()
    key_file.write_text("sk-sy-embed-only\n")

    outcome = bootstrap(switchyard, settings_for(key_file))

    assert outcome == "created"
    assert key_file.read_text() == "sk-sy-1\n"


def test_without_reranking_the_key_does_not_ask_for_the_rerank_alias(
    switchyard: FakeSwitchyard, key_file: Path
) -> None:
    bootstrap(switchyard, settings_for(key_file, rerank_model=""))

    assert switchyard.created[0]["allowed_aliases"] == ["chat-smart", "embed"]


def test_without_an_admin_key_no_key_is_made(switchyard: FakeSwitchyard, key_file: Path) -> None:
    with pytest.raises(BootstrapError, match="SWITCHYARD_ADMIN_KEY"):
        bootstrap(switchyard, settings_for(key_file), admin_key="")

    assert not key_file.exists()


def test_a_refusal_from_switchyard_is_reported_with_its_status(
    switchyard: FakeSwitchyard, key_file: Path
) -> None:
    with pytest.raises(BootstrapError, match="401"):
        bootstrap(switchyard, settings_for(key_file), admin_key="wrong-admin-key-0000")

    assert not key_file.exists()


def test_the_key_needs_a_file_to_go_to(switchyard: FakeSwitchyard) -> None:
    with pytest.raises(BootstrapError, match="FOOTNOTE_SWITCHYARD_KEY_FILE"):
        bootstrap(switchyard, settings_for(None))


@pytest.mark.parametrize(
    "url",
    ["http://switchyard:8700/v1", "http://switchyard:8700/v1/", "http://switchyard:8700"],
)
def test_the_admin_api_sits_at_the_root_of_the_gateway(url: str) -> None:
    assert gateway_root(url) == "http://switchyard:8700"


def test_the_aliases_follow_the_model_settings() -> None:
    settings = settings_for(None, chat_model="chat-big", embedding_model="embed")

    assert needed_aliases(settings) == ["chat-big", "embed", "rerank"]
