import uuid
from datetime import UTC, datetime

import pytest
import resend
from app.config import settings
from app.email import (
    ResendEmailSender,
    SendReceipt,
    build_email_content,
    render_email,
)
from app.email_worker import EmailDeliveryWorker
from app.models import EmailDelivery, Notification
from app.schemas import DomainEvent, UserContact
from app.services import NotificationService
from fastapi import HTTPException
from pydantic import SecretStr
from resend.exceptions import RateLimitError
from sqlalchemy import func, select


class FakeEmailSender:
    enabled = True

    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str, str, str]] = []

    async def send(
        self,
        recipient: str,
        subject: str,
        html_body: str,
        text_body: str,
        event_id: str,
    ) -> SendReceipt:
        self.sent.append((recipient, subject, html_body, text_body, event_id))
        return SendReceipt("smtp-message-id")


class FakeResendSender(FakeEmailSender):
    def suppression_reason(self, recipient: str) -> str | None:
        if not settings.resend_enabled:
            return "resend_disabled"
        if not settings.resend_api_key:
            return "resend_api_key_missing"
        if settings.resend_from_email.casefold() == "onboarding@resend.dev":
            allowed = (settings.resend_test_recipient or "").casefold()
            if not allowed:
                return "resend_test_recipient_missing"
            if recipient.casefold() != allowed:
                return "resend_test_recipient_mismatch"
        return None

    async def send(
        self,
        recipient: str,
        subject: str,
        html_body: str,
        text_body: str,
        event_id: str,
    ) -> SendReceipt:
        self.sent.append((recipient, subject, html_body, text_body, event_id))
        return SendReceipt("resend-message-id")


def _event(user_id: uuid.UUID, event_type: str = "order.confirmed.v1") -> DomainEvent:
    return DomainEvent(
        event_id=uuid.uuid4(),
        event_type=event_type,
        user_id=user_id,
        email="customer@example.com",
        first_name="Sam",
        order_id=uuid.uuid4(),
        order_number="FORM-TEST-1",
        currency="INR",
        subtotal="45.00",
        items=[
            {
                "product_name": "Oak side table",
                "quantity": 2,
                "unit_price": "22.50",
                "line_subtotal": "45.00",
            }
        ],
    )


