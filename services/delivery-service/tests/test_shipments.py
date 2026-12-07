import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select

from app.config import settings
from app.dependencies import get_current_user_id
from app.main import app
from app.models import DeliveryOutboxEvent, ProcessedPaymentEvent, Shipment
from app.services import DeliveryService


@pytest.mark.asyncio
async def test_confirmed_payment_creates_shipment_with_tracking_and_estimate(
    delivery_context,
    payment_event,
):
    session = delivery_context["db_session"]
    shipment = await DeliveryService(session).create_from_payment_event(payment_event)

    assert shipment.order_id == payment_event.order_id
    assert shipment.order_number == payment_event.order_number
    assert shipment.status == "Processing"
    assert shipment.currency == "INR"
    assert shipment.subtotal == payment_event.subtotal
    assert shipment.shipping_address.city == "Bengaluru"
    assert shipment.tracking_number.startswith("FORME-")
    assert (
        shipment.estimated_delivery_at - payment_event.paid_at
    ).days == settings.estimated_delivery_days
    assert len(shipment.status_history) == 1
    assert shipment.status_history[0].status == "Processing"
    event = await session.scalar(
        select(DeliveryOutboxEvent).where(
            DeliveryOutboxEvent.event_type == "shipment.created.v1"
        )
    )
    assert event is not None
    assert event.payload["tracking_number"] == shipment.tracking_number


@pytest.mark.asyncio
async def test_repeated_payment_event_is_idempotent(delivery_context, payment_event):
    session = delivery_context["db_session"]
    service = DeliveryService(session)

    first = await service.create_from_payment_event(payment_event)
    duplicate = await service.create_from_payment_event(payment_event)

    shipment_count = await session.scalar(select(func.count()).select_from(Shipment))
    event_count = await session.scalar(
        select(func.count()).select_from(ProcessedPaymentEvent)
    )
    assert duplicate.id == first.id
    assert duplicate.tracking_number == first.tracking_number
    assert shipment_count == 1
    assert event_count == 1


@pytest.mark.asyncio
async def test_different_event_id_for_same_order_does_not_duplicate_shipment(
    delivery_context,
    payment_event,
):
    session = delivery_context["db_session"]
    service = DeliveryService(session)
    first = await service.create_from_payment_event(payment_event)
    replay = payment_event.model_copy(update={"event_id": uuid.uuid4()})

    second = await service.create_from_payment_event(replay)
    shipment_count = await session.scalar(select(func.count()).select_from(Shipment))

    assert first.id == second.id
    assert shipment_count == 1


@pytest.mark.asyncio
async def test_customers_only_see_their_own_shipments(
    delivery_context,
    payment_event,
):
    shipment = await DeliveryService(
        delivery_context["db_session"]
    ).create_from_payment_event(payment_event)
    delivery_context["identity"]["user_id"] = uuid.uuid4()

    response = await delivery_context["client"].get(f"/shipments/{shipment.id}")

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_order_shipment_route_is_scoped_to_customer(
    delivery_context,
    payment_event,
):
    shipment = await DeliveryService(
        delivery_context["db_session"]
    ).create_from_payment_event(payment_event)
    delivery_context["identity"]["user_id"] = uuid.uuid4()

    response = await delivery_context["client"].get(
        f"/shipments/orders/{shipment.order_id}"
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_non_admin_cannot_update_shipment_status(
    delivery_context,
    payment_event,
    monkeypatch,
):
    shipment = await DeliveryService(
        delivery_context["db_session"]
    ).create_from_payment_event(payment_event)
    monkeypatch.setattr(settings, "admin_user_ids", "")

    response = await delivery_context["client"].patch(
        f"/admin/shipments/{shipment.id}/status",
        json={"status": "Packed"},
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_admin_status_updates_create_timeline_and_reject_invalid_transition(
    delivery_context,
    payment_event,
    monkeypatch,
):
    shipment = await DeliveryService(
        delivery_context["db_session"]
    ).create_from_payment_event(payment_event)
    monkeypatch.setattr(
        settings,
        "admin_user_ids",
        str(delivery_context["user_id"]),
    )
    client = delivery_context["client"]

    packed = await client.patch(
        f"/admin/shipments/{shipment.id}/status",
        json={"status": "Packed", "note": "Packed securely."},
    )
    invalid = await client.patch(
        f"/admin/shipments/{shipment.id}/status",
        json={"status": "Delivered"},
    )

    assert packed.status_code == 200
    assert packed.json()["status"] == "Packed"
    assert packed.json()["status_history"][-1]["note"] == "Packed securely."
    assert invalid.status_code == 409
    status_event = await delivery_context["db_session"].scalar(
        select(DeliveryOutboxEvent).where(
            DeliveryOutboxEvent.event_type == "shipment.status_changed.v1"
        )
    )
    assert status_event is not None
    assert status_event.payload["status"] == "Packed"


@pytest.mark.asyncio
async def test_tracking_number_route_requires_owner(
    delivery_context,
    payment_event,
):
    shipment = await DeliveryService(
        delivery_context["db_session"]
    ).create_from_payment_event(payment_event)
    response = await delivery_context["client"].get(
        f"/shipments/tracking/{shipment.tracking_number}"
    )

    assert response.status_code == 200
    assert response.json()["id"] == str(shipment.id)


@pytest.mark.asyncio
async def test_shipment_routes_require_access_token(delivery_context):
    current_user_override = app.dependency_overrides.pop(get_current_user_id)
    try:
        response = await delivery_context["client"].get("/shipments")
    finally:
        app.dependency_overrides[get_current_user_id] = current_user_override

    assert response.status_code == 401


def test_payment_event_requires_timezone_aware_paid_at(payment_event):
    with pytest.raises(ValueError):
        type(payment_event).model_validate(
            payment_event.model_dump(mode="json")
            | {"paid_at": datetime(2026, 12, 6)}
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("shipped", [True, False])
async def test_only_order_service_can_cancel_an_unshipped_delivery(
    delivery_context, payment_event, monkeypatch, shipped,
):
    from app.schemas import ShipmentStatusUpdate

    token = "test-order-delivery-authentication"
    monkeypatch.setattr(settings, "order_delivery_token", token)
    service = DeliveryService(delivery_context["db_session"])
    shipment = await service.create_from_payment_event(payment_event)
    if shipped:
        await service.update_status(shipment.id, ShipmentStatusUpdate(status="Packed"))
        await service.update_status(shipment.id, ShipmentStatusUpdate(status="Shipped"))
    path = f"/internal/orders/{shipment.order_id}/cancel-shipment"
    client = delivery_context["client"]
    params = {"user_id": str(payment_event.user_id)}
    headers = {"X-Order-Delivery-Token": token}
    assert (await client.post(path, params=params)).status_code == 401
    assert (await client.post(path, params={"user_id": str(uuid.uuid4())}, headers=headers)).status_code == 404
    first = await client.post(path, params=params, headers=headers)
    if shipped:
        assert first.status_code == 409
    else:
        assert first.json()["status"] == "Cancelled"
        repeated = await client.post(path, params=params, headers=headers)
        assert repeated.json()["status_history"] == first.json()["status_history"]
