import uuid
from datetime import UTC, datetime

import pytest
from app.email import render_email
from app.models import Notification
from app.schemas import DomainEvent, UserContact
from app.services import EmailDeliveryError, NotificationService
from fastapi import HTTPException
from sqlalchemy import func, select


class FakeEmailSender:
    enabled = True

    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str, str]] = []

    async def send(
        self,
        recipient: str,
        subject: str,
        html_body: str,
        event_id: str,
    ) -> None:
        self.sent.append((recipient, subject, html_body, event_id))


@pytest.mark.asyncio
async def test_duplicate_event_creates_one_notification_and_one_email(
    notification_context: dict[str, object],
) -> None:
    session = notification_context["db_session"]
    user_id = notification_context["user_id"]
    event = DomainEvent(
        event_id=uuid.uuid4(),
        event_type="account.registered.v1",
        user_id=user_id,
        email="asha@example.test",
        first_name="Asha",
        last_name="Rao",
        occurred_at=datetime.now(UTC),
    )
    sender = FakeEmailSender()
    contact = UserContact(
        email="asha@example.test",
        first_name="Asha",
        last_name="Rao",
    )

    await NotificationService(session).consume_event(event, contact, sender)
    await NotificationService(session).consume_event(event, contact, sender)

    count = await session.scalar(select(func.count()).select_from(Notification))
    notification = await session.scalar(
        select(Notification).where(Notification.event_id == event.event_id)
    )
    assert count == 1
    assert notification is not None
    assert notification.email_status == "sent"
    assert len(sender.sent) == 1
    assert "Hello Asha" in notification.message


@pytest.mark.parametrize(
    ("event_type", "expected_title"),
    [
        ("account.registered.v1", "Welcome to Forme"),
        ("order.confirmed.v1", "Order confirmed"),
        ("order.cancelled.v1", "Order cancelled"),
        ("payment.completed.v1", "Payment received"),
        ("payment.failed.v1", "Payment could not be completed"),
        ("shipment.created.v1", "Your shipment is being prepared"),
        ("shipment.status_changed.v1", "Your order has been delivered"),
    ],
)
async def test_supported_events_create_notifications_and_email(
    notification_context: dict[str, object],
    event_type: str,
    expected_title: str,
) -> None:
    session = notification_context["db_session"]
    user_id = notification_context["user_id"]
    event = DomainEvent(
        event_id=uuid.uuid4(),
        event_type=event_type,
        user_id=user_id,
        email="customer@example.test",
        first_name="Sam",
        order_id=uuid.uuid4(),
        order_number="FORM-TEST-1",
        status="Delivered",
    )
    contact = UserContact(
        email="customer@example.test",
        first_name="Sam",
        last_name="Rao",
    )
    sender = FakeEmailSender()

    await NotificationService(session).consume_event(event, contact, sender)

    notification = await session.scalar(
        select(Notification).where(Notification.event_id == event.event_id)
    )
    assert notification is not None
    assert notification.title == expected_title
    assert len(sender.sent) == 1


@pytest.mark.asyncio
async def test_notification_read_is_scoped_to_owner(
    notification_context: dict[str, object],
) -> None:
    session = notification_context["db_session"]
    owner_id = notification_context["user_id"]
    other_user_id = uuid.uuid4()
    notification = Notification(
        id=uuid.uuid4(),
        event_id=uuid.uuid4(),
        user_id=owner_id,
        event_type="order.confirmed.v1",
        title="Order confirmed",
        message="Your order is confirmed.",
        data={},
        email_status="disabled",
    )
    session.add(notification)
    await session.commit()

    with pytest.raises(HTTPException) as error:
        await NotificationService(session).mark_read(other_user_id, notification.id)
    assert error.value.status_code == 404


@pytest.mark.asyncio
async def test_failed_email_can_retry_without_duplicate_in_app_record(
    notification_context: dict[str, object],
) -> None:
    session = notification_context["db_session"]
    event = DomainEvent(
        event_id=uuid.uuid4(),
        event_type="payment.completed.v1",
        user_id=notification_context["user_id"],
        order_id=uuid.uuid4(),
        order_number="FORM-TEST-1",
        currency="INR",
        subtotal="45.00",
    )
    contact = UserContact(
        email="customer@example.test",
        first_name="Sam",
        last_name="Rao",
    )

    class RetryEmailSender(FakeEmailSender):
        async def send(
            self,
            recipient: str,
            subject: str,
            html_body: str,
            event_id: str,
        ) -> None:
            if not self.sent:
                self.sent.append((recipient, subject, html_body, event_id))
                raise RuntimeError("mailbox unavailable")
            self.sent.append((recipient, subject, html_body, event_id))

    sender = RetryEmailSender()
    with pytest.raises(EmailDeliveryError):
        await NotificationService(session).consume_event(event, contact, sender)
    await NotificationService(session).consume_event(event, contact, sender)

    count = await session.scalar(select(func.count()).select_from(Notification))
    notification = await session.scalar(
        select(Notification).where(Notification.event_id == event.event_id)
    )
    assert count == 1
    assert notification is not None
    assert notification.email_status == "sent"
    assert notification.email_attempts == 2


@pytest.mark.asyncio
async def test_read_and_unread_count_endpoints(
    notification_context: dict[str, object],
) -> None:
    client = notification_context["client"]
    session = notification_context["db_session"]
    notification = Notification(
        id=uuid.uuid4(),
        event_id=uuid.uuid4(),
        user_id=notification_context["user_id"],
        event_type="shipment.created.v1",
        title="Shipment created",
        message="Your shipment is being prepared.",
        data={"tracking_number": "FORME-TEST"},
        email_status="disabled",
    )
    session.add(notification)
    await session.commit()

    listing = await client.get("/notifications")
    marked = await client.patch(f"/notifications/{notification.id}/read")
    unread = await client.get("/notifications/unread-count")

    assert listing.status_code == 200
    assert listing.json()["unread_count"] == 1
    assert marked.status_code == 200
    assert marked.json()["read_at"] is not None
    assert unread.json()["unread_count"] == 0


def test_email_template_escapes_event_content() -> None:
    html = render_email(
        "Order <confirmed>",
        "A customer & their order",
        "https://forme.local/orders/1",
    )
    assert "&lt;confirmed&gt;" in html
    assert "customer &amp; their order" in html
