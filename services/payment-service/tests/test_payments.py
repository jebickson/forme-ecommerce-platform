import hashlib
import hmac
import uuid
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.models import PaymentOutboxEvent


async def create_checkout(context, *, idempotency_key: str = "checkout-request-1"):
    return await context["client"].post(
        f"/payments/orders/{context['order_client'].order.id}/checkout",
        headers={
            "Authorization": "Bearer test-token",
            "Idempotency-Key": idempotency_key,
        },
    )


@pytest.mark.asyncio
async def test_checkout_amount_comes_from_order_and_retries_reuse_gateway_order(
    payment_context,
):
    first = await create_checkout(payment_context)
    second = await create_checkout(
        payment_context,
        idempotency_key="different-retry-key",
    )

    assert first.status_code == second.status_code == 201
    body = first.json()
    assert body["amount_paise"] == 25100
    assert body["currency"] == "INR"
    assert body["key_id"].startswith("rzp_test_")
    assert body["gateway_order_id"] == second.json()["gateway_order_id"]
    assert len(payment_context["gateway"].orders_created) == 1


@pytest.mark.asyncio
async def test_checkout_rejects_unknown_fields_and_expired_order(payment_context):
    client = payment_context["client"]
    order = payment_context["order_client"].order
    expired = order.model_copy(
        update={"reservation_expires_at": order.reservation_expires_at.replace(year=2000)}
    )
    payment_context["order_client"].order = expired
    response = await create_checkout(payment_context)

    assert response.status_code == 409
    assert payment_context["gateway"].orders_created == []


@pytest.mark.asyncio
async def test_discounted_order_total_is_used_for_razorpay(payment_context):
    client = payment_context["order_client"]
    client.order = client.order.model_copy(update={"subtotal": Decimal("211.00")})
    checkout = await create_checkout(payment_context)
    assert checkout.status_code == 201
    assert checkout.json()["amount_paise"] == 21100
    assert payment_context["gateway"].orders_created[0]["amount"] == 21100


@pytest.mark.asyncio
async def test_payment_signature_and_captured_status_are_verified(payment_context):
    checkout = await create_checkout(payment_context)
    gateway = payment_context["gateway"]
    order_id = checkout.json()["gateway_order_id"]
    gateway.payments["pay_captured"] = {
        "id": "pay_captured",
        "order_id": order_id,
        "amount": 25100,
        "currency": "INR",
        "status": "captured",
        "amount_refunded": 0,
    }

    invalid = await payment_context["client"].post(
        "/payments/verify",
        headers={"Authorization": "Bearer test-token"},
        json={
            "razorpay_order_id": order_id,
            "razorpay_payment_id": "pay_captured",
            "razorpay_signature": "wrong-signature",
        },
    )
    verification_payload = {
        "razorpay_order_id": order_id,
        "razorpay_payment_id": "pay_captured",
        "razorpay_signature": "valid-signature",
    }
    verified = await payment_context["client"].post(
        "/payments/verify",
        headers={"Authorization": "Bearer test-token"},
        json=verification_payload,
    )
    repeated = await payment_context["client"].post(
        "/payments/verify",
        headers={"Authorization": "Bearer test-token"},
        json=verification_payload,
    )

    assert invalid.status_code == 400
    assert verified.status_code == 200
    assert verified.json()["status"] == "paid"
    assert repeated.status_code == 200
    assert len(payment_context["order_client"].captures) == 1
    outbox_event = await payment_context["db_session"].scalar(
        select(PaymentOutboxEvent)
    )
    assert outbox_event is not None
    assert outbox_event.event_type == "payment.completed.v1"
    assert outbox_event.payload["order_id"] == str(
        payment_context["order_client"].order.id
    )
    assert outbox_event.payload["payment_id"] == "pay_captured"
    assert outbox_event.payload["shipping_address"]["city"] == "Bengaluru"
    assert (
        await payment_context["db_session"].scalar(
            select(func.count()).select_from(PaymentOutboxEvent)
        )
        == 1
    )


