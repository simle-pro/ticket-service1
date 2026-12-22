"""Database engine and session factory."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.config import Settings


def make_engine(settings: Settings) -> AsyncEngine:
    return create_async_engine(
        settings.payment_database_url,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_pre_ping=True,
        pool_timeout=10,
    )


def make_log_engine(settings: Settings) -> AsyncEngine:
    """Small separate pool for log rows: a log write never waits behind business transactions."""
    return create_async_engine(
        settings.payment_database_url,
        pool_size=settings.log_db_pool_size,
        max_overflow=settings.log_db_max_overflow,
        pool_pre_ping=True,
        pool_timeout=3,
    )


def make_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def set_lock_timeout(session: AsyncSession, ms: int) -> None:
    """Never wait for a row lock forever: SET LOCAL lives only until the end of the transaction."""
    await session.execute(text(f"SET LOCAL lock_timeout = {int(ms)}"))
