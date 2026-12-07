from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.dependencies import AccessToken, AdminUserId, UserId
from app.schemas import (
    AdminPaymentPage,
    PaymentCheckoutResponse,
    PaymentFailureRequest,
    PaymentPage,
    PaymentResponse,
    PaymentResult,
    PaymentVerifyRequest,
)
from app.services import PaymentService

router = APIRouter(prefix="/payments", tags=["Payments"])
admin_router = APIRouter(prefix="/admin/payments", tags=["Payment Administration"])

def get_payment_service(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
) -> PaymentService:
    return PaymentService(
        session,
        request.app.state.order_client,
        request.app.state.razorpay_gateway,
        settings.razorpay_key_id,
    )


PaymentServiceDep = Annotated[PaymentService, Depends(get_payment_service)]


@admin_router.get("", response_model=AdminPaymentPage)
async def list_all_payments(
    service: PaymentServiceDep,
    _admin: AdminUserId,
    q: str | None = Query(default=None, min_length=1, max_length=200),
    payment_status: str | None = Query(
        default=None,
        alias="status",
        max_length=32,
    ),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
) -> dict[str, object]:
    return await service.admin_history(
        query=q,
        payment_status=payment_status,
        offset=offset,
        limit=limit,
    )


@admin_router.get("/metrics")
async def payment_metrics(
    service: PaymentServiceDep,
    _admin: AdminUserId,
) -> dict[str, object]:
    return await service.admin_metrics()


@admin_router.get("/analytics")
async def payment_analytics(
    service: PaymentServiceDep,
    _admin: AdminUserId,
    start_date: date = Query(...),
    end_date: date = Query(...),
) -> dict[str, object]:
    if end_date < start_date or (end_date - start_date).days > 365:
        from fastapi import HTTPException
        raise HTTPException(status_code=422, detail="Date range must be valid and no longer than 366 days.")
    return await service.admin_analytics(start_date, end_date)


@router.post(
    "/orders/{order_id}/checkout",
    response_model=PaymentCheckoutResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create or retrieve the Razorpay checkout for a pending order",
)
async def start_checkout(
    order_id: UUID,
    service: PaymentServiceDep,
    user_id: UserId,
    access_token: AccessToken,
    idempotency_key: Annotated[
        str,
        Header(alias="Idempotency-Key", min_length=8, max_length=128),
    ],
) -> PaymentCheckoutResponse:
    return await service.start_checkout(
        user_id,
        access_token,
        order_id,
        idempotency_key,
    )


@router.post(
    "/verify",
    response_model=PaymentResult,
    summary="Verify Razorpay signature and captured payment status",
)
async def verify_payment(
    request: PaymentVerifyRequest,
    service: PaymentServiceDep,
    user_id: UserId,
) -> PaymentResult:
    return await service.verify_checkout(
        user_id,
        request.razorpay_order_id,
        request.razorpay_payment_id,
        request.razorpay_signature,
    )


@router.post(
    "/failure",
    response_model=PaymentResult,
    summary="Confirm a failed payment with Razorpay",
)
async def record_failure(
    request: PaymentFailureRequest,
    service: PaymentServiceDep,
    user_id: UserId,
) -> PaymentResult:
    return await service.record_failure(
        user_id,
        request.razorpay_order_id,
        request.razorpay_payment_id,
    )


@router.get("", response_model=PaymentPage, summary="List payment transactions")
async def list_payments(
    service: PaymentServiceDep,
    user_id: UserId,
) -> PaymentPage:
    return await service.history(user_id)


@router.get(
    "/orders/{order_id}",
    response_model=PaymentResponse,
    summary="Get payment transaction for an order",
)
async def get_order_payment(
    order_id: UUID,
    service: PaymentServiceDep,
    user_id: UserId,
) -> PaymentResponse:
    return await service.get_for_order(user_id, order_id)

