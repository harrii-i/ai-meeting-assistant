"""Async SQLAlchemy engine and session management."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings


def _build_engine() -> AsyncEngine:
    settings = get_settings()
    if settings.is_test:
        # Tests run on short-lived event loops; pooled asyncpg connections are
        # bound to the loop that created them, so disable pooling there.
        return create_async_engine(settings.database_url, echo=settings.database_echo, poolclass=NullPool)
    return create_async_engine(
        settings.database_url,
        echo=settings.database_echo,
        pool_pre_ping=True,
        pool_size=10,
        max_overflow=20,
    )


engine: AsyncEngine = _build_engine()
SessionLocal = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)


async def get_db_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency: one session per request.

    Services own the unit of work and call ``commit()`` explicitly. Anything
    left uncommitted (e.g. after an exception) is rolled back here.
    """
    async with SessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


@asynccontextmanager
async def standalone_session() -> AsyncIterator[AsyncSession]:
    """A session on a private, unpooled engine, for code that runs its own event loop.

    Celery tasks are synchronous and call ``asyncio.run`` once per task, so every task gets a
    fresh event loop. The shared ``engine``'s pooled asyncpg connections are bound to the loop
    that created them and must not be reused across loops, hence a throwaway engine here.
    """
    settings = get_settings()
    task_engine = create_async_engine(settings.database_url, echo=settings.database_echo, poolclass=NullPool)
    try:
        async with async_sessionmaker(task_engine, expire_on_commit=False, autoflush=False)() as session:
            yield session
    finally:
        await task_engine.dispose()


async def check_database() -> None:
    """Raise if the database is unreachable."""
    async with engine.connect() as conn:
        await conn.execute(text("SELECT 1"))
