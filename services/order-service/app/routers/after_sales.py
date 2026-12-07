from typing import Annotated
from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.after_sales import AfterSalesService, AdminAction, CancellationRequest, ReturnRequest
from app.clients import OrderClients
from app.database import get_db
from app.dependencies import AdminUserId, UserId, get_order_clients

router = APIRouter(prefix="/orders", tags=["After-sales"])
admin_router = APIRouter(prefix="/admin/after-sales", tags=["Returns and Refunds"])


def get_service(
    session: Annotated[AsyncSession, Depends(get_db)],
    clients: Annotated[OrderClients, Depends(get_order_clients)],
) -> AfterSalesService:
    return AfterSalesService(session, clients)


Service = Annotated[AfterSalesService, Depends(get_service)]


@router.get("/{order_id}/after-sales")
async def customer_cases(order_id: UUID, user: UserId, service: Service):
    return await service.for_customer(order_id, user)


@router.get("/{order_id}/after-sales/eligibility")
async def eligibility(order_id: UUID, user: UserId, service: Service):
    order = await service.get_order(order_id, user)
    shipment = await service.shipment_details(order) if order.status == "paid" else None
    delivery_status = shipment.get("status") if shipment else None
    deadline = service.return_deadline(shipment) if delivery_status == "Delivered" else None
    return {
        "return_until": deadline,
        "can_return": bool(deadline and datetime.now(UTC) < deadline),
        "can_cancel": order.status in {"pending_payment", "reservation_pending"} or (
            order.status == "paid" and delivery_status in {"Processing", "Packed", "Cancelled"}
        ),
    }


@router.post("/{order_id}/after-sales/cancel")
async def cancel(order_id: UUID, payload: CancellationRequest, user: UserId, service: Service):
    return await service.request(order_id, user, "cancellation", payload.reason)


@router.post("/{order_id}/after-sales/return")
async def request_return(order_id: UUID, payload: ReturnRequest, user: UserId, service: Service):
    return await service.request(order_id, user, "return", payload.reason, payload)


@admin_router.get("")
async def cases(
    _admin: AdminUserId, service: Service,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    q: Annotated[str | None, Query(max_length=200)] = None,
    status: Annotated[str | None, Query(max_length=24)] = None,
):
    return await service.for_admin(offset, limit, q, status)


@admin_router.post("/{case_id}/actions")
async def perform_action(case_id: UUID, action: AdminAction, admin: AdminUserId, service: Service):
    return await service.act(case_id, admin, action)
