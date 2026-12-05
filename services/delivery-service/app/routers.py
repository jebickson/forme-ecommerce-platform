from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status

from app.dependencies import AdminUserId, Database, UserId
from app.schemas import ShipmentPage, ShipmentResponse, ShipmentStatusUpdate
from app.services import DeliveryService

shipments_router = APIRouter(prefix="/shipments", tags=["Shipments"])
admin_router = APIRouter(prefix="/admin/shipments", tags=["Shipment Administration"])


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
    _admin_user_id: AdminUserId,
) -> ShipmentResponse:
    return await DeliveryService(session).update_status(shipment_id, request)
