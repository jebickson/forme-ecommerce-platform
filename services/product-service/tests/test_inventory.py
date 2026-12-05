import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
import pytest_asyncio
from app.models import Product


@pytest_asyncio.fixture
async def inventory_product(db_session):
    product = Product(
        name="Reservation test lamp",
        description="A test product.",
        sku=f"INV-{uuid.uuid4().hex[:8]}",
        price=Decimal("125.50"),
        stock_quantity=4,
        image_urls=[],
    )
    db_session.add(product)
    await db_session.flush()
    return product


def reservation_payload(product_id: uuid.UUID, reservation_id: uuid.UUID) -> dict:
    return {
        "reservation_id": str(reservation_id),
        "expires_at": (datetime.now(UTC) + timedelta(minutes=10)).isoformat(),
        "items": [
            {
                "product_id": str(product_id),
                "quantity": 2,
                "expected_price": "125.50",
            }
        ],
    }


@pytest.mark.asyncio
async def test_reservation_is_idempotent_and_release_restores_stock(
    client,
    db_session,
    inventory_product,
):
    reservation_id = uuid.uuid4()
    payload = reservation_payload(inventory_product.id, reservation_id)
    headers = {"X-Service-Token": "local-dev-internal-token"}

    reserved = await client.post(
        "/internal/inventory/reservations",
        json=payload,
        headers=headers,
    )
    retry = await client.post(
        "/internal/inventory/reservations",
        json=payload,
        headers=headers,
    )

    assert reserved.status_code == retry.status_code == 200
    assert reserved.json()["status"] == "reserved"
    await db_session.refresh(inventory_product)
    assert inventory_product.stock_quantity == 2

    path = f"/internal/inventory/reservations/{reservation_id}/release"
    released = await client.post(path, json={"reason": "cancelled"}, headers=headers)
    repeated = await client.post(path, json={"reason": "cancelled"}, headers=headers)

    assert released.status_code == repeated.status_code == 200
    await db_session.refresh(inventory_product)
    assert inventory_product.stock_quantity == 4


@pytest.mark.asyncio
async def test_reservation_validates_price_and_stock_without_partial_updates(
    client,
    db_session,
    inventory_product,
):
    insufficient = reservation_payload(inventory_product.id, uuid.uuid4())
    insufficient["items"][0]["quantity"] = 5
    response = await client.post(
        "/internal/inventory/reservations",
        json=insufficient,
        headers={"X-Service-Token": "local-dev-internal-token"},
    )

    assert response.status_code == 409
    await db_session.refresh(inventory_product)
    assert inventory_product.stock_quantity == 4


@pytest.mark.asyncio
async def test_internal_inventory_requires_service_token(client):
    response = await client.post(
        "/internal/inventory/reservations",
        json={
            "reservation_id": str(uuid.uuid4()),
            "expires_at": (datetime.now(UTC) + timedelta(minutes=10)).isoformat(),
            "items": [
                {
                    "product_id": str(uuid.uuid4()),
                    "quantity": 1,
                    "expected_price": "1.00",
                }
            ],
        },
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_commit_inventory_is_idempotent_and_cannot_be_released(
    client,
    db_session,
    inventory_product,
):
    reservation_id = uuid.uuid4()
    headers = {"X-Service-Token": "local-dev-internal-token"}
    reserved = await client.post(
        "/internal/inventory/reservations",
        json=reservation_payload(inventory_product.id, reservation_id),
        headers=headers,
    )
    assert reserved.status_code == 200

    path = f"/internal/inventory/reservations/{reservation_id}/commit"
    committed = await client.post(path, headers=headers)
    repeated = await client.post(path, headers=headers)
    released = await client.post(
        f"/internal/inventory/reservations/{reservation_id}/release",
        json={"reason": "cancelled"},
        headers=headers,
    )

    assert committed.status_code == repeated.status_code == 200
    assert committed.json()["status"] == "committed"
    assert released.json()["status"] == "committed"
    await db_session.refresh(inventory_product)
    assert inventory_product.stock_quantity == 2
