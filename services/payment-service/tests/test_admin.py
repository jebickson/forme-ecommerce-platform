from datetime import UTC, datetime, timedelta

import pytest
from app.config import settings
from app.models import PaymentAttempt, PaymentEvent, PaymentOutboxEvent
from zoneinfo import ZoneInfo


@pytest.mark.asyncio
async def test_payment_admin_routes_reject_customers_and_hide_gateway_secrets(
    payment_context,
    monkeypatch,
):
    client = payment_context["client"]
    monkeypatch.setattr(settings, "admin_user_ids", "")
    forbidden = await client.get("/admin/payments")
    assert forbidden.status_code == 403

    monkeypatch.setattr(settings, "admin_user_ids", str(payment_context["user_id"]))
    page = await client.get("/admin/payments")
    metrics = await client.get("/admin/payments/metrics")

    assert page.status_code == 200
    assert page.json()["items"] == []
    assert metrics.status_code == 200
    assert metrics.json()["confirmed_revenue_paise"] == 0


@pytest.mark.asyncio
async def test_payment_admin_lists_filtered_transactions_and_masks_references(
    payment_context,
    monkeypatch,
):
    user_id = payment_context["user_id"]
    order_id = payment_context["order_client"].order.id
    session = payment_context["db_session"]
    session.add(
        PaymentAttempt(
            user_id=user_id,
            order_id=order_id,
            idempotency_key="admin-payment-test-001",
            gateway_order_id="gateway_order_sensitive_1234",
            gateway_payment_id="gateway_payment_sensitive_5678",
            gateway_receipt="FORM-ADMIN-001",
            amount_paise=25100,
            currency="INR",
            status="captured",
            created_at=datetime.now(UTC) - timedelta(days=20),
            reservation_expires_at=datetime.now(UTC) + timedelta(minutes=10),
        )
    )
    await session.commit()

    monkeypatch.setattr(settings, "admin_user_ids", str(user_id))
    response = await payment_context["client"].get(
        "/admin/payments?status=captured&limit=1"
    )
    metrics = await payment_context["client"].get("/admin/payments/metrics")

    assert response.status_code == 200
    result = response.json()
    assert result["total"] == 1
    assert len(result["items"]) == 1
    payment = result["items"][0]
    assert payment["order_id"] == str(order_id)
    assert payment["user_id"] == str(user_id)
    assert payment["amount_paise"] == 25100
    assert payment["gateway_order_reference"] == "****1234"
    assert payment["gateway_payment_reference"] == "****5678"
    assert "sensitive" not in response.text
    assert metrics.json()["confirmed_revenue_paise"] == 0

    confirmed_day = (datetime.now(UTC).date() - timedelta(days=1)).isoformat()
    session.add(
        PaymentOutboxEvent(
            event_key="payment.completed:gateway_payment_sensitive_5678",
            event_type="payment.completed.v1",
            payload={"paid_at": f"{confirmed_day}T05:00:00Z"},
        )
    )
    await session.commit()
    metrics = await payment_context["client"].get("/admin/payments/metrics")
    assert metrics.json()["confirmed_revenue_paise"] == 25100
    assert metrics.json()["daily_revenue"] == [
        {"date": confirmed_day, "revenue_paise": 25100, "payments": 1}
    ]


@pytest.mark.asyncio
async def test_payment_analytics_counts_unique_capture_and_confirmed_partial_refund(payment_context, monkeypatch):
    user_id = payment_context["user_id"]
    order_id = payment_context["order_client"].order.id
    session = payment_context["db_session"]
    now = datetime.now(UTC)
    payment_id = __import__("uuid").uuid4()
    session.add(PaymentAttempt(
        id=payment_id, user_id=user_id, order_id=order_id, idempotency_key="analytics-payment-once",
        gateway_order_id="gateway_analytics_order", gateway_payment_id="gateway_analytics_payment",
        gateway_receipt="FORM-ANALYTICS", amount_paise=10000, currency="INR", status="refunded",
        managed_refund_status="processed", managed_refund_amount_paise=2500,
        reservation_expires_at=now + timedelta(minutes=10),
    ))
    session.add(PaymentOutboxEvent(
        event_key="payment.completed:gateway_analytics_payment", event_type="payment.completed.v1",
        payload={"paid_at": now.isoformat()},
    ))
    session.add(PaymentEvent(payment_id=payment_id, event_type="refund.completed.v1", note="provider confirmed"))
    await session.commit()
    monkeypatch.setattr(settings, "admin_user_ids", str(user_id))
    today = now.astimezone(ZoneInfo("Asia/Kolkata")).date().isoformat()

    first = await payment_context["client"].get(f"/admin/payments/analytics?start_date={today}&end_date={today}")
    second = await payment_context["client"].get(f"/admin/payments/analytics?start_date={today}&end_date={today}")

    assert first.status_code == 200
    assert first.json()["captured_revenue_paise"] == 10000
    assert first.json()["completed_refunds_paise"] == 2500
    assert first.json()["net_revenue_paise"] == 7500
    assert first.json()["captured_payments"] == 1
    assert second.json()["captured_revenue_paise"] == first.json()["captured_revenue_paise"]
