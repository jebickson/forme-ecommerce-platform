import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime

import pytest
import pytest_asyncio
from app.database import Base, get_db
from app.dependencies import get_current_user_id
from app.main import app
from app.schemas import PaymentCompletedEvent
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool


@pytest_asyncio.fixture
async def db_session() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
    async with factory() as session:
        yield session

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest_asyncio.fixture
async def delivery_context(
    db_session: AsyncSession,
) -> AsyncIterator[dict]:
    user_id = uuid.uuid4()
    identity = {"user_id": user_id}

    async def override_get_db() -> AsyncIterator[AsyncSession]:
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user_id] = lambda: identity["user_id"]
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        yield {
            "client": client,
            "user_id": user_id,
            "identity": identity,
            "db_session": db_session,
        }
    app.dependency_overrides.clear()


@pytest.fixture
def payment_event(delivery_context: dict) -> PaymentCompletedEvent:
    return PaymentCompletedEvent(
        event_id=uuid.uuid4(),
        event_type="payment.completed.v1",
        order_id=uuid.uuid4(),
        user_id=delivery_context["user_id"],
        order_number="FORM-2026-001",
        payment_id="pay_test_confirmed",
        currency="INR",
        subtotal="1649.50",
        shipping_address={
            "recipient_name": "Asha Rao",
            "phone": "+91 98765 43210",
            "address_line1": "42 Example Street",
            "address_line2": None,
            "city": "Bengaluru",
            "state": "Karnataka",
            "postal_code": "560001",
            "country": "India",
        },
        paid_at=datetime.now(UTC),
    )
