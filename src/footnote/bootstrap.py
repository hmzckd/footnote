from pathlib import Path
from typing import Literal

import httpx2

from footnote.config import Settings

KEY_NAME = "footnote"
KEY_LIMITS = {"rpm_limit": 6000, "daily_token_limit": 20_000_000, "max_concurrent_streams": 16}

Outcome = Literal["kept", "created"]


class BootstrapError(Exception):
    pass


def needed_aliases(settings: Settings) -> list[str]:
    aliases = {settings.embedding_model, settings.chat_model}
    if settings.rerank_model:
        aliases.add(settings.rerank_model)
    return sorted(aliases)


def gateway_root(switchyard_url: str) -> str:
    return switchyard_url.rstrip("/").removesuffix("/v1")


def bearer(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"}


def check(response: httpx2.Response, action: str) -> None:
    if response.is_success:
        return
    raise BootstrapError(
        f"Switchyard refused to {action}: {response.status_code} {response.text[:300]}"
    )


def key_works(http: httpx2.Client, key: str, aliases: list[str]) -> bool:
    if not key:
        return False
    response = http.get("/v1/models", headers=bearer(key))
    if response.status_code == 401:
        return False
    check(response, "list the models of the saved key")
    allowed = {card["id"] for card in response.json()["data"]}
    return set(aliases) <= allowed


def create_key(http: httpx2.Client, admin_key: str, aliases: list[str]) -> str:
    body = {"name": KEY_NAME, "allowed_aliases": aliases, **KEY_LIMITS}
    response = http.post("/admin/keys", headers=bearer(admin_key), json=body)
    check(response, "create a key")
    return str(response.json()["key"])


def save_key(path: Path, key: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.tmp")
    temporary.unlink(missing_ok=True)
    temporary.touch(mode=0o600)
    temporary.write_text(f"{key}\n")
    temporary.replace(path)


def ensure_key(
    settings: Settings, admin_key: str, transport: httpx2.BaseTransport | None = None
) -> Outcome:
    path = settings.switchyard_key_file
    if path is None:
        raise BootstrapError("set FOOTNOTE_SWITCHYARD_KEY_FILE to the file the key goes to")
    aliases = needed_aliases(settings)
    with httpx2.Client(
        base_url=gateway_root(settings.switchyard_url),
        transport=transport,
        timeout=settings.model_timeout_seconds,
    ) as http:
        saved = path.read_text().strip() if path.exists() else ""
        if key_works(http, saved, aliases):
            return "kept"
        if not admin_key:
            raise BootstrapError("set SWITCHYARD_ADMIN_KEY so a Switchyard key can be made")
        save_key(path, create_key(http, admin_key, aliases))
        return "created"
