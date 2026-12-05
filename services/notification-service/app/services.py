import uuid
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256

from fastapi import HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.email import EmailContent, EmailSender, ResendEmailSender, build_email_content
from app.models import EmailDelivery, Notification
from app.schemas import (
    DomainEvent,
    NotificationPage,
    NotificationResponse,
    ReadAllResponse,
    UserContact,
)


class NotificationService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def consume_event(
        self,
        event: DomainEvent,
        contact: UserContact | None,
        email_sender: EmailSender,
        resend_sender: ResendEmailSender,
    ) -> None:
        title, message, subject, cta = _content_for(event)
        data = _safe_event_data(event)
        async with self._session.begin():
            row = await self._session.scalar(
                select(Notification)
                .where(Notification.event_id == event.event_id)
                .with_for_update()
            )
            if row is not None:
                if row.user_id != event.user_id or row.event_type != event.event_type:
                    raise ValueError(
                        "An event ID was reused for different notification data."
                    )
                return

            row = Notification(
                id=uuid.uuid4(),
                event_id=event.event_id,
                user_id=event.user_id,
                event_type=event.event_type,
                title=title,
                message=message,
                data=data,
                email_status="disabled",
            )
            self._session.add(row)
            await self._session.flush()

            recipient = event.email or (contact.email if contact else None)
            first_name = event.first_name or (contact.first_name if contact else "")
            personalized_message = message.format(first_name=first_name or "there")
            row.message = personalized_message
            if recipient is None:
                return

            content = build_email_content(
                subject,
                personalized_message,
                cta,
                data,
            )
            recipient_key = sha256(recipient.strip().casefold().encode()).hexdigest()
            smtp_status = "pending" if email_sender.enabled else "disabled"
            row.email_status = "pending" if email_sender.enabled else "disabled"
            self._session.add(
                EmailDelivery(
                    id=uuid.uuid4(),
                    notification_id=row.id,
                    event_id=event.event_id,
                    user_id=event.user_id,
                    recipient_email=recipient,
                    recipient_key=recipient_key,
                    channel="smtp",
                    status=smtp_status,
                    error_details=None if email_sender.enabled else "smtp_disabled",
                    payload=_email_payload(content),
                )
            )

            suppression_reason = resend_sender.suppression_reason(recipient)
            if suppression_reason is None:
                resend_status = "pending"
            elif suppression_reason in {
                "resend_disabled",
                "resend_api_key_missing",
            }:
                resend_status = "disabled"
            else:
                resend_status = "suppressed"
            self._session.add(
                EmailDelivery(
                    id=uuid.uuid4(),
                    notification_id=row.id,
                    event_id=event.event_id,
                    user_id=event.user_id,
                    recipient_email=recipient,
                    recipient_key=recipient_key,
                    channel="resend",
                    status=resend_status,
                    error_details=suppression_reason,
                    payload=_email_payload(content),
                )
            )

    async def list_for_user(
        self,
        user_id: uuid.UUID,
        offset: int,
        limit: int,
    ) -> NotificationPage:
        filters = Notification.user_id == user_id
        total = await self._session.scalar(
            select(func.count()).select_from(Notification).where(filters)
        )
        unread_count = await self._session.scalar(
            select(func.count())
            .select_from(Notification)
            .where(filters, Notification.read_at.is_(None))
        )
        rows = await self._session.scalars(
            select(Notification)
            .where(filters)
            .order_by(Notification.created_at.desc(), Notification.id.desc())
            .offset(offset)
            .limit(limit)
        )
        return NotificationPage(
            items=[
                NotificationResponse.model_validate(row, from_attributes=True)
                for row in rows.all()
            ],
            total=total or 0,
            unread_count=unread_count or 0,
            offset=offset,
            limit=limit,
        )

    async def unread_count(self, user_id: uuid.UUID) -> int:
        count = await self._session.scalar(
            select(func.count())
            .select_from(Notification)
            .where(
                Notification.user_id == user_id,
                Notification.read_at.is_(None),
            )
        )
        return count or 0

    async def mark_read(
        self,
        user_id: uuid.UUID,
        notification_id: uuid.UUID,
    ) -> NotificationResponse:
        row = await self._session.scalar(
            select(Notification).where(
                Notification.id == notification_id,
                Notification.user_id == user_id,
            )
        )
        if row is None:
            raise _notification_not_found()
        if row.read_at is None:
            row.read_at = datetime.now(UTC)
        return NotificationResponse.model_validate(row, from_attributes=True)

    async def mark_all_read(self, user_id: uuid.UUID) -> ReadAllResponse:
        result = await self._session.execute(
            update(Notification)
            .where(
                Notification.user_id == user_id,
                Notification.read_at.is_(None),
            )
            .values(read_at=datetime.now(UTC))
        )
        return ReadAllResponse(updated_count=result.rowcount or 0)


