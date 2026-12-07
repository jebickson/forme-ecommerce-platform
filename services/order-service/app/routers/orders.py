from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients import OrderClients
from app.after_sales import AfterSalesService
from app.database import get_db
from app.dependencies import AccessToken, AdminUserId, UserId, get_order_clients
from app.schemas import (
    AdminOrderPage,
    CreateOrderResponse,
    OrderCreate,
    OrderPage,
    OrderResponse,
    OrderStatusEventResponse,
)
from app.services.orders import OrderService

router = APIRouter(prefix="/orders", tags=["Orders"])
admin_router = APIRouter(prefix="/admin/orders", tags=["Order Administration"])


@router.get("/{order_id}/review-eligibility/{product_id}", status_code=204)
async def review_eligibility(
    order_id: UUID,
    product_id: UUID,
    user_id: UserId,
    session: Annotated[AsyncSession, Depends(get_db)],
    clients: Annotated[OrderClients, Depends(get_order_clients)],
) -> Response:
    service = AfterSalesService(session, clients)
    order = await service.get_order(order_id, user_id)
    if (order.status != "paid"
            or not any(item.product_id == product_id for item in order.items)
            or await service.shipment(order) != "Delivered"):
        raise HTTPException(403, "A delivered purchase of this product is required.")
    return Response(status_code=204)


@admin_router.get("", response_model=AdminOrderPage)
async def list_all_orders(
    session: Annotated[AsyncSession, Depends(get_db)],
    _admin: AdminUserId,
    clients: Annotated[OrderClients, Depends(get_order_clients)],
    q: Annotated[str | None, Query(min_length=1, max_length=200)] = None,
    order_status: Annotated[str | None, Query(alias="status", max_length=32)] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> AdminOrderPage:
    return await OrderService(session, clients).list_for_admin(
        query=q,
        order_status=order_status,
        offset=offset,
        limit=limit,
    )


@admin_router.get("/metrics")
async def order_metrics(
    session: Annotated[AsyncSession, Depends(get_db)],
    _admin: AdminUserId,
    clients: Annotated[OrderClients, Depends(get_order_clients)],
) -> dict[str, object]:
    return await OrderService(session, clients).admin_metrics()


@admin_router.get("/analytics")
async def order_analytics(
    session: Annotated[AsyncSession, Depends(get_db)],
    _admin: AdminUserId,
    clients: Annotated[OrderClients, Depends(get_order_clients)],
    start_date: date = Query(...),
    end_date: date = Query(...),
) -> dict[str, object]:
    if end_date < start_date or (end_date - start_date).days > 365:
        raise HTTPException(status_code=422, detail="Date range must be valid and no longer than 366 days.")
    return await OrderService(session, clients).admin_analytics(start_date, end_date)


@router.post(
    "",
    response_model=CreateOrderResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an order from the authenticated customer's cart",
    description=(
        "Price and stock are validated by Product Service. Inventory is reserved "
        "before the order becomes pending_payment; this endpoint never captures payment."
    ),
)
async def create_order(
    request: OrderCreate,
    session: Annotated[AsyncSession, Depends(get_db)],
    user_id: UserId,
    access_token: AccessToken,
    clients: Annotated[OrderClients, Depends(get_order_clients)],
    idempotency_key: Annotated[
        str,
        Header(alias="Idempotency-Key", min_length=8, max_length=128),
    ],
) -> CreateOrderResponse:
    return await OrderService(session, clients).create(
        user_id,
        request.address_id,
        idempotency_key,
        access_token,
        request.coupon_code.upper() if request.coupon_code else None,
        request.expected_discount,
    )


@router.get("", response_model=OrderPage, summary="List the customer's order history")
async def list_orders(
    session: Annotated[AsyncSession, Depends(get_db)],
    user_id: UserId,
    clients: Annotated[OrderClients, Depends(get_order_clients)],
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> OrderPage:
    return await OrderService(session, clients).list_for_user(user_id, offset, limit)


@router.get(
    "/{order_id}",
    response_model=OrderResponse,
    summary="Get order details",
)
async def get_order(
    order_id: UUID,
    session: Annotated[AsyncSession, Depends(get_db)],
    user_id: UserId,
    clients: Annotated[OrderClients, Depends(get_order_clients)],
) -> OrderResponse:
    return await OrderService(session, clients).get_for_user(user_id, order_id)


@router.get(
    "/{order_id}/status",
    response_model=list[OrderStatusEventResponse],
    summary="Track order status changes",
)
async def get_order_status(
    order_id: UUID,
    session: Annotated[AsyncSession, Depends(get_db)],
    user_id: UserId,
    clients: Annotated[OrderClients, Depends(get_order_clients)],
) -> list[OrderStatusEventResponse]:
    order = await OrderService(session, clients).get_for_user(user_id, order_id)
    return order.status_history


@router.post(
    "/{order_id}/cancel",
    response_model=OrderResponse,
    summary="Cancel a pending order and release inventory",
)
async def cancel_order(
    order_id: UUID,
    session: Annotated[AsyncSession, Depends(get_db)],
    user_id: UserId,
    clients: Annotated[OrderClients, Depends(get_order_clients)],
) -> OrderResponse:
    return await OrderService(session, clients).cancel_for_user(user_id, order_id)
