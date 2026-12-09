"""Run with INVENTORY_TEST_DATABASE_URL pointing to an isolated PostgreSQL database."""

import asyncio
import os
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
import pytest_asyncio
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.schema import CreateSchema, DropSchema

from app.database import Base
from app.models import InventoryReservation, Product
from app.schemas import InventoryReservationRequest
from app.services import inventory
from app.services.inventory import InventoryService


@pytest_asyncio.fixture
async def pg_sessions():
    url = os.getenv("INVENTORY_TEST_DATABASE_URL")
    if not url:
        pytest.skip("set INVENTORY_TEST_DATABASE_URL to run PostgreSQL locking tests")

    schema = f"inventory_test_{uuid.uuid4().hex}"
    bootstrap = create_async_engine(url)
    assert bootstrap.dialect.name == "postgresql"
    async with bootstrap.begin() as connection:
        await connection.execute(CreateSchema(schema))
    engine = create_async_engine(
        url, connect_args={"server_settings": {"search_path": schema}}
    )
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()
        async with bootstrap.begin() as connection:
            await connection.execute(DropSchema(schema, cascade=True))
        await bootstrap.dispose()


async def seed(sessions):
    async with sessions.begin() as session:
        product = Product(name="Concurrency lamp", sku=uuid.uuid4().hex,
                          price=Decimal("42.00"), stock_quantity=4)
        session.add(product)
        await session.flush()
        return product.id


def reservation(product_id, reservation_id, quantity=3, *, expiry=None):
    return InventoryReservationRequest.model_validate({
        "reservation_id": reservation_id,
        "expires_at": expiry or datetime.now(UTC) + timedelta(minutes=5),
        "items": [{"product_id": product_id, "quantity": quantity, "expected_price": "42.00"}],
    })


@pytest.mark.asyncio
@pytest.mark.parametrize("same_id", [False, True])
async def test_concurrent_reservations_do_not_oversell_or_double_deduct(pg_sessions, same_id):
    product_id = await seed(pg_sessions)
    first_id = uuid.uuid4()
    second_id = first_id if same_id else uuid.uuid4()
    expires = datetime.now(UTC) + timedelta(minutes=5)
    gate = asyncio.Event()

    async def reserve(reservation_id):
        await gate.wait()
        try:
            async with pg_sessions.begin() as session:
                await InventoryService(session).reserve(
                    reservation(product_id, reservation_id, expiry=expires)
                )
            return 200
        except HTTPException as error:
            return error.status_code

    tasks = [asyncio.create_task(reserve(order_id)) for order_id in (first_id, second_id)]
    gate.set()
    assert sorted(await asyncio.wait_for(asyncio.gather(*tasks), timeout=15)) == (
        [200, 200] if same_id else [200, 409]
    )
    async with pg_sessions() as session:
        product = await session.get(Product, product_id)
        reservations = (await session.scalars(select(InventoryReservation))).all()
        assert product.stock_quantity == 1
        assert len(reservations) == 1


@pytest.mark.asyncio
async def test_expiry_workers_restore_stock_once_and_reject_late_capture(pg_sessions, monkeypatch):
    product_id, reservation_id = await seed(pg_sessions), uuid.uuid4()
    async with pg_sessions.begin() as session:
        await InventoryService(session).reserve(reservation(product_id, reservation_id))
        row = await session.scalar(select(InventoryReservation).where(
            InventoryReservation.reservation_id == reservation_id
        ))
        row.expires_at = datetime.now(UTC) - timedelta(seconds=1)

    with pytest.raises(HTTPException) as rejected:
        async with pg_sessions.begin() as session:
            await InventoryService(session).commit(reservation_id)
    assert rejected.value.status_code == 409

    monkeypatch.setattr(inventory, "AsyncSessionLocal", pg_sessions)
    releases = await asyncio.wait_for(asyncio.gather(
        inventory.expire_due_reservations(), inventory.expire_due_reservations()
    ), timeout=15)
    assert sorted(releases) == [0, 1]
    async with pg_sessions() as session:
        assert (await session.get(Product, product_id)).stock_quantity == 4
        row = await session.scalar(select(InventoryReservation).where(
            InventoryReservation.reservation_id == reservation_id
        ))
        assert row.status == "expired"
