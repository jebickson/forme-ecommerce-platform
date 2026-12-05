import uuid
from datetime import UTC, datetime
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.email import EmailSender, render_email
from app.models import Notification
from app.schemas import (
    DomainEvent,
    NotificationPage,
    NotificationResponse,
    ReadAllResponse,
    UserContact,
)


class EmailDeliveryError(RuntimeError):
    pass


class NotificationService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def consume_event(
        self,
        event: DomainEvent,
        contact: UserContact | None,
        email_sender: EmailSender,
    ) -> None:
        title, message, subject, cta = _content_for(event)
        data = _safe_event_data(event)
        email_error: Exception | None = None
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
                if row.email_status in {"sent", "disabled"}:
                    return
            else:
                row = Notification(
                    id=uuid.uuid4(),
                    event_id=event.event_id,
                    user_id=event.user_id,
                    event_type=event.event_type,
                    title=title,
                    message=message,
                    data=data,
                    email_status="pending",
                )
                self._session.add(row)
                await self._session.flush()

            recipient = event.email or (contact.email if contact else None)
            first_name = event.first_name or (contact.first_name if contact else "")
            personalized_message = message.format(first_name=first_name or "there")
            row.message = personalized_message
            row.title = title
            row.data = data
            if not recipient or not email_sender.enabled:
                row.email_status = "disabled"
                row.email_error = None
            else:
                row.email_status = "sending"
                row.email_attempts += 1
                try:
                    await email_sender.send(
                        recipient,
                        subject,
                        render_email(title, personalized_message, cta),
                        str(event.event_id),
                    )
                except Exception as error:
                    row.email_status = "failed"
                    row.email_error = type(error).__name__
                    email_error = error
                else:
                    row.email_status = "sent"
                    row.email_error = None
        if email_error is not None:
            raise EmailDeliveryError("Email delivery failed.") from email_error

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
            .where(
                filters,
                Notification.read_at.is_(None),
            )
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
    if event.event_type == "account.registered.v1":
        return (
            "Welcome to Forme",
            (
                "Hello {first_name}, your account is ready. "
                "Discover pieces made for everyday living."
            ),
            "Welcome to Forme",
            f"{settings.storefront_url}/account",
        )
    if event.event_type == "order.confirmed.v1":
        number = event.order_number or "your order"
        return (
            "Order confirmed",
            f"Hello {{first_name}}, {number} is confirmed and awaiting payment.",
            "Your order is confirmed",
            f"{settings.storefront_url}/orders/{event.order_id}",
        )
    if event.event_type == "order.cancelled.v1":
        return (
            "Order cancelled",
            (
                f"Hello {{first_name}}, "
                f"{event.order_number or 'your order'} has been cancelled."
            ),
            "Your order was cancelled",
            f"{settings.storefront_url}/orders/{event.order_id}",
        )
    if event.event_type == "payment.completed.v1":
        return (
            "Payment received",
            (
                f"Hello {{first_name}}, payment for "
                f"{event.order_number or 'your order'} is confirmed."
            ),
            "Payment confirmed",
            f"{settings.storefront_url}/orders/{event.order_id}",
        )
    if event.event_type == "payment.failed.v1":
        return (
            "Payment could not be completed",
            (
                f"Hello {{first_name}}, payment for order {event.order_id} "
                "was not captured. You can try again from your order page."
            ),
            "Payment update",
            f"{settings.storefront_url}/orders/{event.order_id}",
        )
    if event.event_type == "shipment.created.v1":
        return (
            "Your shipment is being prepared",
            (
                f"Hello {{first_name}}, {event.order_number or 'your order'} "
                "is now being prepared for dispatch."
            ),
            "Shipment created",
            f"{settings.storefront_url}/orders/{event.order_id}",
        )
    status_text = event.status or "updated"
    if status_text == "Delivered":
        title = "Your order has been delivered"
        subject = "Delivery complete"
        body = "Hello {first_name}, your Forme order has been delivered."
    else:
        title = "Shipment update"
        subject = "Shipping update"
        body = f"Hello {{first_name}}, your shipment is now {status_text.lower()}."
    return (
        title,
        body,
        subject,
        f"{settings.storefront_url}/orders/{event.order_id}",
    )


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
    return data


def _notification_not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Notification was not found.",
    )