@pytest.mark.asyncio
async def test_duplicate_event_creates_one_notification_and_one_delivery_per_channel(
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

    resend_sender = FakeResendSender()
    await NotificationService(session).consume_event(
        event,
        contact,
        sender,
        resend_sender,
    )
    await NotificationService(session).consume_event(
        event,
        contact,
        sender,
        resend_sender,
    )

    count = await session.scalar(select(func.count()).select_from(Notification))
    delivery_count = await session.scalar(
        select(func.count()).select_from(EmailDelivery)
    )
    notification = await session.scalar(
        select(Notification).where(Notification.event_id == event.event_id)
    )
    assert count == 1
    assert delivery_count == 2
    assert notification is not None
    assert notification.email_status == "pending"
    assert sender.sent == []
    resend_delivery = await session.scalar(
        select(EmailDelivery).where(
            EmailDelivery.event_id == event.event_id,
            EmailDelivery.channel == "resend",
        )
    )
    assert resend_delivery is not None
    assert resend_delivery.status == "disabled"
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
    event = _event(user_id, event_type)
    event.status = "Delivered"
    contact = UserContact(
        email="customer@example.test",
        first_name="Sam",
        last_name="Rao",
    )
    sender = FakeEmailSender()

    await NotificationService(session).consume_event(
        event,
        contact,
        sender,
        FakeResendSender(),
    )

    notification = await session.scalar(
        select(Notification).where(Notification.event_id == event.event_id)
    )
    assert notification is not None
    assert notification.title == expected_title
    assert sender.sent == []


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
async def test_email_worker_sends_independent_channels_and_tracks_acceptance(
    notification_context: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = notification_context["db_session"]
    event = _event(notification_context["user_id"], "payment.completed.v1")
    contact = UserContact(
        email="customer@example.test",
        first_name="Sam",
        last_name="Rao",
    )

    monkeypatch.setattr(settings, "smtp_host", "mailpit")
    monkeypatch.setattr(settings, "resend_enabled", True)
    monkeypatch.setattr(settings, "resend_api_key", SecretStr("mocked-key"))
    monkeypatch.setattr(settings, "resend_test_recipient", "customer@example.com")
    smtp_sender = FakeEmailSender()
    resend_sender = FakeResendSender()
    await NotificationService(session).consume_event(
        event,
        contact,
        smtp_sender,
        resend_sender,
    )

    worker = EmailDeliveryWorker(
        smtp_sender,
        resend_sender,
        session_factory=notification_context["session_factory"],
    )
    assert await worker.run_once() == 2
    deliveries = list(
        (
            await session.scalars(
                select(EmailDelivery).where(EmailDelivery.event_id == event.event_id)
            )
        ).all()
    )
    notification = await session.scalar(
        select(Notification).where(Notification.event_id == event.event_id)
    )
    assert {delivery.channel: delivery.status for delivery in deliveries} == {
        "smtp": "accepted",
        "resend": "accepted",
    }
    assert {delivery.provider_message_id for delivery in deliveries} == {
        "smtp-message-id",
        "resend-message-id",
    }
    assert notification is not None
    assert notification.email_status == "sent"
    assert notification.email_attempts == 1
    assert len(smtp_sender.sent) == 1
    assert len(resend_sender.sent) == 1
    assert "Oak side table × 2" in smtp_sender.sent[0][3]


@pytest.mark.asyncio
async def test_resend_failure_is_retried_without_blocking_smtp_or_inbox(
    notification_context: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = notification_context["db_session"]
    event = _event(notification_context["user_id"], "payment.completed.v1")
    monkeypatch.setattr(settings, "smtp_host", "mailpit")
    monkeypatch.setattr(settings, "resend_enabled", True)
    monkeypatch.setattr(settings, "resend_api_key", SecretStr("mocked-key"))
    monkeypatch.setattr(settings, "resend_test_recipient", "customer@example.com")
    smtp_sender = FakeEmailSender()

    class RateLimitedResend(FakeResendSender):
        async def send(
            self,
            recipient: str,
            subject: str,
            html_body: str,
            text_body: str,
            event_id: str,
        ) -> SendReceipt:
            raise RateLimitError(
                "provider response contains private request information",
                "rate_limit_exceeded",
                429,
            )

    resend_sender = RateLimitedResend()
    await NotificationService(session).consume_event(
        event,
        UserContact(
            email="customer@example.com",
            first_name="Sam",
            last_name="Rao",
        ),
        smtp_sender,
        resend_sender,
    )
    worker = EmailDeliveryWorker(
        smtp_sender,
        resend_sender,
        session_factory=notification_context["session_factory"],
    )

    assert await worker.run_once() == 2
    deliveries = list(
        (
            await session.scalars(
                select(EmailDelivery).where(EmailDelivery.event_id == event.event_id)
            )
        ).all()
    )
    by_channel = {delivery.channel: delivery for delivery in deliveries}
    notification = await session.scalar(
        select(Notification).where(Notification.event_id == event.event_id)
    )
    assert by_channel["smtp"].status == "accepted"
    assert by_channel["resend"].status == "retrying"
    assert by_channel["resend"].retry_count == 1
    assert by_channel["resend"].error_details == ("resend:429:rate_limit_exceeded")
    assert "private" not in by_channel["resend"].error_details
    assert notification is not None
    assert notification.email_status == "sent"
    assert await worker.run_once() == 0


@pytest.mark.asyncio
async def test_resend_default_sender_restricts_recipient_and_missing_key_is_safe(
    notification_context: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "resend_enabled", True)
    monkeypatch.setattr(settings, "resend_from_email", "onboarding@resend.dev")
    monkeypatch.setattr(settings, "resend_test_recipient", "permitted@example.com")
    sender = ResendEmailSender()
    monkeypatch.setattr(settings, "resend_api_key", None)
    assert sender.suppression_reason("permitted@example.com") == (
        "resend_api_key_missing"
    )
    permitted_event = _event(notification_context["user_id"])
    permitted_event.email = "permitted@example.com"
    await NotificationService(notification_context["db_session"]).consume_event(
        permitted_event,
        None,
        FakeEmailSender(),
        sender,
    )
    missing_key_delivery = await notification_context["db_session"].scalar(
        select(EmailDelivery).where(
            EmailDelivery.event_id == permitted_event.event_id,
            EmailDelivery.channel == "resend",
        )
    )
    assert missing_key_delivery is not None
    assert missing_key_delivery.status == "disabled"
    assert missing_key_delivery.error_details == "resend_api_key_missing"
    await notification_context["db_session"].commit()

    monkeypatch.setattr(settings, "resend_api_key", SecretStr("mocked-key"))
    assert sender.suppression_reason("other@example.com") == (
        "resend_test_recipient_mismatch"
    )
    assert sender.suppression_reason("permitted@example.com") is None

    event = _event(notification_context["user_id"])
    event.email = "other@example.com"
    session = notification_context["db_session"]
    await NotificationService(session).consume_event(
        event,
        None,
        FakeEmailSender(),
        sender,
    )
    row = await session.scalar(
        select(EmailDelivery).where(
            EmailDelivery.event_id == event.event_id,
            EmailDelivery.channel == "resend",
        )
    )
    assert row is not None
    assert row.status == "suppressed"
    assert row.recipient_email == "other@example.com"


def test_email_template_renders_order_details_and_escapes_dynamic_content() -> None:
    content = build_email_content(
        "Order confirmed",
        "Hello Asha & team, the order <FORME-1> is confirmed.",
        "https://shop.example.com/orders/FORME-1",
        {
            "order_number": "FORME-1",
            "subtotal": "2450.50",
            "currency": "INR",
            "items": [
                {
                    "product_name": "Oak <side> table",
                    "quantity": 2,
                    "unit_price": "1225.25",
                    "line_subtotal": "2450.50",
                }
            ],
        },
    )
    assert "₹2,450.50" in content.html_body
    assert "₹2,450.50" in content.text_body
    assert "Oak &lt;side&gt; table × 2" in content.html_body
    assert "Hello Asha &amp; team" in content.html_body
    assert 'href="https://shop.example.com/orders/FORME-1"' in content.html_body
    assert "FORME-1" in content.text_body


@pytest.mark.asyncio
async def test_resend_sdk_uses_mocked_response_and_idempotency_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "resend_enabled", True)
    monkeypatch.setattr(settings, "resend_api_key", SecretStr("mocked-key"))
    monkeypatch.setattr(settings, "resend_test_recipient", "synthetic@example.com")
    sender = ResendEmailSender()
    calls: list[tuple[dict[str, object], dict[str, object]]] = []

    def fake_send(
        params: dict[str, object], options: dict[str, object]
    ) -> dict[str, str]:
        calls.append((params, options))
        return {"id": "resend-message-123"}

    monkeypatch.setattr(resend.Emails, "send", staticmethod(fake_send))
    result = await sender.send(
        "synthetic@example.com",
        "Test email",
        "<p>Synthetic test</p>",
        "Synthetic test",
        str(uuid.uuid4()),
    )
    assert result.provider_message_id == "resend-message-123"
    assert calls[0][0]["to"] == ["synthetic@example.com"]
    assert calls[0][0]["html"] == "<p>Synthetic test</p>"
    assert calls[0][0]["text"] == "Synthetic test"
    assert calls[0][1]["idempotency_key"].startswith("forme-email/")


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
