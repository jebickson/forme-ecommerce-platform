import logging
import uuid
import base64
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.email import (
    BrevoEmailSender,
    EmailContent,
    EmailSender,
    ResendEmailSender,
    build_email_content,
)
from app.models import EmailDelivery, Notification
from shop_resilience import ResilientClient
from app.schemas import (
    BACK_IN_STOCK_EVENT,
    DomainEvent,
    INVENTORY_ADMIN_EVENTS,
    STAFF_SUPPORT_EVENTS,
    NotificationPage,
    NotificationResponse,
    ReadAllResponse,
    UserContact,
)

logger = logging.getLogger(__name__)
DISABLED_EMAIL_REASONS = {
    "brevo_api_key_missing",
    "brevo_disabled",
    "brevo_not_selected",
    "brevo_sender_missing",
    "resend_api_key_missing",
    "resend_disabled",
    "resend_not_selected",
}


class NotificationService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def consume_event(
        self,
        event: DomainEvent,
        contact: UserContact | None,
        email_sender: EmailSender,
        resend_sender: ResendEmailSender,
        brevo_sender: BrevoEmailSender,
    ) -> None:
        title, message, subject, cta = _content_for(event)
        data = _safe_event_data(event)
        attachments: list[dict[str, str]] = []
        if event.event_type in {"invoice.generated.v1", "credit-note.generated.v1"}:
            document_id = event.invoice_id if event.invoice_id else event.credit_note_id
            if document_id is None:
                raise ValueError("Invoice email event has no document reference.")
            document_path = ("invoices" if event.invoice_id else "credit-notes")
            async with ResilientClient(dependency="order-service", timeout=6) as client:
                response = await client.get(
                    f"{settings.order_service_url.rstrip('/')}/internal/{document_path}/{document_id}/pdf",
                    headers={"X-Invoice-Service-Token": settings.invoice_service_token.get_secret_value()},
                )
            response.raise_for_status()
            attachments.append({
                "filename": f"{event.invoice_number or 'invoice'}.pdf",
                "content_type": "application/pdf",
                "content": base64.b64encode(response.content).decode("ascii"),
            })
        async with self._session.begin():
            if self._session.get_bind().dialect.name == "postgresql":
                lock_id = int.from_bytes(event.event_id.bytes[:8], "big", signed=True)
                await self._session.execute(select(func.pg_advisory_xact_lock(lock_id)))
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

            use_registered_contact = event.event_type.startswith("support.ticket.") or event.event_type == BACK_IN_STOCK_EVENT
            recipient = (contact.email if contact else None) if use_registered_contact else (event.email or (contact.email if contact else None))
            first_name = event.first_name or (contact.first_name if contact else "")
            personalized_message = message.replace("{first_name}", first_name or "there", 1)
            row.message = personalized_message
            if recipient is None or event.event_type in STAFF_SUPPORT_EVENTS | INVENTORY_ADMIN_EVENTS or event.event_type == "review.responded.v1":
                return

            content = build_email_content(
                subject,
                personalized_message,
                cta,
                data,
                cta_label=("View product" if event.event_type == BACK_IN_STOCK_EVENT else "View your review" if event.event_type == "review.approved.v1" else "View support request" if event.event_type.startswith("support.ticket.") else "View your order"),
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
                    payload=_email_payload(content, attachments),
                )
            )

            for channel, suppression_reason in (
                ("resend", resend_sender.suppression_reason(recipient)),
                ("brevo", brevo_sender.suppression_reason(recipient)),
            ):
                delivery_status = _provider_delivery_status(suppression_reason)
                if delivery_status == "suppressed":
                    logger.warning(
                        "%s delivery suppressed by sender policy: %s.",
                        channel.title(),
                        suppression_reason,
                        extra={
                            "event_id": str(event.event_id),
                            "channel": channel,
                            "reason": suppression_reason,
                        },
                    )
                self._session.add(
                    EmailDelivery(
                        id=uuid.uuid4(),
                        notification_id=row.id,
                        event_id=event.event_id,
                        user_id=event.user_id,
                        recipient_email=recipient,
                        recipient_key=recipient_key,
                        channel=channel,
                        status=delivery_status,
                        error_details=suppression_reason,
                        payload=_email_payload(content, attachments),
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
    if event.event_type == BACK_IN_STOCK_EVENT:
        url = f"{settings.public_frontend_url.rstrip('/')}/products/{event.product_id}"
        title = "Back in stock"
        return title, f"Hello {{first_name}}, {event.product_name or 'the product you subscribed to'} is available again.", title, url
    if event.event_type in INVENTORY_ADMIN_EVENTS:
        title = "Low stock" if event.available_quantity else "Out of stock"
        message = f"{event.product_name or 'A product'} has {event.available_quantity} available."
        return title, message, title, f"{settings.public_frontend_url.rstrip('/')}/admin/inventory"
    order_url = f"{settings.public_frontend_url.rstrip('/')}/orders/{event.order_id}"
    if event.event_type.startswith("support.ticket."):
        path = "/admin/support" if event.event_type in STAFF_SUPPORT_EVENTS else "/support"
        ticket_url = f"{settings.public_frontend_url.rstrip('/')}{path}"
        if event.ticket_id:
            ticket_url += f"?ticket={event.ticket_id}"
        reference = event.ticket_reference or "your support request"
        details = {
            "support.ticket.created.v1": ("Support request received", f"We received {reference} and will reply as soon as we can."),
            "support.ticket.reply.v1": ("New support reply", f"There is a new reply on {reference}."),
            "support.ticket.resolved.v1": ("Support request resolved", f"Your request {reference} has been marked resolved."),
            "support.ticket.reopened.v1": ("Support request reopened", f"Your request {reference} is open again."),
            "support.ticket.customer_reply.v1": ("Customer replied", f"A customer replied on {reference}."),
            "support.ticket.new.v1": ("New support ticket", f"A customer opened {reference}."),
            "support.ticket.staff_reopened.v1": ("Support ticket reopened", f"{reference} is open again."),
            "support.ticket.assigned.v1": ("Support ticket assigned", f"{reference} was assigned to you."),
            "support.ticket.urgent.v1": ("Urgent support request", f"{reference} needs urgent attention."),
            "support.ticket.closed.v1": ("Support request closed", f"Your request {reference} has been closed."),
            "support.ticket.status_changed.v1": ("Support request updated", f"The status of {reference} changed."),
        }
        title, message = details[event.event_type]
        return title, f"Hello {{first_name}}, {message}", title, ticket_url
    if event.event_type in {"review.approved.v1", "review.responded.v1"}:
        title = ("Your review was published" if event.event_type == "review.approved.v1"
                 else "JebicksonShop responded to your review")
        url = f"{settings.public_frontend_url.rstrip('/')}/products/{event.product_id}#reviews"
        return title, f"Hello {{first_name}}, {title[0].lower() + title[1:]}.", title, url
    if event.event_type == "account.registered.v1":
        return (
            "Welcome to JebicksonShop",
            (
                "Hello {first_name}, your account is ready. "
                "Discover pieces made for everyday living."
            ),
            "Welcome to JebicksonShop",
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
    if event.event_type == "invoice.generated.v1":
        invoice_url = f"{settings.public_frontend_url.rstrip('/')}/account/orders"
        return (
            "Your JebicksonShop invoice is ready",
            f"Hello {{first_name}}, invoice {event.invoice_number or ''} for {event.order_number or 'your order'} is attached.",
            "Your invoice is ready",
            invoice_url,
        )
    if event.event_type == "credit-note.generated.v1":
        return (
            "Your JebicksonShop credit note is ready",
            f"Hello {{first_name}}, credit note {event.credit_note_number or ''} for {event.order_number or 'your order'} is attached.",
            "Your refund credit note is ready",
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

    after_sales = {
        "return.requested.v1": ("Return requested", "We received your return request."),
        "return.approved.v1": ("Return approved", "Your return request was approved."),
        "return.rejected.v1": ("Return rejected", "Your return request was rejected."),
        "refund.initiated.v1": ("Refund initiated", "JebicksonShop authorized your refund for processing."),
        "refund.completed.v1": ("Refund completed", "Razorpay confirmed your refund."),
        "refund.failed.v1": ("Refund failed", "Razorpay could not complete your refund. Please contact JebicksonShop."),
    }
    if event.event_type in after_sales:
        title, message = after_sales[event.event_type]
        return title, f"Hello {{first_name}}, {message} View your order for details.", title, order_url

    status_text = event.status or "updated"
    status_content = {
        "Shipped": (
            "Your order has shipped",
            "Your order is on its way",
            "Hello {first_name}, your JebicksonShop order is on its way.",
        ),
        "Out for Delivery": (
            "Your order is out for delivery",
            "Your order is arriving today",
            "Hello {first_name}, your JebicksonShop order is out for delivery.",
        ),
        "Delivered": (
            "Your order has been delivered",
            "Delivery complete",
            "Hello {first_name}, your JebicksonShop order has been delivered.",
        ),
        "Cancelled": (
            "Shipment cancelled",
            "Shipment update",
            "Hello {first_name}, the shipment for your JebicksonShop order was cancelled.",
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
    if event.event_type == BACK_IN_STOCK_EVENT or event.event_type in INVENTORY_ADMIN_EVENTS:
        return {"product_id": str(event.product_id), "available_quantity": event.available_quantity or 0}
    if event.event_type.startswith("support.ticket."):
        return {
            key: str(value) for key in ("ticket_id", "ticket_reference", "ticket_subject", "status")
            if (value := getattr(event, key)) is not None
        }
    keys = (
        "product_id",
        "order_id",
        "order_number",
        "invoice_number",
        "credit_note_number",
        "payment_id",
        "shipment_id",
        "tracking_number",
        "status",
        "estimated_delivery_at",
        "note",
        "failure_reason",
        "ticket_id",
        "ticket_reference",
    )
    data: dict[str, object] = {}
    for key in keys:
        value = getattr(event, key)
        if value is not None:
            data[key] = value.isoformat() if isinstance(value, datetime) else str(value)
    if event.subtotal is not None:
        data["subtotal"] = str(Decimal(event.subtotal))
        data["currency"] = event.currency or "INR"
    if event.coupon_code and event.discount_amount:
        data["coupon_code"] = event.coupon_code
        data["discount_amount"] = str(event.discount_amount)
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


def _email_payload(content: EmailContent, attachments: list[dict[str, str]] | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "subject": content.subject,
        "html_body": content.html_body,
        "text_body": content.text_body,
    }
    if attachments:
        payload["attachments"] = attachments
    return payload


def _provider_delivery_status(reason: str | None) -> str:
    if reason is None:
        return "pending"
    if reason in DISABLED_EMAIL_REASONS:
        return "disabled"
    return "suppressed"


def _notification_not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Notification was not found.",
    )
