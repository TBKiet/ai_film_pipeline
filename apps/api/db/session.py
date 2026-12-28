"""Quản lý kết nối AsyncEngine & AsyncSession cho PostgreSQL 16 (và SQLite test)."""

from __future__ import annotations

from collections.abc import AsyncIterator

from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from apps.api.db.models import Base


def create_db_engine(database_url: str, *, echo: bool = False) -> AsyncEngine:
    """Khởi tạo AsyncEngine; tự bật PRAGMA foreign_keys=ON khi chạy trên SQLite test."""
    engine = create_async_engine(database_url, echo=echo, future=True)
    if database_url.startswith("sqlite"):
        @event.listens_for(engine.sync_engine, "connect")
        def _enable_sqlite_fk(dbapi_connection, _connection_record) -> None:  # type: ignore[no-untyped-def]
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def init_db_schema(engine: AsyncEngine) -> None:
    """Tạo toàn bộ bảng từ ORM metadata (dùng cho test nhanh hoặc bootstrap dev)."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def yield_session(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    async with session_factory() as session:
        yield session
