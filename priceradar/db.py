"""Async SQLAlchemy engine/session setup for SQLite in WAL mode."""

from collections.abc import AsyncIterator
from typing import Any

from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from priceradar.config import get_settings


class Base(DeclarativeBase):
    pass


def _set_sqlite_pragmas(dbapi_conn: Any, _record: Any) -> None:
    cursor = dbapi_conn.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")     # concurrent readers during writes
    cursor.execute("PRAGMA synchronous=NORMAL")   # safe with WAL, much faster than FULL
    cursor.execute("PRAGMA foreign_keys=ON")      # SQLite has FKs off by default
    cursor.execute("PRAGMA busy_timeout=5000")    # wait up to 5s on a locked DB
    cursor.close()


def build_engine(url: str | None = None, *, echo: bool = False) -> AsyncEngine:
    url = url or get_settings().database_url
    engine = create_async_engine(url, echo=echo)
    if engine.dialect.name == "sqlite":
        event.listen(engine.sync_engine, "connect", _set_sqlite_pragmas)
    return engine


def build_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


engine: AsyncEngine = build_engine()
SessionLocal: async_sessionmaker[AsyncSession] = build_sessionmaker(engine)


async def init_db(target: AsyncEngine | None = None) -> None:
    """Create all tables. Importing models registers them on Base.metadata."""
    from priceradar import models  # noqa: F401

    async with (target or engine).begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency yielding a session per request."""
    async with SessionLocal() as session:
        yield session