def _content_for(event: DomainEvent) -> tuple[str, str, str, str]:
    order_url = f"{settings.public_frontend_url.rstrip('/')}/orders/{event.order_id}"
    if event.event_type == "account.registered.v1":
        return (
            "Welcome to Forme",
            (
                "Hello {first_name}, your account is ready. "
                "Discover pieces made for everyday living."
            ),
            "Welcome to Forme",
            f"{settings.public_frontend_url.rstrip('/')}/account",
        )
    if event.event_type == "order.confirmed.v1":
        number = event.order_number or "your order"
        return (
            "Order confirmed",
            f"Hello {{first_name}}, {number} is confirmed and awaiting payment.",
            "Your order is confirmed",
            order_url,
        )
    if event.event_type == "order.cancelled.v1":
        return (
            "Order cancelled",
            (
                f"Hello {{first_name}}, "
                f"{event.order_number or 'your order'} has been cancelled."
            ),
            "Your order was cancelled",
            order_url,
        )
    if event.event_type == "payment.completed.v1":
        return (
            "Payment received",
            (
                f"Hello {{first_name}}, payment for "
                f"{event.order_number or 'your order'} is confirmed."
            ),
            "Payment confirmed",
            order_url,
        )
    if event.event_type == "payment.failed.v1":
        return (
            "Payment could not be completed",
            (
                f"Hello {{first_name}}, payment for "
                f"{event.order_number or 'your order'} was not captured. "
                "You can try again from your order page."
            ),
            "Payment update",
            order_url,
        )
    if event.event_type == "shipment.created.v1":
        return (
            "Your shipment is being prepared",
            (
                f"Hello {{first_name}}, {event.order_number or 'your order'} "
                "is now being prepared for dispatch."
            ),
            "Shipment created",
            order_url,
        )

    status_text = event.status or "updated"
    status_content = {
        "Shipped": (
            "Your order has shipped",
            "Your order is on its way",
            "Hello {first_name}, your Forme order is on its way.",
        ),
        "Out for Delivery": (
            "Your order is out for delivery",
            "Your order is arriving today",
            "Hello {first_name}, your Forme order is out for delivery.",
        ),
        "Delivered": (
            "Your order has been delivered",
            "Delivery complete",
            "Hello {first_name}, your Forme order has been delivered.",
        ),
        "Cancelled": (
            "Shipment cancelled",
            "Shipment update",
            "Hello {first_name}, the shipment for your Forme order was cancelled.",
        ),
    }
    title, subject, body = status_content.get(
        status_text,
        (
            f"Shipment {status_text.lower()}",
            "Shipping update",
            f"Hello {{first_name}}, your shipment is now {status_text.lower()}.",
        ),
    )
    return title, body, subject, order_url


def _safe_event_data(event: DomainEvent) -> dict[str, object]:
    keys = (
        "order_id",
        "order_number",
        "payment_id",
        "shipment_id",
        "tracking_number",
        "status",
        "estimated_delivery_at",
        "note",
        "failure_reason",
    )
    data: dict[str, object] = {}
    for key in keys:
        value = getattr(event, key)
        if value is not None:
            data[key] = value.isoformat() if isinstance(value, datetime) else str(value)
    if event.subtotal is not None:
        data["subtotal"] = str(Decimal(event.subtotal))
        data["currency"] = event.currency or "INR"
    if event.amount_paise is not None:
        data["amount_paise"] = event.amount_paise
        data["currency"] = event.currency or "INR"
    if event.items:
        data["items"] = [item.model_dump(mode="json") for item in event.items]
    if event.shipping_address is not None:
        data["shipping_address"] = {
            key: event.shipping_address[key]
            for key in ("city", "state")
            if event.shipping_address.get(key)
        }
    return data


def _email_payload(content: EmailContent) -> dict[str, str]:
    return {
        "subject": content.subject,
        "html_body": content.html_body,
        "text_body": content.text_body,
    }


def _notification_not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Notification was not found.",
    )
