import asyncio
from decimal import Decimal
from uuid import UUID, uuid4

import httpx
import pytest

from app.dependencies import ResilientClient, verify_session
from tests.conftest import PRODUCT_ID, access_token


def auth(user_id: UUID) -> dict[str, str]:
    return {"Authorization": f"Bearer {access_token(user_id)}"}


@pytest.mark.parametrize("edit", ["add", "quantity", "remove_and_restore", "merge"])
async def test_checkout_clear_preserves_concurrent_cart_mutations(cart_client, edit):
    client, _, _ = cart_client
    headers = auth(uuid4())
    item = {"product_id": str(PRODUCT_ID), "quantity": 1}
    added = await client.post("/cart/items", headers=headers, json=item)
    original_version = added.json()["checkout_version"]

    if edit == "add":
        await client.post("/cart/items", headers=headers, json=item)
    elif edit == "quantity":
        await client.put(f"/cart/items/{PRODUCT_ID}", headers=headers, json={"quantity": 3})
    elif edit == "remove_and_restore":
        await client.delete(f"/cart/items/{PRODUCT_ID}", headers=headers)
        await client.post("/cart/items", headers=headers, json=item)
    else:
        await client.post("/cart/merge", headers=headers, json={"merge_id": str(uuid4()), "items": [item]})

    current = (await client.get("/cart", headers=headers)).json()
    assert current["checkout_version"] != original_version
    assert current["item_count"] == {"add": 2, "quantity": 3, "remove_and_restore": 1, "merge": 2}[edit]
    clear_path = "/cart/checkout-clear"
    assert (await client.post(clear_path, headers=headers, json={"version": original_version})).status_code == 409
    assert (await client.get("/cart", headers=headers)).json() == current
    version = {"version": current["checkout_version"]}
    assert (await client.post(clear_path, headers=auth(uuid4()), json=version)).status_code == 409
    assert (await client.post(clear_path, headers=headers, json=version)).status_code == 204
    assert (await client.get("/cart", headers=headers)).json()["item_count"] == 0


async def test_add_verifies_session_and_handles_empty_product_images(cart_client, monkeypatch):
    client, _, products = cart_client
    products.products[PRODUCT_ID].image_urls = []
    user = auth(uuid4())
    session_status = 401
    seen = []

    def session(request):
        assert request.url.path == "/auth/session"
        assert request.headers["Authorization"] == user["Authorization"]
        seen.append(request.url.host)
        return httpx.Response(session_status)

    real_client = ResilientClient

    def session_client(**kwargs):
        return real_client(transport=httpx.MockTransport(session), **kwargs)

    monkeypatch.setattr("app.dependencies.verify_session", verify_session)
    monkeypatch.setattr("app.dependencies.ResilientClient", session_client)
    payload = {"product_id": str(PRODUCT_ID), "quantity": 1}
    assert (await client.post("/cart/items", headers=user, json=payload)).status_code == 401
    session_status = 204
    added = await client.post("/cart/items", headers=user, json=payload)
    assert added.status_code == 200, added.text
    assert added.json()["items"][0]["product"]["image_urls"] == []
    restored = await client.get("/cart", headers=user)
    assert restored.json()["item_count"] == 1
    assert restored.json()["items"][0]["product"]["image_urls"] == []
    assert len(seen) == 3


async def test_authentication_and_server_pricing(cart_client):
    client, _redis, _products = cart_client
    user_id = uuid4()

    unauthorized = await client.get("/cart")
    assert unauthorized.status_code == 401

    rejected_price = await client.post(
        "/cart/items",
        headers=auth(user_id),
        json={"product_id": str(PRODUCT_ID), "quantity": 2, "price": "0.01"},
    )
    assert rejected_price.status_code == 422

    added = await client.post(
        "/cart/items",
        headers=auth(user_id),
        json={"product_id": str(PRODUCT_ID), "quantity": 2},
    )
    assert added.status_code == 200
    body = added.json()
    assert body["items"][0]["product"]["price"] == "10.25"
    assert body["items"][0]["line_subtotal"] == "20.50"
    assert body["subtotal"] == "20.50"
    assert body["item_count"] == 2

    another_user = await client.get("/cart", headers=auth(uuid4()))
    assert another_user.status_code == 200
    assert another_user.json()["items"] == []


