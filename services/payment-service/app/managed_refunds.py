import logging
import uuid
from datetime import UTC, datetime

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.gateway import GatewayError, RazorpayGateway, RefundRejected
from app.models import PaymentAttempt, PaymentEvent, PaymentOutboxEvent

logger = logging.getLogger(__name__)


class RefundAuthorization(BaseModel):
    case_id: uuid.UUID
    order_id: uuid.UUID
    user_id: uuid.UUID
    payment_reference: str = Field(min_length=1, max_length=64)
    order_number: str = Field(min_length=1, max_length=32)
    amount_paise: int = Field(strict=True, ge=100)


def refund_amount(attempt: PaymentAttempt) -> int:
    return attempt.managed_refund_amount_paise or attempt.amount_paise


def summary(attempt: PaymentAttempt) -> dict[str, object]:
    return {
        "case_id": attempt.refund_case_id,
        "status": attempt.managed_refund_status,
        "amount_paise": refund_amount(attempt),
        "refund_reference": attempt.refund_id,
        "payment_reference": attempt.gateway_payment_id,
        "updated_at": attempt.updated_at,
        "timeline": [
            {"action": event.event_type, "occurred_at": event.created_at}
            for event in attempt.events
            if event.event_type in {"refund.initiated.v1", "refund.completed.v1", "refund.failed.v1"}
        ],
    }


def record_status(session: AsyncSession, attempt: PaymentAttempt, new_status: str) -> None:
    if attempt.managed_refund_status == new_status:
        return
    attempt.managed_refund_status = new_status
    event_type = {
        "queued": "refund.initiated.v1",
        "processed": "refund.completed.v1",
        "failed": "refund.failed.v1",
    }.get(new_status)
    if event_type is None:
        return
    event_id = uuid.uuid4()
    session.add(PaymentEvent(
        payment_id=attempt.id, event_type=event_type,
        note=f"After-sales refund {new_status}.", provider_reference=attempt.refund_id,
    ))
    session.add(PaymentOutboxEvent(
        id=event_id,
        event_key=f"managed-refund:{attempt.refund_case_id}:{new_status}",
        event_type=event_type,
        payload={
            "event_id": str(event_id), "event_type": event_type,
            "user_id": str(attempt.user_id), "order_id": str(attempt.order_id),
            "order_number": attempt.refund_order_number, "status": new_status,
            "amount_paise": refund_amount(attempt), "currency": attempt.currency,
            "payment_reference": attempt.gateway_payment_id,
            "refund_reference": attempt.refund_id,
            "refund_case_id": str(attempt.refund_case_id) if attempt.refund_case_id else None,
            "occurred_at": datetime.now(UTC).isoformat(),
        },
    ))


async def authorize(session: AsyncSession, request: RefundAuthorization) -> dict[str, object]:
    attempt = await session.scalar(
        select(PaymentAttempt)
        .where(PaymentAttempt.order_id == request.order_id, PaymentAttempt.user_id == request.user_id)
        .with_for_update()
    )
    if attempt is None:
        raise HTTPException(status_code=404, detail="Payment was not found.")
    if (
        attempt.gateway_payment_id != request.payment_reference
        or request.amount_paise > attempt.amount_paise
        or attempt.currency != "INR"
    ):
        raise HTTPException(status_code=409, detail="The authorized refund does not match the captured payment.")
    if attempt.refund_case_id == request.case_id:
        if refund_amount(attempt) != request.amount_paise:
            raise HTTPException(409, "A different refund amount is already authorized for this case.")
        return summary(attempt)
    if attempt.refund_case_id or attempt.status != "captured" or attempt.refund_id:
        raise HTTPException(status_code=409, detail="This payment is unavailable for a new refund.")
    completed = await session.scalar(
        select(PaymentOutboxEvent.id).where(
            PaymentOutboxEvent.event_key == f"payment.completed:{attempt.gateway_payment_id}"
        )
    )
    if completed is None:
        raise HTTPException(status_code=409, detail="Order payment confirmation is pending.")
    attempt.refund_case_id = request.case_id
    attempt.managed_refund_amount_paise = request.amount_paise
    attempt.refund_order_number = request.order_number
    attempt.status = "refund_pending"
    record_status(session, attempt, "queued")
    await session.commit()
    await session.refresh(attempt, attribute_names=["events"])
    return summary(attempt)


async def refund_statuses(session: AsyncSession, case_ids: list[uuid.UUID]) -> list[dict[str, object]]:
    attempts = await session.scalars(
        select(PaymentAttempt).where(PaymentAttempt.refund_case_id.in_(case_ids))
    )
    return [summary(attempt) for attempt in attempts]


def apply_receipt(session: AsyncSession, attempt: PaymentAttempt, receipt: dict) -> None:
    refund_id = receipt.get("id")
    if (
        not isinstance(refund_id, str)
        or (attempt.refund_id and attempt.refund_id != refund_id)
        or receipt.get("payment_id") != attempt.gateway_payment_id
        or receipt.get("amount") != refund_amount(attempt)
        or receipt.get("status") not in {"pending", "processed", "failed"}
    ):
        raise GatewayError("Razorpay returned an unexpected refund receipt.")
    attempt.refund_id = refund_id
    provider_status = receipt["status"]
    if provider_status == "processed":
        attempt.status = "refunded" if refund_amount(attempt) == attempt.amount_paise else "captured"
    elif provider_status == "failed":
        # A failed refund did not reverse the original capture.
        attempt.status = "captured"
    record_status(session, attempt, provider_status)


async def reconcile_managed(session: AsyncSession, gateway: RazorpayGateway) -> None:
    attempts = await session.scalars(
        select(PaymentAttempt.id)
        .where(PaymentAttempt.managed_refund_status.in_(("queued", "pending")))
        .order_by(PaymentAttempt.updated_at)
        .limit(20)
    )
    for attempt_id in attempts.all():
        attempt = await session.scalar(
            select(PaymentAttempt).where(PaymentAttempt.id == attempt_id)
            .with_for_update(skip_locked=True)
        )
        if attempt is None or attempt.managed_refund_status not in {"queued", "pending"}:
            await session.commit()
            continue
        try:
            if attempt.refund_id:
                receipt = await gateway.fetch_refund(attempt.refund_id)
            else:
                receipt = await gateway.refund_payment(
                    attempt.gateway_payment_id, refund_amount(attempt),
                    str(attempt.refund_case_id), reason="Authorized JebicksonShop after-sales refund",
                )
            apply_receipt(session, attempt, receipt)
        except RefundRejected:
            attempt.status = "captured"
            record_status(session, attempt, "failed")
        except GatewayError:
            logger.warning("Managed refund will be checked again: %s", attempt_id)
        attempt.updated_at = datetime.now(UTC)
        await session.commit()


async def process_refund_webhook(
    session: AsyncSession, gateway: RazorpayGateway, refund_id: str,
) -> None:
    attempt = await session.scalar(
        select(PaymentAttempt).where(PaymentAttempt.refund_id == refund_id).with_for_update()
    )
    if attempt is None or attempt.managed_refund_status != "pending":
        return
    try:
        apply_receipt(session, attempt, await gateway.fetch_refund(refund_id))
    except GatewayError as error:
        raise HTTPException(status_code=503, detail="Refund status could not be verified.") from error
