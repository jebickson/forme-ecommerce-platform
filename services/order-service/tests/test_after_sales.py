import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.after_sales import AfterSalesService
from app.config import settings
from app.models import Order, OrderOutboxEvent


async def checkout(context, address_payload, *, paid=False):
    client = context["client"]
    address = (await client.post("/addresses", json=address_payload)).json()
    response = await client.post(
        "/orders", json={"address_id": address["id"]},
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    assert response.status_code == 201
    order_id = response.json()["order"]["id"]
    if paid:
        session = context["db_session"]
        order = await session.get(Order, uuid.UUID(order_id))
        order.status = "paid"
        order.payment_reference = "pay_test_after_sales"
        await session.commit()
    return order_id


@pytest.mark.asyncio
async def test_review_eligibility_checks_owner_product_and_delivery(test_context, address_payload, monkeypatch):
    order_id = await checkout(test_context, address_payload, paid=True)
    client = test_context["client"]
    order = (await client.get(f"/orders/{order_id}")).json()
    product = order["items"][0]["product_id"]
    endpoint = f"/orders/{order_id}/review-eligibility/"
    delivery = "Shipped"

    async def shipment(self, order):
        return delivery

    monkeypatch.setattr(AfterSalesService, "shipment", shipment)
    assert (await client.get(endpoint + product)).status_code == 403
    delivery = "Delivered"
    assert (await client.get(endpoint + product)).status_code == 204
    assert (await client.get(endpoint + str(uuid.uuid4()))).status_code == 403
    test_context["identity"]["user_id"] = uuid.uuid4()
    assert (await client.get(endpoint + product)).status_code == 404


@pytest.mark.asyncio
async def test_unpaid_cancellation_is_owned_audited_and_repeatable(test_context, address_payload, monkeypatch):
    order_id = await checkout(test_context, address_payload)
    client = test_context["client"]
    path = f"/orders/{order_id}/after-sales"
    owner = test_context["identity"]["user_id"]
    test_context["identity"]["user_id"] = uuid.uuid4()
    assert (await client.get(path)).status_code == 404
    assert (await client.post(path + "/cancel", json={"reason": "changed_mind"})).status_code == 404
    test_context["identity"]["user_id"] = owner
    first = await client.post(path + "/cancel", json={"reason": "wrong_address"})
    repeated = await client.post(path + "/cancel", json={"reason": "other"})
    assert first.status_code == repeated.status_code == 200
    assert first.json()["status"] == "cancelled"
    assert repeated.json()["id"] == first.json()["id"]
    assert repeated.json()["reason"] == "wrong_address"
    assert len(test_context["products"].releases) == 1
    assert (await client.get("/admin/after-sales")).status_code == 403
    monkeypatch.setattr(settings, "admin_user_ids", str(owner))
    item, = (await client.get("/admin/after-sales")).json()["items"]
    assert [row["action"] for row in item["audit"]] == ["requested", "cancelled"]
    assert (await client.post(f"/admin/after-sales/{item['id']}/actions", json={
        "action": "refund", "note": "No money was captured",
    })).status_code == 409


@pytest.mark.asyncio
@pytest.mark.parametrize("restock", [True, False])
async def test_returns_require_delivery_approval_and_receipt_before_refund(
    test_context, address_payload, monkeypatch, restock,
):
    order_id = await checkout(test_context, address_payload, paid=True)
    client = test_context["client"]
    owner = test_context["identity"]["user_id"]
    monkeypatch.setattr(settings, "admin_user_ids", str(owner))
    shipment = {"status": "Shipped"}
    authorized = []

    async def fake_call(base, method, path, **kwargs):
        if path.endswith("/shipment"):
            return shipment
        if path == "/internal/refunds" and method == "POST":
            authorized.append(kwargs["json"])
            return {"status": "queued"}
        if path == "/internal/refunds":
            return [{"case_id": authorized[0]["case_id"], "status": "queued", "amount_paise": 25100}]
        raise AssertionError(path)

    monkeypatch.setattr(AfterSalesService, "call", staticmethod(fake_call))
    path = f"/orders/{order_id}/after-sales"
    assert (await client.post(path + "/cancel", json={"reason": "other"})).status_code == 409
    assert (await client.post(path + "/return", json={"reason": "damaged"})).status_code == 409
    shipment.update(status="Delivered", status_history=[{"status": "Delivered", "created_at": datetime.now(UTC).isoformat()}])
    requested = await client.post(path + "/return", json={"reason": "damaged"})
    assert requested.status_code == 200
    case_id = requested.json()["id"]
    action_path = f"/admin/after-sales/{case_id}/actions"

    async def act(action):
        return await client.post(action_path, json={"action": action, "note": "Test inspection note"})

    assert (await act("receive")).status_code == 409
    assert (await act("refund")).status_code == 409
    assert (await act("approve")).json()["status"] == "approved"
    assert (await act("reject")).status_code == 409
    assert authorized == []
    receipt_action = "receive" if restock else "receive_without_restock"
    assert (await act(receipt_action)).json()["status"] == "received"
    assert test_context["products"].releases == ([(uuid.UUID(order_id), "restocked")] if restock else [])
    refunded = await act("refund")
    assert refunded.status_code == 200
    assert refunded.json()["refund"]["status"] == "queued"
    assert authorized[0]["amount_paise"] == 25100
    assert (await act("refund")).status_code == 200
    assert len(authorized) == 1
    assert sum(log["action"] == "refund_authorized" for log in refunded.json()["audit"]) == 1
    events = (await test_context["db_session"].scalars(select(OrderOutboxEvent.event_type))).all()
    assert "return.requested.v1" in events and "return.approved.v1" in events


@pytest.mark.asyncio
async def test_partial_return_expiry_quantities_and_coupon_refund(test_context, address_payload, monkeypatch):
    order_id = await checkout(test_context, address_payload, paid=True)
    db = test_context["db_session"]
    order = await db.get(Order, uuid.UUID(order_id))
    order.subtotal = Decimal("211.00")
    order.discount_amount = Decimal("40.00")
    order.coupon_code = "SAVE40"
    await db.commit()
    client = test_context["client"]
    product_id = str(test_context["product_id"])
    monkeypatch.setattr(settings, "return_window_days", 14)
    delivered = datetime.now(UTC) - timedelta(days=15)
    restocks, refunds = [], []

    async def call(base, method, path, **kwargs):
        if path.endswith("/shipment"):
            return {"status": "Delivered", "status_history": [
                {"status": "Delivered", "created_at": delivered.isoformat()},
            ]}
        if path.endswith("/return"):
            restocks.append(kwargs["json"])
            return {"status": "restocked"}
        if method == "POST":
            refunds.append(kwargs["json"])
            return {"status": "queued"}
        return [{"case_id": row["case_id"], "amount_paise": row["amount_paise"], "status": "queued"} for row in refunds]

    monkeypatch.setattr(AfterSalesService, "call", staticmethod(call))
    path = f"/orders/{order_id}/after-sales"
    request = {"reason": "damaged", "description": "One parcel was damaged.",
               "items": [{"product_id": product_id, "quantity": 1}]}
    assert not (await client.get(path + "/eligibility")).json()["can_return"]
    assert (await client.post(path + "/return", json=request)).status_code == 409
    delivered = datetime.now(UTC) - timedelta(days=1)
    assert (await client.get(path + "/eligibility")).json()["can_return"]
    assert (await client.post(path + "/return", json={
        **request, "items": [{"product_id": product_id, "quantity": 3}],
    })).status_code == 422
    case = (await client.post(path + "/return", json=request)).json()
    assert (await client.post(path + "/return", json=request)).json()["id"] == case["id"]
    assert case["refund_limit_paise"] == 10550
    action_path = f"/admin/after-sales/{case['id']}/actions"

    async def act(action, **details):
        return await client.post(action_path, json={"action": action, "note": "Inspected", **details})

    assert (await act("approve")).status_code == 403
    monkeypatch.setattr(settings, "admin_user_ids", str(test_context["user_id"]))
    assert (await act("approve")).status_code == 200
    assert (await act("receive")).json()["status"] == "received"
    assert (await act("receive")).status_code == 200
    assert len(restocks) == 1 and restocks[0]["items"] == request["items"]
    assert (await act("refund", amount_paise=10551)).status_code == 409
    assert (await act("refund", amount_paise=10000)).json()["refund"]["amount_paise"] == 10000
    assert (await act("refund", amount_paise=10000)).status_code == 200
    assert (await act("refund", amount_paise=9000)).status_code == 409
    assert len(refunds) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("dispatch_won", [True, False])
async def test_paid_cancellation_restocks_only_after_atomic_shipment_cancellation(
    test_context, address_payload, monkeypatch, dispatch_won,
):
    order_id = await checkout(test_context, address_payload, paid=True)
    client = test_context["client"]

    async def fake_call(base, method, path, **kwargs):
        if method == "GET":
            return {"status": "Packed"}
        if dispatch_won:
            raise HTTPException(status_code=409, detail="Shipment already dispatched.")
        return {"status": "Cancelled"}

    monkeypatch.setattr(AfterSalesService, "call", staticmethod(fake_call))
    response = await client.post(f"/orders/{order_id}/after-sales/cancel", json={"reason": "other"})
    assert response.status_code == 200
    assert response.json()["status"] == ("rejected" if dispatch_won else "cancelled")
    assert len(test_context["products"].releases) == (0 if dispatch_won else 1)
