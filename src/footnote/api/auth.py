import hmac
from typing import Annotated

from fastapi import Depends, Request

from footnote.collections.store import CollectionStore
from footnote.config import Settings
from footnote.db.models import Collection
from footnote.problems import admin_api_disabled, invalid_api_key


def bearer_token(request: Request) -> str:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise invalid_api_key("Send the key as 'Authorization: Bearer <key>'.")
    return token.strip()


async def require_admin(request: Request) -> None:
    settings: Settings = request.app.state.settings
    if settings.admin_key is None:
        raise admin_api_disabled()
    expected = settings.admin_key.get_secret_value().encode()
    if not hmac.compare_digest(bearer_token(request).encode(), expected):
        raise invalid_api_key("Incorrect admin key.")


async def current_collection(request: Request) -> Collection:
    store: CollectionStore = request.app.state.collections
    collection = await store.find_by_key(bearer_token(request))
    if collection is None:
        raise invalid_api_key("Incorrect collection key.")
    return collection


CollectionDep = Annotated[Collection, Depends(current_collection)]
