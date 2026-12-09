import hashlib
import json
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.gateway import verify_webhook_signature
from app.managed_refunds import process_refund_webhook
from app.models import WebhookEvent
from app.routers.payments import PaymentServiceDep

router = APIRouter(prefix="/webhooks", tags=["Razorpay Webhooks"])


@router.post(
    "/razorpay",
    status_code=status.HTTP_200_OK,
    summary="Receive signed Razorpay webhook events",
)
async def razorpay_webhook(
    request: Request,
    service: PaymentServiceDep,
    session: Annotated[AsyncSession, Depends(get_db)],
    signature: Annotated[
        str | None,
        Header(alias="X-Razorpay-Signature"),
    ] = None,
    event_id_header: Annotated[
        str | None,
        Header(alias="X-Razorpay-Event-Id"),
    ] = None,
) -> dict[str, str]:
    secret = settings.razorpay_webhook_secret
    if secret is None:
        raise HTTPException(
            status_code=503,
            detail="Razorpay webhooks are not configured.",
        )
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 1_000_000:
            raise HTTPException(status_code=413, detail="Webhook payload is too large.")
        body.extend(chunk)
    raw_body = bytes(body)
    if signature is None or not verify_webhook_signature(
        raw_body,
        signature,
        secret.get_secret_value(),
    ):
        raise HTTPException(status_code=400, detail="Invalid webhook signature.")
    try:
        payload: Any = json.loads(raw_body)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise HTTPException(status_code=400, detail="Invalid webhook payload.") from error
    if not isinstance(payload, dict) or not isinstance(payload.get("event"), str):
        raise HTTPException(status_code=400, detail="Invalid webhook event.")

    event_type = payload["event"]
    if len(event_type) > 80 or (event_id_header and len(event_id_header) > 64):
        raise HTTPException(status_code=400, detail="Invalid webhook event ID.")
    # Only the raw body is covered by Razorpay's HMAC. Keep recognizing
    # records created with the previous provider-header key during upgrades.
    event_id = hashlib.sha256(raw_body).hexdigest()
    if event_id_header:
        prior = await session.scalar(select(WebhookEvent.id).where(
            WebhookEvent.event_id == event_id_header, WebhookEvent.processed_at.is_not(None),
        ))
        if prior is not None:
            return {"status": "duplicate"}
    webhook = await session.scalar(
        select(WebhookEvent).where(WebhookEvent.event_id == event_id)
    )
    if webhook is not None and webhook.processed_at is not None:
        return {"status": "duplicate"}
    if webhook is None:
        webhook = WebhookEvent(event_id=event_id, event_type=event_type)
        session.add(webhook)
        try:
            await session.commit()
        except IntegrityError:
            await session.rollback()
            webhook = await session.scalar(
                select(WebhookEvent).where(WebhookEvent.event_id == event_id)
            )
            if webhook is None:
                raise
            if webhook.processed_at is not None:
                return {"status": "duplicate"}

    if event_type in {"payment.captured", "payment.failed"}:
        payment_entity = _entity(payload, "payment")
        if payment_entity is None:
            raise HTTPException(status_code=400, detail="Webhook payment data is missing.")
        gateway_order_id = payment_entity.get("order_id")
        gateway_payment_id = payment_entity.get("id")
        if not isinstance(gateway_order_id, str) or not isinstance(
            gateway_payment_id,
            str,
        ):
            raise HTTPException(status_code=400, detail="Webhook payment data is invalid.")
        await service.process_webhook_payment(
            gateway_order_id,
            gateway_payment_id,
            event_type,
        )

    if event_type in {"refund.created", "refund.processed", "refund.failed"}:
        refund = _entity(payload, "refund")
        refund_id = refund.get("id") if refund else None
        if not isinstance(refund_id, str) or len(refund_id) > 64:
            raise HTTPException(status_code=400, detail="Webhook refund data is invalid.")
        await process_refund_webhook(session, request.app.state.razorpay_gateway, refund_id)

    webhook.processed_at = datetime.now(UTC)
    await session.commit()
    return {"status": "processed"}


def _entity(payload: dict[str, Any], resource: str) -> dict[str, Any] | None:
    data = payload.get("payload")
    if not isinstance(data, dict):
        return None
    item = data.get(resource)
    if not isinstance(item, dict):
        return None
    entity = item.get("entity")
    return entity if isinstance(entity, dict) else None
