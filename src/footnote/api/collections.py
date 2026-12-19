import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from footnote.api.auth import CollectionDep, require_admin
from footnote.collections.store import CollectionStore, NameTaken
from footnote.problems import conflict

router = APIRouter(prefix="/collections")


class CollectionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=100)


class CollectionView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    created_at: datetime


class CreatedCollection(CollectionView):
    key: str


@router.post("", status_code=201, dependencies=[Depends(require_admin)])
async def create_collection(body: CollectionCreate, request: Request) -> CreatedCollection:
    store: CollectionStore = request.app.state.collections
    try:
        row, key = await store.create(body.name)
    except NameTaken:
        raise conflict("collection_exists", f"A collection named '{body.name}' exists.") from None
    return CreatedCollection(id=row.id, name=row.name, created_at=row.created_at, key=key)


@router.get("/me")
async def my_collection(collection: CollectionDep) -> CollectionView:
    return CollectionView.model_validate(collection)
