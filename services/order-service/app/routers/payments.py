import secrets
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients import DownstreamError, InventoryRejected, OrderClients
from app.config import settings
from app.database import get_db
from app.dependencies import get_order_clients
from app.schemas import PaymentCapturedRequest, PaymentCapturedResponse
from app.services.orders import OrderService

router = APIRouter(prefix="/internal/payments", tags=["Internal Payments"])


async def require_payment_service(
    token: Annotated[
        str | None,
        Header(alias="X-Payment-Service-Token"),
    ] = None,
) -> None:
    if token is None or not secrets.compare_digest(
        token,
        settings.payment_service_token,
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="A valid Payment Service token is required.",
        )


PaymentService = Annotated[None, Depends(require_payment_service)]


@router.post(
    "/captured",
    response_model=PaymentCapturedResponse,
    summary="Record a verified captured payment",
)
async def record_captured_payment(
    request: PaymentCapturedRequest,
    session: Annotated[AsyncSession, Depends(get_db)],
    clients: Annotated[OrderClients, Depends(get_order_clients)],
    _service: PaymentService,
) -> PaymentCapturedResponse:
    try:
        order = await OrderService(session, clients).record_payment_capture(
            request.order_id,
            request.user_id,
            request.payment_id,
            request.amount_paise,
            request.currency,
        )
    except InventoryRejected as error:
        raise HTTPException(
            status_code=error.status_code,
            detail=str(error),
        ) from error
    except DownstreamError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Inventory confirmation is temporarily unavailable.",
        ) from error
    return PaymentCapturedResponse(
        order_id=order.id,
        user_id=request.user_id,
        order_number=order.order_number,
        status="paid",
        payment_reference=request.payment_id,
        currency=order.currency,
        subtotal=order.subtotal,
        shipping_address=order.shipping_address,
        confirmed_at=order.updated_at,
    )