async def test_quantity_update_enforces_current_stock(cart_client):
    client, _redis, _products = cart_client
    headers = auth(uuid4())

    await client.post(
        "/cart/items",
        headers=headers,
        json={"product_id": str(PRODUCT_ID), "quantity": 2},
    )
    too_many = await client.put(
        f"/cart/items/{PRODUCT_ID}",
        headers=headers,
        json={"quantity": 11},
    )
    assert too_many.status_code == 409
    assert "available stock (10)" in too_many.json()["detail"]

    updated = await client.put(
        f"/cart/items/{PRODUCT_ID}",
        headers=headers,
        json={"quantity": 4},
    )
    assert updated.status_code == 200
    assert updated.json()["items"][0]["quantity"] == 4
    assert updated.json()["subtotal"] == "41.00"


async def test_guest_merge_adds_once_per_merge_id(cart_client):
    client, _redis, _products = cart_client
    headers = auth(uuid4())
    merge_id = uuid4()

    await client.post(
        "/cart/items",
        headers=headers,
        json={"product_id": str(PRODUCT_ID), "quantity": 2},
    )
    payload = {
        "merge_id": str(merge_id),
        "items": [{"product_id": str(PRODUCT_ID), "quantity": 3}],
    }

    first = await client.post("/cart/merge", headers=headers, json=payload)
    repeated = await client.post("/cart/merge", headers=headers, json=payload)
    assert first.status_code == repeated.status_code == 200
    assert first.json()["items"][0]["quantity"] == 5
    assert repeated.json()["items"][0]["quantity"] == 5

    different_id = await client.post(
        "/cart/merge",
        headers=headers,
        json={**payload, "merge_id": str(uuid4())},
    )
    assert different_id.status_code == 200
    assert different_id.json()["items"][0]["quantity"] == 8

    conflicting_reuse = await client.post(
        "/cart/merge",
        headers=headers,
        json={
            "merge_id": str(merge_id),
            "items": [{"product_id": str(PRODUCT_ID), "quantity": 4}],
        },
    )
    assert conflicting_reuse.status_code == 409


async def test_get_cart_refreshes_authoritative_price(cart_client):
    client, _redis, products = cart_client
    headers = auth(uuid4())
    await client.post(
        "/cart/items",
        headers=headers,
        json={"product_id": str(PRODUCT_ID), "quantity": 2},
    )
    original = products.products[PRODUCT_ID]
    products.products[PRODUCT_ID] = original.model_copy(
        update={"price": Decimal("11.10")}
    )

    refreshed = await client.get("/cart", headers=headers)
    assert refreshed.status_code == 200
    assert refreshed.json()["items"][0]["product"]["price"] == "11.10"
    assert refreshed.json()["subtotal"] == "22.20"


async def test_concurrent_adds_are_atomic(cart_client):
    client, _redis, _products = cart_client
    headers = auth(uuid4())

    responses = await asyncio.gather(
        *(
            client.post(
                "/cart/items",
                headers=headers,
                json={"product_id": str(PRODUCT_ID), "quantity": 1},
            )
            for _ in range(6)
        )
    )
    assert all(response.status_code == 200 for response in responses)

    cart = await client.get("/cart", headers=headers)
    assert cart.status_code == 200
    assert cart.json()["items"][0]["quantity"] == 6
    assert cart.json()["subtotal"] == "61.50"


async def test_remove_clear_and_unavailable_product_errors(cart_client):
    client, _redis, products = cart_client
    headers = auth(uuid4())
    await client.post(
        "/cart/items",
        headers=headers,
        json={"product_id": str(PRODUCT_ID), "quantity": 1},
    )

    removed = await client.delete(f"/cart/items/{PRODUCT_ID}", headers=headers)
    assert removed.status_code == 200
    assert removed.json()["items"] == []

    await client.post(
        "/cart/items",
        headers=headers,
        json={"product_id": str(PRODUCT_ID), "quantity": 1},
    )
    cleared = await client.delete("/cart", headers=headers)
    assert cleared.status_code == 200
    assert cleared.json()["subtotal"] == "0.00"

    products.unavailable = True
    unavailable = await client.post(
        "/cart/items",
        headers=headers,
        json={"product_id": str(PRODUCT_ID), "quantity": 1},
    )
    assert unavailable.status_code == 503


async def test_missing_product_is_marked_unavailable(cart_client):
    client, _redis, products = cart_client
    headers = auth(uuid4())
    await client.post(
        "/cart/items",
        headers=headers,
        json={"product_id": str(PRODUCT_ID), "quantity": 1},
    )
    products.products.pop(PRODUCT_ID)

    cart = await client.get("/cart", headers=headers)
    assert cart.status_code == 200
    assert cart.json()["items"][0]["product"]["stock_quantity"] == 0
    assert cart.json()["items"][0]["is_available"] is False


async def test_health_check_uses_redis(cart_client):
    client, _redis, _products = cart_client
    health = await client.get("/health")
    assert health.status_code == 200
    assert health.json()["redis"] == "ok"
