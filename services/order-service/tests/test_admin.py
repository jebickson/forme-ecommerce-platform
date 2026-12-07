from datetime import UTC, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from app.config import settings
from app.models import Order, OrderItem, ShippingAddress


@pytest.mark.asyncio
async def test_order_admin_routes_reject_customers_and_report_metrics(
    test_context,
    monkeypatch,
):
    client = test_context["client"]
    monkeypatch.setattr(settings, "admin_user_ids", "")
    forbidden = await client.get("/admin/orders")
    assert forbidden.status_code == 403

    monkeypatch.setattr(settings, "admin_user_ids", str(test_context["user_id"]))
    page = await client.get("/admin/orders?limit=5")
    metrics = await client.get("/admin/orders/metrics")

    assert page.status_code == 200
    assert page.json()["items"] == []
    assert metrics.status_code == 200
    assert metrics.json()["total_orders"] == 0


@pytest.mark.asyncio
async def test_order_admin_lists_filtered_orders_and_metrics(test_context, monkeypatch):
    user_id = test_context["user_id"]
    address_id = __import__("uuid").uuid4()
    order_id = __import__("uuid").uuid4()
    session = test_context["db_session"]
    session.add(
        ShippingAddress(
            id=address_id,
            user_id=user_id,
            recipient_name="Asha Rao",
            phone="+91 98765 43210",
            address_line1="42 Example Street",
            city="Bengaluru",
            state="Karnataka",
            postal_code="560001",
            country="India",
            is_default=True,
        )
    )
    session.add(
        Order(
            id=order_id,
            user_id=user_id,
            address_id=address_id,
            order_number="FORM-ADMIN-001",
            idempotency_key="admin-order-test-001",
            status="pending_payment",
            currency="INR",
            subtotal=Decimal("251.00"),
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
            reservation_expires_at=datetime.now(UTC) + timedelta(minutes=10),
            items=[
                OrderItem(
                    product_id=test_context["product_id"],
                    product_name="Stoneware table lamp",
                    sku="LAMP-001",
                    unit_price=Decimal("125.50"),
                    quantity=2,
                    line_subtotal=Decimal("251.00"),
                )
            ],
        )
    )
    await session.commit()

    monkeypatch.setattr(settings, "admin_user_ids", str(user_id))
    response = await test_context["client"].get(
        "/admin/orders?status=pending_payment&offset=0&limit=1"
    )
    metrics = await test_context["client"].get("/admin/orders/metrics")

    assert response.status_code == 200
    result = response.json()
    assert result["total"] == 1
    assert result["limit"] == 1
    assert result["items"][0]["id"] == str(order_id)
    assert result["items"][0]["items"][0]["product_name"] == "Stoneware table lamp"
    assert result["items"][0]["user_id"] == str(user_id)
    assert metrics.json()["total_orders"] == 1
    assert metrics.json()["pending_orders"] == 1


@pytest.mark.asyncio
async def test_order_analytics_uses_paid_snapshots_and_local_date_window(test_context, monkeypatch):
    user_id = test_context["user_id"]
    address_id = __import__("uuid").uuid4()
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
    session = test_context["db_session"]
    session.add(ShippingAddress(
        id=address_id, user_id=user_id, recipient_name="Asha Rao", phone="+91 98765 43210",
        address_line1="42 Example Street", city="Bengaluru", state="Karnataka",
        postal_code="560001", country="India", is_default=True,
    ))
    for index in range(2):
        session.add(Order(
            user_id=user_id, address_id=address_id, order_number=f"FORM-ANALYTICS-{index}",
            idempotency_key=f"analytics-order-test-{index}", status="paid", currency="INR",
            subtotal=Decimal("90.00"), discount_amount=Decimal("10.00"), coupon_code="SAVE10",
            shipping_address={"recipient_name": "Asha Rao", "phone": "x", "address_line1": "x", "address_line2": None,
                              "city": "Bengaluru", "state": "Karnataka", "postal_code": "560001", "country": "India"},
            reservation_expires_at=datetime.now(UTC) + timedelta(minutes=10),
            items=[OrderItem(product_id=test_context["product_id"], product_name="Lamp", sku="LAMP-001",
                             unit_price=Decimal("50.00"), quantity=2, line_subtotal=Decimal("100.00"))],
        ))
    await session.commit()
    monkeypatch.setattr(settings, "admin_user_ids", str(user_id))

    response = await test_context["client"].get(f"/admin/orders/analytics?start_date={today}&end_date={today}")

    assert response.status_code == 200
    payload = response.json()
    assert payload["current"]["paid_orders"] == 2
    assert payload["current"]["gross_items"] == 200
    assert payload["current"]["discounts"] == 20
    assert payload["current"]["repeat_customers"] == 1
    assert payload["current"]["returning_customers"] == 0
    assert payload["coupons"] == [{"code": "SAVE10", "redemptions": 2, "discount": 20}]
    invalid = await test_context["client"].get(
        f"/admin/orders/analytics?start_date={today}&end_date=2030-01-01"
    )
    assert invalid.status_code == 422


@pytest.mark.asyncio
async def test_analytics_exports_are_admin_protected_and_render_all_formats(test_context, monkeypatch):
    user_id = test_context["user_id"]
    report = {
        "orders": {"start_date": "2026-12-01", "end_date": "2026-12-07", "current": {"gross_items": 120, "paid_orders": 1, "discounts": 5, "repeat_customers": 0}, "top_products": [{"name": "Lamp", "quantity": 1, "sales": 120}]},
        "payments": {"start_date": "2026-12-01", "end_date": "2026-12-07", "captured_revenue_paise": 11500, "completed_refunds_paise": 0, "net_revenue_paise": 11500},
    }
    client = test_context["client"]
    monkeypatch.setattr(settings, "admin_user_ids", "")
    forbidden = await client.post("/admin/analytics/export?format=csv", json=report)
    assert forbidden.status_code == 403

    monkeypatch.setattr(settings, "admin_user_ids", str(user_id))
    for fmt, signature in (("csv", b"Metric,Value"), ("xlsx", b"PK"), ("pdf", b"%PDF")):
        response = await client.post(f"/admin/analytics/export?format={fmt}", json=report)
        assert response.status_code == 200
        assert signature in response.content[:32]
        assert "attachment;" in response.headers["content-disposition"]
