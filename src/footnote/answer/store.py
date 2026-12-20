import uuid

from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from footnote.answer.result import Answer
from footnote.db.models import QueryRecord


class QueryStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self.sessions = sessions

    async def save(self, collection_id: uuid.UUID, answer: Answer) -> None:
        completion = answer.completion
        statement = insert(QueryRecord).values(
            id=answer.id,
            collection_id=collection_id,
            question=answer.question,
            answer=answer.text,
            chunk_ids=[hit.chunk_id for hit in answer.sources],
            citations=answer.citations,
            dropped_citations=answer.dropped_citations,
            answerable=answer.answerable,
            grounded=answer.grounded,
            reranked=answer.reranked,
            chat_model=completion.model if completion else None,
            prompt_tokens=completion.prompt_tokens if completion else None,
            completion_tokens=completion.completion_tokens if completion else None,
            timings=answer.timings_ms,
        )
        async with self.sessions.begin() as session:
            await session.execute(statement)
