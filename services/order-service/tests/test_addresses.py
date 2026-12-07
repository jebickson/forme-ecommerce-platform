import uuid

import pytest
from sqlalchemy import func, select

from app.models import ShippingAddress


@pytest.mark.asyncio
async def test_address_reuse_default_and_order_snapshots(test_context, address_payload):
    client = test_context["client"]
    saved_address = await client.post("/addresses", json=address_payload)
    address_id = saved_address.json()["id"]
    assert saved_address.status_code == 201

    alternative = await client.post(
        "/addresses",
        json={**address_payload, "address_line1": "Other Street", "is_default": False},
    )
    alternate_id = alternative.json()["id"]
    assert (await client.get("/addresses")).json()[0]["id"] == address_id

    assert (await client.put(f"/addresses/{alternate_id}", json={"is_default": True})).status_code == 200
    addresses = (await client.get("/addresses")).json()
    assert [(item["id"], item["is_default"]) for item in addresses] == [
        (alternate_id, True), (address_id, False),
    ]

    order_ids = []
    for _ in range(2):
        response = await client.post(
            "/orders", json={"address_id": address_id},
            headers={"Idempotency-Key": str(uuid.uuid4())},
        )
        assert response.status_code == 201
        order = response.json()["order"]
        assert order["shipping_address"]["address_line1"] == address_payload["address_line1"]
        order_ids.append(order["id"])
    assert len(set(order_ids)) == 2
    count = await test_context["db_session"].scalar(select(func.count()).select_from(ShippingAddress))
    assert count == 2

    assert (await client.put(f"/addresses/{address_id}", json={"city": "Pune"})).status_code == 200
    assert (await client.delete(f"/addresses/{address_id}")).status_code == 204
    assert [item["id"] for item in (await client.get("/addresses")).json()] == [alternate_id]
    assert (await client.post(
        "/orders", json={"address_id": address_id},
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )).status_code == 404
    for order_id in order_ids:
        detail = await client.get(f"/orders/{order_id}")
        assert detail.json()["shipping_address"]["city"] == address_payload["city"]


@pytest.mark.asyncio
async def test_duplicate_address_creation_and_edit(test_context, address_payload):
    client = test_context["client"]
    first = await client.post("/addresses", json=address_payload)
    duplicate = await client.post("/addresses", json={
        **address_payload, "address_line1": " 42 EXAMPLE   STREET ", "phone": "+91-9876543210",
    })
    assert duplicate.status_code == 200
    assert duplicate.json()["id"] == first.json()["id"]

    other = await client.post(
        "/addresses", json={**address_payload, "address_line1": "Another street"},
    )
    other_id = other.json()["id"]
    response = await client.put(
        f"/addresses/{other_id}", json={"address_line1": address_payload["address_line1"]},
    )
    assert response.status_code == 409
    assert len((await client.get("/addresses")).json()) == 2
    assert (await client.delete(f"/addresses/{other_id}")).status_code == 204
    remaining, = (await client.get("/addresses")).json()
    assert remaining["id"] == first.json()["id"]
    assert remaining["is_default"] is True


@pytest.mark.asyncio
async def test_foreign_address_is_hidden_and_checkout_key_cannot_change_selection(
    test_context, address_payload,
):
    client = test_context["client"]
    owner_address = (await client.post("/addresses", json=address_payload)).json()["id"]
    test_context["identity"]["user_id"] = uuid.uuid4()
    assert (await client.get("/addresses")).json() == []
    assert (await client.put(f"/addresses/{owner_address}", json={"is_default": True})).status_code == 404
    assert (await client.delete(f"/addresses/{owner_address}")).status_code == 404
    headers = {"Idempotency-Key": str(uuid.uuid4())}
    assert (await client.post(
        "/orders", json={"address_id": owner_address}, headers=headers,
    )).status_code == 404

    own_address = (await client.post("/addresses", json=address_payload)).json()["id"]
    assert own_address != owner_address
    assert (await client.post(
        "/orders", json={"address_id": own_address}, headers=headers,
    )).status_code == 201
    assert (await client.post(
        "/orders", json={"address_id": owner_address}, headers=headers,
    )).status_code == 409

