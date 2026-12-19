from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from footnote.collections.keys import generate_key, hash_key
from footnote.db.models import Collection


class NameTaken(Exception):
    pass


class CollectionStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self.sessions = sessions

    async def create(self, name: str) -> tuple[Collection, str]:
        key = generate_key()
        row = Collection(name=name, key_hash=hash_key(key))
        try:
            async with self.sessions.begin() as session:
                session.add(row)
        except IntegrityError as error:
            raise NameTaken(name) from error
        return row, key

    async def find_by_key(self, key: str) -> Collection | None:
        async with self.sessions() as session:
            statement = select(Collection).where(Collection.key_hash == hash_key(key))
            return await session.scalar(statement)
