import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.clients import DownstreamError
from app.models import Order, OrderOutboxEvent
from app.services.orders import release_finished_reservations


async def create_address(client, payload: dict[str, object]) -> str:
    response = await client.post("/addresses", json=payload)
    assert response.status_code == 201
    return response.json()["id"]


@pytest.mark.asyncio
async def test_checkout_uses_current_product_price_and_is_idempotent(
    test_context,
    address_payload,
    monkeypatch,
):
    client = test_context["client"]
    address_id = await create_address(client, address_payload)
    key = str(uuid.uuid4())
    cart = test_context["cart"]
    later_cart = cart.cart.model_copy(
        update={"checkout_version": uuid.uuid4(),
                "items": [cart.cart.items[0].model_copy(update={"quantity": 1})]}
    )
    clear_cart = cart.clear_cart

    async def clear_and_empty_cart(token, version):
        cleared = await clear_cart(token, version)
        if cleared:
            cart.cart = cart.cart.model_copy(update={"items": [], "checkout_version": None})
        return cleared

    monkeypatch.setattr(cart, "clear_cart", clear_and_empty_cart)
    response = await client.post(
        "/orders",
        json={"address_id": address_id},
        headers={"Idempotency-Key": key},
    )
    cart.cart = later_cart
    repeated = await client.post(
        "/orders",
        json={"address_id": address_id},
        headers={"Idempotency-Key": key},
    )

    assert response.status_code == repeated.status_code == 201
    body = response.json()
    assert body["order"]["id"] == repeated.json()["order"]["id"]
    assert body["order"]["status"] == "pending_payment"
    assert body["order"]["subtotal"] == "251.00"
    assert body["order"]["items"][0]["product_name"] == "Stoneware table lamp"
    assert body["order"]["items"][0]["unit_price"] == "125.50"
    assert body["cart_cleared"] is True
    assert repeated.json()["cart_cleared"] is False
    assert len(test_context["products"].reservations) == 1
    assert cart.clear_count == 1
    assert cart.cart == later_cart
    event = await test_context["db_session"].scalar(
        select(OrderOutboxEvent).where(
            OrderOutboxEvent.event_type == "order.confirmed.v1"
        )
    )
    assert event is not None
    assert event.payload["order_id"] == body["order"]["id"]


@pytest.mark.asyncio
async def test_first_checkout_preserves_cart_edit_during_reservation(test_context, address_payload, monkeypatch):
    client = test_context["client"]
    address_id = await create_address(client, address_payload)
    cart = test_context["cart"]
    products = test_context["products"]
    reserve = products.reserve
    updated_cart = cart.cart.model_copy(
        update={"checkout_version": uuid.uuid4(),
                "items": [cart.cart.items[0].model_copy(update={"quantity": 3})]}
    )

    async def reserve_after_edit(request):
        cart.cart = updated_cart
        return await reserve(request)

    monkeypatch.setattr(products, "reserve", reserve_after_edit)
    options = {"json": {"address_id": address_id}, "headers": {"Idempotency-Key": str(uuid.uuid4())}}
    placed = await client.post("/orders", **options)
    replay = await client.post("/orders", **options)
    assert placed.status_code == replay.status_code == 201
    assert placed.json()["order"]["id"] == replay.json()["order"]["id"]
    assert placed.json()["order"]["items"][0]["quantity"] == 2
    assert not placed.json()["cart_cleared"]
    assert cart.cart == updated_cart
    assert len(products.reservations) == cart.clear_count == 1


@pytest.mark.asyncio
async def test_interrupted_reservation_can_resume_with_the_same_order_and_reservation(test_context, address_payload, monkeypatch):
    client = test_context["client"]
    address_id = await create_address(client, address_payload)
    cart = test_context["cart"]
    products = test_context["products"]
    reserve = products.reserve
    reservations = {}

    async def reply(request):
        if request.reservation_id not in reservations:
            reservations[request.reservation_id] = await reserve(request)
            raise DownstreamError("The reservation response was lost")
        return reservations[request.reservation_id]

    monkeypatch.setattr(products, "reserve", reply)
    options = {"json": {"address_id": address_id}, "headers": {"Idempotency-Key": str(uuid.uuid4())}}
    failed = await client.post("/orders", **options)
    assert failed.status_code == 503
    saved = await test_context["db_session"].scalar(select(Order))
    assert saved.status == "reservation_pending" and cart.clear_count == 0
    recovered = await client.post("/orders", **options)
    assert recovered.status_code == 201
    assert recovered.json()["order"]["id"] == str(saved.id)
    assert len(reservations) == len(products.reservations) == cart.clear_count == 1


