import uuid
from datetime import UTC, datetime, timedelta

import pytest
from app.config import settings
from app.models import Order, OrderItem, ShippingAddress


@pytest.mark.asyncio
async def test_internal_recommendation_signals_require_service_token_and_use_paid_orders(test_context, monkeypatch):
    client = test_context["client"]
    db = test_context["db_session"]
    monkeypatch.setattr(settings, "internal_service_token", "recommendation-service-test-token")
    owner, other = uuid.uuid4(), uuid.uuid4()
    source, co_item, unpaid_item = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    now = datetime.now(UTC)

    address = ShippingAddress(
        user_id=owner, recipient_name="Test Buyer", phone="+91 9000000000",
        address_line1="1 Test Road", city="Bengaluru", state="Karnataka", postal_code="560001",
    )
    db.add(address)
    await db.flush()
    for user_id, status, products in [
        (owner, "paid", [(source, "Source"), (co_item, "Often paired")]),
        (owner, "paid", [(source, "Source"), (co_item, "Often paired")]),
        (other, "paid", [(source, "Source"), (co_item, "Often paired")]),
        (owner, "pending_payment", [(source, "Source"), (unpaid_item, "Unpaid item")]),
    ]:
        order = Order(
            user_id=user_id, address_id=address.id, order_number=f"REC-{uuid.uuid4().hex[:10]}",
            idempotency_key=str(uuid.uuid4()), status=status, subtotal=100,
            shipping_address={"recipient_name": "Test Buyer"}, reservation_expires_at=now + timedelta(minutes=10),
            created_at=now,
        )
        order.items = [
            OrderItem(product_id=product_id, product_name=name, sku=f"SKU-{uuid.uuid4().hex[:8]}", unit_price=50, quantity=1, line_subtotal=50)
            for product_id, name in products
        ]
        db.add(order)
    await db.commit()

    path = f"/internal/recommendations/product/{source}/frequently-bought-together"
    assert (await client.get(path)).status_code == 401
    headers = {"X-Service-Token": "recommendation-service-test-token"}
    together = await client.get(path, headers=headers)
    assert together.status_code == 200
    assert together.json()["items"] == [{"product_id": str(co_item), "orders": 3}]

    purchases = await client.get(f"/internal/recommendations/customer/{owner}", headers=headers)
    assert purchases.status_code == 200
    assert str(unpaid_item) not in purchases.json()["product_ids"]
    assert str(co_item) in purchases.json()["product_ids"]

    after_click = await client.post("/internal/recommendations/conversions", headers=headers, json={
        "pairs": [{"user_id": str(owner), "product_id": str(source), "clicked_at": (now - timedelta(minutes=1)).isoformat()}]
    })
    before_click = await client.post("/internal/recommendations/conversions", headers=headers, json={
        "pairs": [{"user_id": str(owner), "product_id": str(source), "clicked_at": (now + timedelta(minutes=1)).isoformat()}]
    })
    assert after_click.json()["conversions"] == 1
    assert before_click.json()["conversions"] == 0
