import asyncio
import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import settings
from app.coupons import evaluate
from app.database import Base
from app.models import Coupon, Order, ShippingAddress


@pytest.mark.asyncio
async def test_unpaid_cancellation_releases_coupon_use(test_context, address_payload, monkeypatch):
    client = test_context["client"]
    monkeypatch.setattr(settings, "admin_user_ids", str(test_context["user_id"]))
    assert (await client.post("/admin/coupons", json={
        "code": "FIXED", "kind": "fixed", "value": "25", "usage_limit": 1,
    })).status_code == 201
    address = (await client.post("/addresses", json=address_payload)).json()["id"]
    placed = await client.post("/orders", json={"address_id": address, "coupon_code": "FIXED"},
                               headers={"Idempotency-Key": str(uuid4())})
    assert placed.status_code == 201
    assert placed.json()["order"]["subtotal"] == "226.00"
    quote = "/coupons/quote"
    code = {"code": "FIXED"}
    assert (await client.post(quote, json=code)).status_code == 409
    order = placed.json()["order"]
    cancelled = await client.post(f"/orders/{order['id']}/after-sales/cancel", json={"reason": "changed_mind"})
    assert cancelled.status_code == 200
    assert (await client.post(quote, json=code)).status_code == 200


@pytest.mark.asyncio
async def test_coupon_lifecycle(test_context, address_payload, monkeypatch):
    client = test_context["client"]
    user = test_context["user_id"]
    coupon = {"code": "SAVE20", "kind": "percent", "value": "20", "maximum_discount": "40",
              "minimum": "100", "first_order": True, "usage_limit": 1}
    quote = "/coupons/quote"
    assert (await client.post("/admin/coupons", json=coupon)).status_code == 403
    monkeypatch.setattr(settings, "admin_user_ids", str(user))
    assert (await client.post("/admin/coupons", json=coupon)).status_code == 201
    expired = {**coupon, "code": "EXPIRED", "expires_at": "2020-01-01T00:00:00Z"}
    assert (await client.post("/admin/coupons", json=expired)).status_code == 201
    assert "expired" in (await client.post(quote, json={"code": "EXPIRED"})).json()["detail"]
    assert (await client.post(quote, json={"code": "INVALID"})).status_code == 409
    preview = await client.post(quote, json={"code": "save20"})
    assert preview.json() == {"code": "SAVE20", "subtotal": "251.00", "discount": "40.00", "payable": "211.00"}
    address = (await client.post("/addresses", json=address_payload)).json()["id"]
    payload = {"address_id": address, "coupon_code": "save20", "expected_discount": "40.00"}
    headers = {"Idempotency-Key": str(uuid4())}
    assert (await client.post("/orders", json={**payload, "expected_discount": "200"}, headers=headers)).status_code == 409
    placed = await client.post("/orders", json=payload, headers=headers)
    assert placed.status_code == 201, placed.text
    order = placed.json()["order"]
    assert (order["subtotal"], order["discount_amount"], order["coupon_code"]) == ("211.00", "40.00", "SAVE20")
    assert (await client.post("/orders", json=payload, headers=headers)).json()["order"]["id"] == order["id"]
    capture = {"order_id": order["id"], "user_id": str(user), "payment_id": "pay_discounted",
               "amount_paise": 25100, "currency": "INR"}
    auth = {"X-Payment-Service-Token": settings.payment_service_token}
    assert (await client.post("/internal/payments/captured", json=capture, headers=auth)).status_code == 409
    capture["amount_paise"] = 21100
    assert (await client.post("/internal/payments/captured", json=capture, headers=auth)).status_code == 200
    assert "first order" in (await client.post(quote, json={"code": "SAVE20"})).json()["detail"]
    assert (await client.get("/admin/coupons?q=SAVE")).json()["items"][0]["redeemed"] == 1
    test_context["identity"]["user_id"] = uuid4()
    assert "usage limit" in (await client.post(quote, json={"code": "SAVE20"})).json()["detail"]


@pytest.mark.asyncio
async def test_postgres_concurrent_reservations():
    url = os.environ.get("COUPON_TEST_POSTGRES_URL")
    if not url:
        pytest.skip("Set COUPON_TEST_POSTGRES_URL to a disposable database.")
    engine = create_async_engine(url)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    users = (uuid4(), uuid4())
    code = f"LASTONE-{uuid4().hex[:12].upper()}"
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        async with sessions.begin() as db:
            db.add(Coupon(code=code, kind="fixed", value=10, minimum=0, first_order=False,
                          customer_limit=1, usage_limit=1, active=True))
            addresses = [ShippingAddress(user_id=user, recipient_name="Test", phone="123",
                         address_line1="Test", city="Test", state="Test", postal_code="123")
                         for user in users]
            db.add_all(addresses)
        entered, release = asyncio.Event(), asyncio.Event()

        async def reserve(index):
            async with sessions.begin() as db:
                try:
                    coupon, discount = await evaluate(db, users[index], code, Decimal(100), reserve=True)
                except HTTPException as error:
                    return error.detail
                if index == 0:
                    entered.set()
                    await asyncio.wait_for(release.wait(), timeout=5)
                db.add(Order(user_id=users[index], address_id=addresses[index].id,
                             order_number=str(uuid4())[:32], idempotency_key=str(uuid4()),
                             status="reservation_pending", subtotal=100 - discount, shipping_address={},
                             reservation_expires_at=datetime.now(UTC) + timedelta(minutes=10),
                             coupon_id=coupon.id, coupon_code=coupon.code, discount_amount=discount))
                return "reserved"

        first = asyncio.create_task(reserve(0))
        await asyncio.wait_for(entered.wait(), timeout=5)
        second = asyncio.create_task(reserve(1))
        await asyncio.sleep(0.1)
        assert not second.done()
        release.set()
        assert await first == "reserved"
        assert "usage limit" in await asyncio.wait_for(second, timeout=5)
    finally:
        await engine.dispose()