@pytest.mark.asyncio
async def test_order_snapshot_is_immutable_and_orders_are_owned(
    test_context,
    address_payload,
):
    client = test_context["client"]
    address_id = await create_address(client, address_payload)
    response = await client.post(
        "/orders",
        json={"address_id": address_id},
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    order_id = response.json()["order"]["id"]
    update = await client.put(
        f"/addresses/{address_id}",
        json={"address_line1": "99 Updated Street"},
    )
    detail = await client.get(f"/orders/{order_id}")

    assert update.status_code == 200
    assert detail.status_code == 200
    assert detail.json()["shipping_address"]["address_line1"] == "42 Example Street"

    test_context["identity"]["user_id"] = uuid.uuid4()
    denied = await client.get(f"/orders/{order_id}")
    assert denied.status_code == 404


@pytest.mark.asyncio
async def test_cancel_releases_reserved_inventory_and_is_repeatable(
    test_context,
    address_payload,
):
    client = test_context["client"]
    address_id = await create_address(client, address_payload)
    response = await client.post(
        "/orders",
        json={"address_id": address_id},
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    order_id = response.json()["order"]["id"]

    cancelled = await client.post(f"/orders/{order_id}/cancel")
    repeated = await client.post(f"/orders/{order_id}/cancel")

    assert cancelled.status_code == repeated.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    assert len(test_context["products"].releases) == 1
    event = await test_context["db_session"].scalar(
        select(OrderOutboxEvent).where(
            OrderOutboxEvent.event_type == "order.cancelled.v1"
        )
    )
    assert event is not None


@pytest.mark.asyncio
async def test_expired_payment_reservation_is_released(
    test_context,
    address_payload,
):
    client = test_context["client"]
    address_id = await create_address(client, address_payload)
    response = await client.post(
        "/orders",
        json={"address_id": address_id},
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    order_id = response.json()["order"]["id"]
    session = test_context["db_session"]
    order = await session.get(Order, uuid.UUID(order_id))
    assert order is not None
    order.reservation_expires_at = datetime.now(UTC) - timedelta(seconds=1)
    await session.commit()

    updated = await release_finished_reservations(
        session,
        test_context["clients"],
    )
    await session.refresh(order)

    assert updated == 1
    assert order.status == "expired"
    assert test_context["products"].releases == [
        (uuid.UUID(order_id), "expired")
    ]


@pytest.mark.asyncio
async def test_idempotent_retry_releases_an_expired_reservation(
    test_context,
    address_payload,
):
    client = test_context["client"]
    address_id = await create_address(client, address_payload)
    key = str(uuid.uuid4())
    response = await client.post(
        "/orders",
        json={"address_id": address_id},
        headers={"Idempotency-Key": key},
    )
    order_id = uuid.UUID(response.json()["order"]["id"])
    session = test_context["db_session"]
    order = await session.get(Order, order_id)
    assert order is not None
    order.reservation_expires_at = datetime.now(UTC) - timedelta(seconds=1)
    await session.commit()

    retry = await client.post(
        "/orders",
        json={"address_id": address_id},
        headers={"Idempotency-Key": key},
    )
    await session.refresh(order)

    assert retry.status_code == 409
    assert order.status == "expired"
    assert test_context["products"].releases == [(order_id, "expired")]


@pytest.mark.asyncio
async def test_internal_capture_commits_inventory_and_is_idempotent(
    test_context,
    address_payload,
):
    client = test_context["client"]
    address_id = await create_address(client, address_payload)
    created = await client.post(
        "/orders",
        json={"address_id": address_id},
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    order = created.json()["order"]
    payload = {
        "order_id": order["id"],
        "user_id": str(test_context["user_id"]),
        "payment_id": "pay_test_capture",
        "amount_paise": 25100,
        "currency": "INR",
    }

    denied = await client.post("/internal/payments/captured", json=payload)
    headers = {"X-Payment-Service-Token": "local-dev-payment-token"}
    captured = await client.post(
        "/internal/payments/captured",
        json=payload,
        headers=headers,
    )
    repeated = await client.post(
        "/internal/payments/captured",
        json=payload,
        headers=headers,
    )

    assert denied.status_code == 401
    assert captured.status_code == repeated.status_code == 200
    assert captured.json()["status"] == "paid"
    assert captured.json()["user_id"] == str(test_context["user_id"])
    assert captured.json()["shipping_address"]["city"] == "Bengaluru"
    assert test_context["products"].commits == [uuid.UUID(order["id"])]
    refreshed = await client.get(f"/orders/{order['id']}")
    assert refreshed.json()["status"] == "paid"
    assert refreshed.json()["payment_reference"] == "pay_test_capture"


@pytest.mark.asyncio
async def test_internal_capture_rejects_mismatched_amount(
    test_context,
    address_payload,
):
    client = test_context["client"]
    address_id = await create_address(client, address_payload)
    created = await client.post(
        "/orders",
        json={"address_id": address_id},
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    order_id = created.json()["order"]["id"]
    response = await client.post(
        "/internal/payments/captured",
        json={
            "order_id": order_id,
            "user_id": str(test_context["user_id"]),
            "payment_id": "pay_test_mismatch",
            "amount_paise": 1,
            "currency": "INR",
        },
        headers={"X-Payment-Service-Token": "local-dev-payment-token"},
    )

    assert response.status_code == 409
    assert test_context["products"].commits == []


@pytest.mark.asyncio
async def test_internal_capture_rejects_a_mismatched_order_owner(
    test_context,
    address_payload,
):
    client = test_context["client"]
    address_id = await create_address(client, address_payload)
    created = await client.post(
        "/orders",
        json={"address_id": address_id},
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    order_id = created.json()["order"]["id"]
    response = await client.post(
        "/internal/payments/captured",
        json={
            "order_id": order_id,
            "user_id": str(uuid.uuid4()),
            "payment_id": "pay_test_wrong_owner",
            "amount_paise": 25100,
            "currency": "INR",
        },
        headers={"X-Payment-Service-Token": "local-dev-payment-token"},
    )

    assert response.status_code == 404
    assert test_context["products"].commits == []
