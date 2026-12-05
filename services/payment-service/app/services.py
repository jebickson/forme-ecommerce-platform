import logging
import uuid
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.clients import OrderClient, OrderPaymentConflict, OrderServiceError
from app.gateway import GatewayError, InvalidSignature, RazorpayGateway
from app.models import PaymentAttempt, PaymentEvent, PaymentOutboxEvent
from app.schemas import (
    OrderPaymentSnapshot,
    PaymentCaptureConfirmation,
    PaymentCheckoutResponse,
    PaymentCompletedEvent,
    PaymentFailedEvent,
    PaymentPage,
    PaymentResponse,
    PaymentResult,
)

logger = logging.getLogger(__name__)


class PaymentService:
    def __init__(
        self,
        session: AsyncSession,
        order_client: OrderClient,
        gateway: RazorpayGateway,
        key_id: str,
    ) -> None:
        self._session = session
        self._orders = order_client
        self._gateway = gateway
        self._key_id = key_id

    async def start_checkout(
        self,
        user_id: uuid.UUID,
        access_token: str,
        order_id: uuid.UUID,
        idempotency_key: str,
    ) -> PaymentCheckoutResponse:
        order = await self._get_eligible_order(order_id, access_token)
        amount_paise = _to_paise(order.subtotal)
        existing = await self._session.scalar(
            select(PaymentAttempt)
            .where(PaymentAttempt.order_id == order_id)
            .with_for_update()
        )
        if existing is not None:
            if existing.user_id != user_id:
                raise HTTPException(status_code=404, detail="Order was not found.")
            if existing.status == "creating" or existing.gateway_order_id is None:
                raise HTTPException(
                    status_code=503,
                    detail="Checkout is being prepared. Retry shortly.",
                )
            if existing.amount_paise != amount_paise:
                raise HTTPException(
                    status_code=409,
                    detail="The order amount changed after checkout was initialized.",
                )
            return self._checkout_response(existing, order)

        if amount_paise <= 0:
            raise HTTPException(
                status_code=409,
                detail="The order amount must be greater than zero.",
            )
        attempt = PaymentAttempt(
            id=uuid.uuid4(),
            user_id=user_id,
            order_id=order_id,
            idempotency_key=idempotency_key,
            gateway_receipt=uuid.uuid4().hex,
            amount_paise=amount_paise,
            currency=order.currency,
            status="creating",
            reservation_expires_at=order.reservation_expires_at,
            events=[],
        )
        self._session.add(attempt)
        try:
            await self._session.flush()
        except IntegrityError:
            await self._session.rollback()
            existing = await self._session.scalar(
                select(PaymentAttempt).where(PaymentAttempt.order_id == order_id)
            )
            if existing is not None and existing.user_id == user_id:
                if existing.gateway_order_id:
                    return self._checkout_response(existing, order)
                raise HTTPException(
                    status_code=503,
                    detail="Checkout is being prepared. Retry shortly.",
                ) from None
            raise HTTPException(
                status_code=409,
                detail="A payment attempt already exists for this order.",
            ) from None

        try:
            gateway_order = await self._gateway.create_order(
                attempt.gateway_receipt,
                amount_paise,
                order.currency,
            )
        except GatewayError as error:
            attempt.status = "failed"
            attempt.failure_reason = "Razorpay checkout order creation failed."
            self._add_event(attempt, "checkout_failed", attempt.failure_reason)
            await self._session.commit()
            raise HTTPException(
                status_code=503,
                detail="Payment checkout is temporarily unavailable.",
            ) from error
        attempt.gateway_order_id = gateway_order["id"]
        attempt.status = "created"
        self._add_event(attempt, "checkout_created", "Razorpay checkout order created.")
        await self._session.commit()
        return self._checkout_response(attempt, order)

    async def verify_checkout(
        self,
        user_id: uuid.UUID,
        gateway_order_id: str,
        gateway_payment_id: str,
        signature: str,
    ) -> PaymentResult:
        attempt = await self._session.scalar(
            select(PaymentAttempt)
            .options(selectinload(PaymentAttempt.events))
            .where(
                PaymentAttempt.gateway_order_id == gateway_order_id,
                PaymentAttempt.user_id == user_id,
            )
            .with_for_update()
        )
        if attempt is None:
            raise HTTPException(status_code=404, detail="Payment was not found.")
        if attempt.status == "refunded":
            return self._result(attempt, "refunded", "Payment was refunded.")
        try:
            self._gateway.verify_payment_signature(
                gateway_order_id,
                gateway_payment_id,
                signature,
            )
            payment = await self._gateway.fetch_payment(gateway_payment_id)
        except InvalidSignature as error:
            raise HTTPException(
                status_code=400,
                detail="Payment signature verification failed.",
            ) from error
        except GatewayError as error:
            raise HTTPException(
                status_code=503,
                detail="Payment verification is temporarily unavailable.",
            ) from error

        self._validate_payment(attempt, payment, gateway_payment_id)
        provider_status = payment.get("status")
        if provider_status == "authorized":
            try:
                await self._gateway.capture_payment(
                    gateway_payment_id,
                    attempt.amount_paise,
                )
                payment = await self._gateway.fetch_payment(gateway_payment_id)
            except GatewayError as error:
                raise HTTPException(
                    status_code=503,
                    detail="Payment capture is still being confirmed.",
                ) from error
            self._validate_payment(attempt, payment, gateway_payment_id)
            provider_status = payment.get("status")

        if provider_status == "failed":
            attempt.gateway_payment_id = gateway_payment_id
            attempt.status = "failed"
            attempt.failure_reason = "Razorpay reported that the payment failed."
            self._add_event(
                attempt,
                "payment_failed",
                attempt.failure_reason,
                gateway_payment_id,
            )
            await self._enqueue_payment_failed(attempt)
            await self._session.commit()
            return self._result(attempt, "failed", "The payment was not captured.")
        if provider_status != "captured":
            raise HTTPException(
                status_code=409,
                detail="Razorpay has not confirmed a captured payment.",
            )

        await self._mark_captured(attempt, gateway_payment_id)
        await self._session.commit()
        return await self._confirm_order_or_refund(attempt)

    async def record_failure(
        self,
        user_id: uuid.UUID,
        gateway_order_id: str,
        gateway_payment_id: str,
    ) -> PaymentResult:
        attempt = await self._session.scalar(
            select(PaymentAttempt)
            .where(
                PaymentAttempt.gateway_order_id == gateway_order_id,
                PaymentAttempt.user_id == user_id,
            )
            .with_for_update()
        )
        if attempt is None:
            raise HTTPException(status_code=404, detail="Payment was not found.")
        try:
            payment = await self._gateway.fetch_payment(gateway_payment_id)
        except GatewayError as error:
            raise HTTPException(
                status_code=503,
                detail="Payment status is temporarily unavailable.",
            ) from error
        self._validate_payment(attempt, payment, gateway_payment_id)
        if payment.get("status") == "captured":
            raise HTTPException(
                status_code=409,
                detail="The payment was captured. Verify it from the checkout response.",
            )
        if payment.get("status") != "failed":
            raise HTTPException(
                status_code=409,
                detail="Razorpay has not confirmed a failed payment.",
            )
        attempt.gateway_payment_id = gateway_payment_id
        attempt.status = "failed"
        attempt.failure_reason = "Razorpay reported that the payment failed."
        self._add_event(
            attempt,
            "payment_failed",
            attempt.failure_reason,
            gateway_payment_id,
        )
        await self._enqueue_payment_failed(attempt)
        await self._session.commit()
        return self._result(attempt, "failed", "The payment was not captured.")

    async def get_for_order(
        self,
        user_id: uuid.UUID,
        order_id: uuid.UUID,
    ) -> PaymentResponse:
        attempt = await self._session.scalar(
            select(PaymentAttempt).where(
                PaymentAttempt.user_id == user_id,
                PaymentAttempt.order_id == order_id,
            )
        )
        if attempt is None:
            raise HTTPException(status_code=404, detail="Payment was not found.")
        return PaymentResponse.model_validate(attempt)

    async def history(self, user_id: uuid.UUID) -> PaymentPage:
        result = await self._session.scalars(
            select(PaymentAttempt)
            .where(PaymentAttempt.user_id == user_id)
            .order_by(PaymentAttempt.created_at.desc())
            .limit(100)
        )
        items = list(result.all())
        total = await self._session.scalar(
            select(func.count()).select_from(PaymentAttempt).where(
                PaymentAttempt.user_id == user_id
            )
        )
        return PaymentPage(
            items=[PaymentResponse.model_validate(item) for item in items],
            total=total or 0,
        )

    async def process_webhook_payment(
        self,
        gateway_order_id: str,
        gateway_payment_id: str,
        event_type: str,
    ) -> None:
        attempt = await self._session.scalar(
            select(PaymentAttempt)
            .where(PaymentAttempt.gateway_order_id == gateway_order_id)
            .with_for_update()
        )
        if attempt is None:
            return
        try:
            payment = await self._gateway.fetch_payment(gateway_payment_id)
        except GatewayError as error:
            raise HTTPException(
                status_code=503,
                detail="Razorpay event could not be confirmed.",
            ) from error
        self._validate_payment(attempt, payment, gateway_payment_id)
        if payment.get("status") == "captured":
            await self._mark_captured(attempt, gateway_payment_id)
            await self._session.commit()
            await self._confirm_order_or_refund(attempt)
        elif payment.get("status") == "failed" and event_type == "payment.failed":
            attempt.gateway_payment_id = gateway_payment_id
            attempt.status = "failed"
            attempt.failure_reason = "Razorpay reported that the payment failed."
            self._add_event(
                attempt,
                "payment_failed",
                attempt.failure_reason,
                gateway_payment_id,
            )
            await self._enqueue_payment_failed(attempt)
            await self._session.commit()

    async def reconcile(self) -> None:
        result = await self._session.scalars(
            select(PaymentAttempt)
            .where(PaymentAttempt.status.in_(("captured", "refund_pending")))
            .order_by(PaymentAttempt.updated_at)
            .limit(20)
            .with_for_update(skip_locked=True)
        )
        attempts = list(result.all())
        if attempts:
            await self._session.commit()
        for attempt in attempts:
            try:
                if attempt.status == "captured":
                    await self._confirm_order_or_refund(attempt)
                else:
                    await self._attempt_refund(attempt)
            except HTTPException:
                logger.warning("Payment reconciliation deferred for %s", attempt.id)

    async def _get_eligible_order(
        self,
        order_id: uuid.UUID,
        access_token: str,
    ) -> OrderPaymentSnapshot:
        try:
            order = await self._orders.get_order(order_id, access_token)
        except OrderServiceError as error:
            raise HTTPException(
                status_code=error.status_code,
                detail=str(error),
            ) from error
        if order.status != "pending_payment":
            raise HTTPException(
                status_code=409,
                detail="Only pending-payment orders can be paid.",
            )
        if _as_utc(order.reservation_expires_at) <= datetime.now(UTC):
            raise HTTPException(
                status_code=409,
                detail="The inventory reservation has expired.",
            )
        return order

    async def _confirm_order_or_refund(self, attempt: PaymentAttempt) -> PaymentResult:
        try:
            confirmation = await self._orders.record_capture(
                attempt.user_id,
                attempt.order_id,
                attempt.gateway_payment_id or "",
                attempt.amount_paise,
                attempt.currency,
            )
        except OrderPaymentConflict:
            attempt.status = "refund_pending"
            attempt.failure_reason = (
                "Payment was captured after the order became ineligible."
            )
            self._add_event(
                attempt,
                "late_payment",
                "Captured payment cannot be applied; refund is being initiated.",
                attempt.gateway_payment_id,
            )
            await self._session.commit()
            return await self._attempt_refund(attempt)
        except OrderServiceError as error:
            raise HTTPException(
                status_code=503,
                detail="Payment was captured; order confirmation will retry.",
            ) from error
        await self._enqueue_payment_completed(attempt, confirmation)
        return self._result(attempt, "paid", "Payment captured and order confirmed.")

    async def _enqueue_payment_completed(
        self,
        attempt: PaymentAttempt,
        confirmation: PaymentCaptureConfirmation,
    ) -> None:
        event_key = f"payment.completed:{attempt.gateway_payment_id}"
        existing = await self._session.scalar(
            select(PaymentOutboxEvent).where(
                PaymentOutboxEvent.event_key == event_key
            )
        )
        if existing is not None:
            return
        event_id = uuid.uuid4()
        event = PaymentCompletedEvent(
            event_id=event_id,
            order_id=confirmation.order_id,
            user_id=confirmation.user_id,
            order_number=confirmation.order_number,
            payment_id=confirmation.payment_reference,
            currency=confirmation.currency,
            subtotal=confirmation.subtotal,
            shipping_address=confirmation.shipping_address,
            paid_at=confirmation.confirmed_at,
        )
        self._session.add(
            PaymentOutboxEvent(
                id=event_id,
                event_key=event_key,
                event_type=event.event_type,
                payload=event.model_dump(mode="json"),
            )
        )
        try:
            await self._session.commit()
        except IntegrityError:
            await self._session.rollback()
            existing = await self._session.scalar(
                select(PaymentOutboxEvent).where(
                    PaymentOutboxEvent.event_key == event_key
                )
            )
            if existing is None:
                raise

    async def _enqueue_payment_failed(self, attempt: PaymentAttempt) -> None:
        payment_id = attempt.gateway_payment_id
        if payment_id is None:
            return
        event_key = f"payment.failed:{payment_id}"
        existing = await self._session.scalar(
            select(PaymentOutboxEvent).where(
                PaymentOutboxEvent.event_key == event_key
            )
        )
        if existing is not None:
            return
        event_id = uuid.uuid4()
        event = PaymentFailedEvent(
            event_id=event_id,
            order_id=attempt.order_id,
            user_id=attempt.user_id,
            payment_id=payment_id,
            amount_paise=attempt.amount_paise,
            currency=attempt.currency,
            failure_reason=attempt.failure_reason or "The payment was not captured.",
            occurred_at=datetime.now(UTC),
        )
        self._session.add(
            PaymentOutboxEvent(
                id=event_id,
                event_key=event_key,
                event_type=event.event_type,
                payload=event.model_dump(mode="json"),
            )
        )

    async def _attempt_refund(self, attempt: PaymentAttempt) -> PaymentResult:
        payment_id = attempt.gateway_payment_id
        if payment_id is None:
            raise HTTPException(
                status_code=503,
                detail="The captured payment reference is unavailable for refund.",
            )
        try:
            if attempt.refund_id:
                refund = await self._gateway.fetch_refund(attempt.refund_id)
            else:
                payment = await self._gateway.fetch_payment(payment_id)
                if int(payment.get("amount_refunded", 0)) >= attempt.amount_paise:
                    attempt.status = "refunded"
                    await self._session.commit()
                    return self._result(
                        attempt,
                        "refunded",
                        "The late payment has been refunded.",
                    )
                refund = await self._gateway.refund_payment(
                    payment_id,
                    attempt.amount_paise,
                    attempt.gateway_receipt,
                )
        except GatewayError as error:
            await self._session.commit()
            raise HTTPException(
                status_code=503,
                detail="The late payment refund is pending and will be retried.",
            ) from error

        attempt.refund_id = refund["id"]
        if refund.get("status") == "processed":
            attempt.status = "refunded"
            message = "The late payment has been refunded."
        else:
            attempt.status = "refund_pending"
            message = "The order expired after capture; the refund is being processed."
        self._add_event(
            attempt,
            "refund_updated",
            message,
            refund["id"],
        )
        await self._session.commit()
        result_status = "refunded" if attempt.status == "refunded" else "refund_pending"
        return self._result(attempt, result_status, message)

    async def _mark_captured(
        self,
        attempt: PaymentAttempt,
        gateway_payment_id: str,
    ) -> None:
        if attempt.gateway_payment_id != gateway_payment_id or attempt.status != "captured":
            attempt.gateway_payment_id = gateway_payment_id
            attempt.status = "captured"
            attempt.failure_reason = None
            self._add_event(
                attempt,
                "payment_captured",
                "Razorpay confirmed the captured payment.",
                gateway_payment_id,
            )

    @staticmethod
    def _validate_payment(
        attempt: PaymentAttempt,
        payment: dict[str, Any],
        expected_payment_id: str,
    ) -> None:
        if (
            payment.get("id") != expected_payment_id
            or payment.get("order_id") != attempt.gateway_order_id
            or payment.get("amount") != attempt.amount_paise
            or payment.get("currency") != attempt.currency
        ):
            raise HTTPException(
                status_code=400,
                detail="Razorpay payment details do not match this order.",
            )

    @staticmethod
    def _add_event(
        attempt: PaymentAttempt,
        event_type: str,
        note: str,
        provider_reference: str | None = None,
    ) -> None:
        attempt.events.append(
            PaymentEvent(
                event_type=event_type,
                note=note[:500],
                provider_reference=provider_reference,
            )
        )

    def _checkout_response(
        self,
        attempt: PaymentAttempt,
        order: OrderPaymentSnapshot,
    ) -> PaymentCheckoutResponse:
        return PaymentCheckoutResponse(
            payment_id=attempt.id,
            order_id=attempt.order_id,
            order_number=order.order_number,
            gateway_order_id=attempt.gateway_order_id or "",
            key_id=self._key_id,
            amount_paise=attempt.amount_paise,
            currency="INR",
            reservation_expires_at=attempt.reservation_expires_at,
        )

    @staticmethod
    def _result(
        attempt: PaymentAttempt,
        result_status: str,
        message: str,
    ) -> PaymentResult:
        return PaymentResult(
            payment_id=attempt.id,
            order_id=attempt.order_id,
            status=result_status,
            amount_paise=attempt.amount_paise,
            currency="INR",
            message=message,
        )


def _to_paise(value: str | Decimal) -> int:
    try:
        amount = Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError) as error:
        raise HTTPException(
            status_code=502,
            detail="The Order Service returned an invalid order amount.",
        ) from error
    paise = amount * 100
    if not paise.is_finite() or paise != paise.to_integral_value():
        raise HTTPException(
            status_code=502,
            detail="The Order Service returned an invalid order amount.",
        )
    return int(paise)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
