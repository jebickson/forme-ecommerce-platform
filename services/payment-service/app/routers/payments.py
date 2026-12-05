from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients import OrderClient
from app.config import settings
from app.database import get_db
from app.dependencies import AccessToken, UserId
from app.gateway import RazorpayGateway
from app.schemas import (
    PaymentCheckoutResponse,
    PaymentFailureRequest,
    PaymentPage,
    PaymentResponse,
    PaymentResult,
    PaymentVerifyRequest,
)
from app.services import PaymentService

router = APIRouter(prefix="/payments", tags=["Payments"])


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

