import hashlib
import hmac
import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from app.config import settings
from app.gateway import GatewayError
from app.managed_refunds import reconcile_managed
from app.models import PaymentAttempt, PaymentOutboxEvent


@pytest.mark.asyncio
@pytest.mark.parametrize("final_status", ["processed", "failed"])
@pytest.mark.parametrize("amount", [25100, 10550])
async def test_managed_refund_is_authorized_idempotent_and_verified(payment_context, monkeypatch, final_status, amount):
    client = payment_context["client"]
    session = payment_context["db_session"]
    gateway = payment_context["gateway"]
    order_id = payment_context["order_client"].order.id
    case_id = uuid.uuid4()
    user_id = payment_context["user_id"]
    payment_id = "pay_test_managed_1"
    attempt = PaymentAttempt(
        user_id=user_id, order_id=order_id, idempotency_key="managed-refund-order",
        gateway_receipt="FORM-TEST-01", gateway_payment_id=payment_id,
        amount_paise=25100, currency="INR", status="captured",
        reservation_expires_at=datetime.now(UTC) + timedelta(minutes=1),
    )
    session.add(attempt)
    session.add(PaymentOutboxEvent(
        event_key=f"payment.completed:{payment_id}", event_type="payment.completed.v1", payload={},
    ))
    await session.commit()

    token = "isolated-order-refund-token"
    monkeypatch.setattr(settings, "order_refund_token", token)
    payload = {
        "order_id": str(order_id), "user_id": str(user_id), "case_id": str(case_id),
        "order_number": "FORM-TEST-01", "payment_reference": payment_id, "amount_paise": amount,
    }
    auth = {"X-Order-Refund-Token": token}
    assert (await client.post("/internal/refunds", json=payload)).status_code == 401
    assert (await client.post("/internal/refunds", json={**payload, "amount_paise": 25101}, headers=auth)).status_code == 409
    first = await client.post("/internal/refunds", json=payload, headers=auth)
    second = await client.post("/internal/refunds", json=payload, headers=auth)
    assert first.status_code == second.status_code == 202
    assert first.json()["status"] == "queued"
    assert (await client.post("/internal/refunds", json={
        **payload, "case_id": str(uuid.uuid4()),
    }, headers=auth)).status_code == 409

    calls = []
    receipt = {"id": "rfnd_test_1", "payment_id": payment_id, "amount": amount, "status": "pending"}

    async def refund(_payment_id, _amount, key, **_kwargs):
        assert _amount == amount
        calls.append(key)
        if len(calls) == 1:
            raise GatewayError("Simulated response loss after submission")
        return dict(receipt)

    async def fetch(_refund_id):
        return dict(receipt)

    monkeypatch.setattr(gateway, "refund_payment", refund)
    monkeypatch.setattr(gateway, "fetch_refund", fetch)
    for _ in range(3):
        await reconcile_managed(session, gateway)
    assert calls == [str(case_id), str(case_id)]
    assert attempt.managed_refund_status == "pending"
    receipt["status"] = final_status
    raw = json.dumps({"event": f"refund.{final_status}", "payload": {"refund": {"entity": {"id": receipt["id"]}}}}).encode()
    signature = hmac.new(b"payment-webhook-secret", raw, hashlib.sha256).hexdigest()
    headers = {"X-Razorpay-Signature": signature, "X-Razorpay-Event-Id": str(uuid.uuid4())}
    assert (await client.post(
        "/webhooks/razorpay", content=raw, headers={**headers, "X-Razorpay-Signature": "invalid"},
    )).status_code == 400
    assert (await client.post("/webhooks/razorpay", content=raw, headers=headers)).json()["status"] == "processed"
    assert (await client.post("/webhooks/razorpay", content=raw, headers=headers)).json()["status"] == "duplicate"
    assert attempt.managed_refund_status == final_status
    event_type = "refund.completed.v1" if final_status == "processed" else "refund.failed.v1"
    events = (await session.scalars(select(PaymentOutboxEvent).where(PaymentOutboxEvent.event_type == event_type))).all()
    assert len(events) == 1
    assert events[0].payload["amount_paise"] == amount
    assert attempt.status == ("refunded" if final_status == "processed" and amount == 25100 else "captured")


@pytest.mark.asyncio
async def test_razorpay_refund_adapter_sends_provider_idempotency_key(monkeypatch):
    from types import SimpleNamespace
    from app.gateway import RazorpayGateway

    calls = []

    def refund(payment_id, payload, **options):
        calls.append((payment_id, payload, options))
        return {"id": "rfnd_test_adapter"}

    monkeypatch.setattr("app.gateway.razorpay.Client", lambda **_: SimpleNamespace(
        payment=SimpleNamespace(refund=refund),
    ))
    gateway = RazorpayGateway()
    key = str(uuid.uuid4())
    await gateway.refund_payment("pay_test_adapter", 25100, key, reason="Authorized test refund")
    await gateway.refund_payment("pay_test_adapter", 25100, key, reason="Authorized test refund")
    assert calls[0] == calls[1]
    assert calls[0][2]["headers"]["X-Refund-Idempotency"] == key
    assert calls[0][1]["amount"] == 25100
