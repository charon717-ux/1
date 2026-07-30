from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings


class Database:
    def __init__(self, database_url: str) -> None:
        self.engine: AsyncEngine = create_async_engine(database_url, pool_pre_ping=True)
        self.session_factory = async_sessionmaker(
            self.engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )

    async def session(self) -> AsyncIterator[AsyncSession]:
        async with self.session_factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    async def dispose(self) -> None:
        await self.engine.dispose()


@lru_cache
def get_database() -> Database:
    return Database(get_settings().database_url)


async def get_db_session() -> AsyncIterator[AsyncSession]:
    async for session in get_database().session():
        yield session


def _sync_database_url() -> str:
    """Convert the (possibly async) configured URL to a synchronous one.

    The policy version provider resolves retrieval document_ids synchronously
    inside the async search endpoint, so it needs a sync SQLAlchemy session
    over the same database file/sever.
    """
    url = get_settings().database_url
    return url.replace("+aiosqlite", "").replace("+asyncpg", "")


@lru_cache
def get_sync_engine() -> Engine:
    return create_engine(_sync_database_url(), pool_pre_ping=True)


@contextmanager
def get_sync_session() -> Iterator[Session]:
    factory = sessionmaker(get_sync_engine(), expire_on_commit=False)
    with factory() as session:
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
