import os
import uuid
from collections.abc import AsyncIterator

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool
from sqlalchemy import text

from app.config import settings
from app.database import Base, get_db
from app.dependencies import get_current_user_id
from app.main import app


@pytest_asyncio.fixture
async def db_session() -> AsyncIterator[AsyncSession]:
    if os.getenv("SUPPORT_NOTIFICATION_POSTGRES_TEST") == "1":
        engine = create_async_engine(settings.database_url)
        try:
            async with engine.connect() as connection:
                transaction = await connection.begin()
                try:
                    schema = f"support_test_{uuid.uuid4().hex}"
                    await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
                    await connection.execute(text(f'SET LOCAL search_path TO "{schema}"'))
                    await connection.run_sync(Base.metadata.create_all)
                    async with AsyncSession(
                        bind=connection, expire_on_commit=False, join_transaction_mode="create_savepoint",
                    ) as session:
                        yield session
                finally:
                    await transaction.rollback()
        finally:
            await engine.dispose()
        return
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(
        engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
    async with factory() as session:
        yield session
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest_asyncio.fixture
async def notification_context(
    db_session: AsyncSession,
) -> AsyncIterator[dict[str, object]]:
    user_id = uuid.uuid4()

    async def override_get_db() -> AsyncIterator[AsyncSession]:
        yield db_session

    async def override_user_id() -> uuid.UUID:
        return user_id

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user_id] = override_user_id
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        yield {
            "client": client,
            "db_session": db_session,
            "session_factory": async_sessionmaker(
                bind=db_session.bind,
                class_=AsyncSession,
                expire_on_commit=False,
                join_transaction_mode="create_savepoint",
            ),
            "user_id": user_id,
        }
    app.dependency_overrides.clear()
