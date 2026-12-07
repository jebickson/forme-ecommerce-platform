import secrets
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy import select

from app.config import settings
from app.models import Shipment

from app.dependencies import AdminUserId, Database, UserId
from app.schemas import ShipmentPage, ShipmentResponse, ShipmentStatusUpdate
from app.services import DeliveryService

shipments_router = APIRouter(prefix="/shipments", tags=["Shipments"])
admin_router = APIRouter(prefix="/admin/shipments", tags=["Shipment Administration"])


@admin_router.get("", response_model=ShipmentPage)
async def list_all_shipments(
    session: Database,
    _admin_user_id: AdminUserId,
    q: Annotated[str | None, Query(min_length=1, max_length=200)] = None,
    shipment_status: Annotated[
        str | None,
        Query(alias="status", max_length=32),
    ] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ShipmentPage:
    return await DeliveryService(session).list_for_admin(
        query=q,
        shipment_status=shipment_status,
        offset=offset,
        limit=limit,
    )


@shipments_router.get("", response_model=ShipmentPage)
async def list_shipments(
    session: Database,
    user_id: UserId,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ShipmentPage:
    return await DeliveryService(session).list_for_user(user_id, offset, limit)


@shipments_router.get("/orders/{order_id}", response_model=ShipmentResponse)
async def get_order_shipment(
    order_id: UUID,
    session: Database,
    user_id: UserId,
) -> ShipmentResponse:
    return await DeliveryService(session).get_for_order(user_id, order_id)


@shipments_router.get("/tracking/{tracking_number}", response_model=ShipmentResponse)
async def track_shipment(
    tracking_number: str,
    session: Database,
    user_id: UserId,
) -> ShipmentResponse:
    return await DeliveryService(session).track_for_user(user_id, tracking_number)


@shipments_router.get("/{shipment_id}", response_model=ShipmentResponse)
async def get_shipment(
    shipment_id: UUID,
    session: Database,
    user_id: UserId,
) -> ShipmentResponse:
    return await DeliveryService(session).get_for_user(user_id, shipment_id)


@admin_router.patch(
    "/{shipment_id}/status",
    response_model=ShipmentResponse,
    status_code=status.HTTP_200_OK,
)
async def update_shipment_status(
    shipment_id: UUID,
    request: ShipmentStatusUpdate,
    session: Database,
    admin_user_id: AdminUserId,
) -> ShipmentResponse:
    return await DeliveryService(session).update_status(
        shipment_id,
        request,
        admin_user_id,
    )


async def require_order_service(
    token: Annotated[str | None, Header(alias="X-Order-Delivery-Token")] = None,
) -> None:
    if not token or not settings.order_delivery_token or not secrets.compare_digest(token, settings.order_delivery_token):
        raise HTTPException(status_code=401, detail="Order service authentication required.")


internal_router = APIRouter(
    prefix="/internal/orders", dependencies=[Depends(require_order_service)],
)


@internal_router.get("/{order_id}/shipment", response_model=ShipmentResponse)
async def internal_get_shipment(order_id: UUID, user_id: UUID, session: Database):
    return await DeliveryService(session).get_for_order(user_id, order_id)


@internal_router.post("/{order_id}/cancel-shipment", response_model=ShipmentResponse)
async def internal_cancel_shipment(order_id: UUID, user_id: UUID, session: Database):
    shipment_id = await session.scalar(
        select(Shipment.id).where(Shipment.order_id == order_id, Shipment.user_id == user_id)
    )
    if shipment_id is None:
        raise HTTPException(status_code=404, detail="Shipment is still being prepared.")
    return await DeliveryService(session).update_status(
        shipment_id,
        ShipmentStatusUpdate(status="Cancelled", note="Order cancelled before dispatch."),
    )