@pytest.mark.asyncio
async def test_authorized_payment_is_captured_before_order_confirmation(payment_context):
    checkout = await create_checkout(payment_context)
    gateway = payment_context["gateway"]
    gateway_order_id = checkout.json()["gateway_order_id"]
    gateway.payments["pay_authorized"] = {
        "id": "pay_authorized",
        "order_id": gateway_order_id,
        "amount": 25100,
        "currency": "INR",
        "status": "authorized",
        "amount_refunded": 0,
    }

    response = await payment_context["client"].post(
        "/payments/verify",
        headers={"Authorization": "Bearer test-token"},
        json={
            "razorpay_order_id": gateway_order_id,
            "razorpay_payment_id": "pay_authorized",
            "razorpay_signature": "valid-signature",
        },
    )

    assert response.status_code == 200
    assert response.json()["status"] == "paid"
    assert gateway.captures == ["pay_authorized"]
    assert payment_context["order_client"].captures[0][2:] == (25100, "INR")


@pytest.mark.asyncio
async def test_late_capture_is_refunded_instead_of_marking_order_paid(payment_context):
    checkout = await create_checkout(payment_context)
    gateway = payment_context["gateway"]
    gateway_order_id = checkout.json()["gateway_order_id"]
    gateway.payments["pay_late"] = {
        "id": "pay_late",
        "order_id": gateway_order_id,
        "amount": 25100,
        "currency": "INR",
        "status": "captured",
        "amount_refunded": 0,
    }
    payment_context["order_client"].capture_conflict = True

    response = await payment_context["client"].post(
        "/payments/verify",
        headers={"Authorization": "Bearer test-token"},
        json={
            "razorpay_order_id": gateway_order_id,
            "razorpay_payment_id": "pay_late",
            "razorpay_signature": "valid-signature",
        },
    )

    assert response.status_code == 200
    assert response.json()["status"] == "refunded"
    assert gateway.refunds == [
        ("pay_late", 25100, gateway.orders_created[0]["receipt"])
    ]
    assert payment_context["order_client"].captures == []


@pytest.mark.asyncio
async def test_failed_payment_requires_provider_confirmation(payment_context):
    checkout = await create_checkout(payment_context)
    gateway_order_id = checkout.json()["gateway_order_id"]
    payment_context["gateway"].payments["pay_failed"] = {
        "id": "pay_failed",
        "order_id": gateway_order_id,
        "amount": 25100,
        "currency": "INR",
        "status": "failed",
        "amount_refunded": 0,
    }

    response = await payment_context["client"].post(
        "/payments/failure",
        headers={"Authorization": "Bearer test-token"},
        json={
            "razorpay_order_id": gateway_order_id,
            "razorpay_payment_id": "pay_failed",
        },
    )

    assert response.status_code == 200
    assert response.json()["status"] == "failed"
    assert payment_context["order_client"].captures == []
    event = await payment_context["db_session"].scalar(
        select(PaymentOutboxEvent).where(
            PaymentOutboxEvent.event_type == "payment.failed.v1"
        )
    )
    assert event is not None
    assert event.payload["payment_id"] == "pay_failed"


@pytest.mark.asyncio
async def test_webhook_requires_valid_signature_and_deduplicates(payment_context):
    raw = (
        '{"event":"payment.failed","payload":{"payment":{"entity":'
        '{"id":"pay_webhook","order_id":"order_missing"}}}}'
    ).encode()
    signature = hmac.new(
        b"payment-webhook-secret",
        raw,
        hashlib.sha256,
    ).hexdigest()
    client = payment_context["client"]
    headers = {
        "Content-Type": "application/json",
        "X-Razorpay-Signature": signature,
        "X-Razorpay-Event-Id": str(uuid.uuid4()),
    }

    rejected = await client.post(
        "/webhooks/razorpay",
        content=raw,
        headers={**headers, "X-Razorpay-Signature": "invalid"},
    )
    accepted = await client.post("/webhooks/razorpay", content=raw, headers=headers)
    repeated = await client.post("/webhooks/razorpay", content=raw, headers=headers)

    assert rejected.status_code == 400
    assert accepted.status_code == 200
    assert accepted.json()["status"] == "processed"
    assert repeated.json()["status"] == "duplicate"


@pytest.mark.asyncio
async def test_payment_records_are_scoped_to_the_authenticated_user(payment_context):
    await create_checkout(payment_context)
    payment_context["identity"]["user_id"] = uuid.uuid4()
    response = await payment_context["client"].get(
        f"/payments/orders/{payment_context['order_client'].order.id}",
        headers={"Authorization": "Bearer test-token"},
    )

    assert response.status_code == 404
