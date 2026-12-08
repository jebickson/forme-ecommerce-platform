import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
import pytest_asyncio
from sqlalchemy import select

from app.models import Product


@pytest_asyncio.fixture
async def tracked_product(db_session):
    product = Product(
        name="Inventory forecast lamp",
        sku=f"LAMP-{uuid.uuid4().hex[:8]}",
        price=Decimal("42.00"),
        stock_quantity=2,
    )
    db_session.add(product)
    await db_session.flush()
    return product


@pytest.mark.asyncio
async def test_admin_adjustment_requires_reason_and_is_idempotent(
    client, db_session, auth_headers, tracked_product
):
    path = f"/admin/inventory/{tracked_product.id}"
    adjustment = {"delta": 3, "reason": "Warehouse count correction", "request_id": str(uuid.uuid4())}

    assert (await client.post(f"{path}/adjust", json=adjustment)).status_code == 401
    assert (await client.post(f"{path}/adjust", headers=auth_headers,
                              json={**adjustment, "reason": "   "})).status_code == 422
    for _ in range(2):
        response = await client.post(f"{path}/adjust", headers=auth_headers, json=adjustment)
        assert response.status_code == 200, response.text

    conflict = await client.post(f"{path}/adjust", headers=auth_headers,
                                 json={**adjustment, "delta": 4})
    assert conflict.status_code == 409
    insufficient = await client.post(f"{path}/adjust", headers=auth_headers, json={
        **adjustment, "delta": -10, "request_id": str(uuid.uuid4()),
    })
    assert insufficient.status_code == 409
    await db_session.refresh(tracked_product)
    assert tracked_product.stock_quantity == 5

    await client.patch(f"{path}/threshold", headers=auth_headers, json={"low_stock_threshold": 5})
    result = await client.get("/admin/inventory", headers=auth_headers, params={
        "q": tracked_product.sku, "status": "low_stock", "sort": "name",
    })
    assert result.status_code == 200, result.text
    assert result.json()["items"][0]["stock_quantity"] == 5

    history = await client.get(f"{path}/movements", headers=auth_headers)
    assert history.status_code == 200
    adjustments = [item for item in history.json()["items"] if item["reason"] == adjustment["reason"]]
    assert len(adjustments) == 1

    exported = await client.get("/admin/inventory/export", headers=auth_headers,
                                params={"q": tracked_product.sku})
    assert exported.status_code == 200
    assert "text/csv" in exported.headers["content-type"]
    assert tracked_product.sku in exported.text


@pytest.mark.asyncio
async def test_sales_analytics_counts_committed_sales_only(client, auth_headers, tracked_product):
    internal = "/internal/inventory/reservations"
    service = {"X-Service-Token": "local-dev-internal-token"}
    for committed in (True, False):
        order = str(uuid.uuid4())
        response = await client.post(internal, headers=service, json={
            "reservation_id": order,
            "expires_at": (datetime.now(UTC) + timedelta(minutes=5)).isoformat(),
            "items": [{"product_id": str(tracked_product.id), "quantity": 1, "expected_price": "42.00"}],
        })
        assert response.status_code == 200, response.text
        if committed:
            assert (await client.post(f"{internal}/{order}/commit", headers=service)).status_code == 200

    inventory = await client.get("/admin/inventory", headers=auth_headers,
                                 params={"q": tracked_product.sku, "sort": "fast_selling", "days": 30})
    assert inventory.status_code == 200, inventory.text
    entry = inventory.json()["items"][0]
    assert entry["units_sold"] == 1
    assert entry["stock_quantity"] == 0
    assert entry["estimated_depletion_days"] == 0
