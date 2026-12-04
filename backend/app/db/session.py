from __future__ import annotations

from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.config import get_settings

_app_engine: AsyncEngine | None = None
_kb_engine: AsyncEngine | None = None
_app_sessionmaker: async_sessionmaker[AsyncSession] | None = None


def app_engine() -> AsyncEngine:
    global _app_engine, _app_sessionmaker
    if _app_engine is None:
        _app_engine = create_async_engine(get_settings().app_db_async_url, pool_pre_ping=True)
        _app_sessionmaker = async_sessionmaker(_app_engine, expire_on_commit=False)
    return _app_engine


def kb_engine() -> AsyncEngine:
    """Engine verso il DB della KB. Usato in sola lettura dall'app."""
    global _kb_engine
    if _kb_engine is None:
        _kb_engine = create_async_engine(get_settings().kb_db_async_url, pool_pre_ping=True)
    return _kb_engine


def session_factory() -> async_sessionmaker[AsyncSession]:
    app_engine()
    assert _app_sessionmaker is not None
    return _app_sessionmaker


async def get_session() -> AsyncIterator[AsyncSession]:
    async with session_factory()() as session:
        yield session


async def dispose_engines() -> None:
    global _app_engine, _kb_engine, _app_sessionmaker
    for engine in (_app_engine, _kb_engine):
        if engine is not None:
            await engine.dispose()
    _app_engine = _kb_engine = None
    _app_sessionmaker = None
