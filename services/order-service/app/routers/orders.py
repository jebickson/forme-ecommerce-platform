from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients import OrderClients
from app.database import get_db
from app.dependencies import AccessToken, UserId, get_order_clients
from app.schemas import (
    CreateOrderResponse,
    OrderCreate,
    OrderPage,
    OrderResponse,
    OrderStatusEventResponse,
)
from app.services.orders import OrderService

router = APIRouter(prefix="/orders", tags=["Orders"])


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
