import uuid
import os
from datetime import UTC, datetime
from typing import Self

import httpx
import aio_pika
import pytest
import resend
from app.config import settings
from app.config import rabbitmq_url
from app.consumer import NotificationEventConsumer
from app.email import (
    BrevoAPIError,
    BrevoEmailSender,
    EmailAttachment,
    ResendEmailSender,
    SendReceipt,
    build_email_content,
    render_email,
    retryable_email_error,
    sanitized_error,
)
from app.email_worker import EmailDeliveryWorker
from app.models import EmailDelivery, Notification
from app.schemas import DomainEvent, UserContact
from app.services import NotificationService
from fastapi import HTTPException
from pydantic import SecretStr
from resend.exceptions import RateLimitError
from sqlalchemy import func, select


def test_coupon_order_confirmation_shows_discount_and_payable_total():
    content = build_email_content("Order confirmed", "Your order is ready for payment.",
                                  "http://localhost:3000/orders/test",
                                  {"coupon_code": "SAVE20", "discount_amount": "40.00", "subtotal": "211.00"})
    assert "Coupon SAVE20" in content.html_body
    assert "40.00" in content.text_body
    assert "211.00" in content.text_body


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


@pytest.mark.asyncio
async def test_inventory_alerts_use_authorized_recipients_and_deduplicate(notification_context, monkeypatch):
    customer, admin = notification_context["user_id"], uuid.uuid4()
    product = uuid.uuid4()

    class Contacts:
        async def get_contact(self, user_id, *, active_only=False):
            assert user_id == customer and active_only
            return UserContact(email="registered@example.test", first_name="Sam", last_name="Test")

        async def inventory_recipients(self):
            return {admin}

    class Delivery:
        def __init__(self, event_type, **fields):
            import json
            self.message_id = str(uuid.uuid4())
            self.type = event_type
            self.body = json.dumps({
                "event_id": self.message_id, "event_type": event_type, "product_id": str(product),
                "product_name": "Desk {edition}", **fields,
            }).encode()
            self.acknowledged = False

        async def ack(self):
            self.acknowledged = True

    monkeypatch.setattr("app.consumer.AsyncSessionLocal", notification_context["session_factory"])
    monkeypatch.setattr(settings, "email_provider", "brevo")
    monkeypatch.setattr(settings, "brevo_enabled", True)
    monkeypatch.setattr(settings, "brevo_api_key", SecretStr("mock-key"))
    monkeypatch.setattr(settings, "brevo_sender_email", "shop@example.test")
    monkeypatch.setattr(settings, "brevo_test_recipient", None)
    consumer = NotificationEventConsumer(Contacts(), FakeEmailSender(), FakeResendSender(), FakeBrevoSender())
    customer_event = Delivery("inventory.product.back_in_stock.v1", user_id=str(customer), available_quantity=4, email="ignored@example.test")
    admin_event = Delivery("inventory.product.low_stock.v1", available_quantity=2, email="ignored@example.test")
    for message in (customer_event, admin_event, customer_event, admin_event):
        await consumer._process_message(message)
        assert message.acknowledged
    session = notification_context["db_session"]
    entries = list(await session.scalars(select(Notification)))
    assert {(n.user_id, n.title) for n in entries} == {(customer, "Back in stock"), (admin, "Low stock")}
    assert len(entries) == 2
    emails = list(await session.scalars(select(EmailDelivery).where(EmailDelivery.channel == "brevo")))
    assert len(emails) == 1
    assert emails[0].recipient_email == "registered@example.test"
    assert emails[0].status == "pending"
    assert f"/products/{product}" in emails[0].payload["html_body"]


@pytest.mark.asyncio
@pytest.mark.skipif(os.getenv("SUPPORT_NOTIFICATION_BROKER_TEST") != "1", reason="requires Docker RabbitMQ")
async def test_support_events_cross_rabbitmq_and_create_scoped_notifications(notification_context, monkeypatch):
    customer = notification_context["user_id"]
    staff = uuid.uuid4()
    ticket_id = uuid.uuid4()
    contact = UserContact(email="registered@example.test", first_name="Sam", last_name="Test")

    class Contacts:
        async def get_contact(self, user_id):
            assert user_id == customer
            return contact

        async def support_recipients(self, assigned_to, exclude):
            assert exclude == customer
            return {staff}

    monkeypatch.setattr("app.consumer.AsyncSessionLocal", notification_context["session_factory"])
    monkeypatch.setattr(settings, "email_provider", "brevo")
    monkeypatch.setattr(settings, "brevo_enabled", True)
    monkeypatch.setattr(settings, "brevo_api_key", SecretStr("mock-key"))
    monkeypatch.setattr(settings, "brevo_sender_email", "shop@example.test")
    monkeypatch.setattr(settings, "brevo_test_recipient", None)
    brevo = FakeBrevoSender()
    consumer = NotificationEventConsumer(Contacts(), FakeEmailSender(), FakeResendSender(), brevo)
    conn = await aio_pika.connect(rabbitmq_url(), timeout=5)
    async with conn:
        channel = await conn.channel(on_return_raises=True)
        name = f"forme.notification.support-test.{uuid.uuid4()}"
        exchange = await channel.declare_exchange(name, aio_pika.ExchangeType.TOPIC, auto_delete=True)
        queue = await channel.declare_queue(name, exclusive=True, auto_delete=True)
        await queue.bind(exchange, "support.ticket.#")
        for action, is_staff in (
            ("created", False), ("reply", False), ("resolved", False),
            ("reopened", False), ("customer_reply", True), ("new", True),
        ):
            event = DomainEvent(
                event_id=uuid.uuid4(), event_type=f"support.ticket.{action}.v1",
                user_id=customer, ticket_id=ticket_id, ticket_reference="SUP-TEST",
                ticket_subject="Support regression", status="Open", support_staff=is_staff,
                note="private legacy note",
            )
            for _ in range(2):
                await exchange.publish(aio_pika.Message(
                    body=event.model_dump_json().encode(), message_id=str(event.event_id), type=event.event_type,
                ), routing_key=event.event_type)
                await consumer._process_message(await queue.get(timeout=5))

    session = notification_context["db_session"]
    records = list(await session.scalars(select(Notification)))
    assert len(records) == 6
    assert sum(row.user_id == staff for row in records) == 2
    assert all("note" not in row.data and row.data["ticket_id"] == str(ticket_id) for row in records)
    deliveries = list(await session.scalars(select(EmailDelivery).where(EmailDelivery.channel == "brevo")))
    assert len(deliveries) == 4
    assert all(row.recipient_email == contact.email and row.status == "pending" for row in deliveries)
    assert all(f"/support?ticket={ticket_id}" in row.payload["html_body"] for row in deliveries)
    assert all("private legacy note" not in row.payload["html_body"] for row in deliveries)
    await session.rollback()
    worker = EmailDeliveryWorker(FakeEmailSender(), FakeResendSender(), brevo, notification_context["session_factory"])
    await worker.run_once()
    assert len(brevo.sent) == 4
    assert all(send[0] == contact.email for send in brevo.sent)
    accepted = await session.scalar(select(func.count()).select_from(EmailDelivery).where(
        EmailDelivery.channel == "brevo", EmailDelivery.status == "accepted",
    ))
    assert accepted == 4


class FakeResendSender(FakeEmailSender):
    def suppression_reason(self, recipient: str) -> str | None:
        if settings.email_provider != "resend":
            return "resend_not_selected"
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


class FakeBrevoSender(FakeEmailSender):
    def suppression_reason(self, recipient: str) -> str | None:
        if settings.email_provider != "brevo":
            return "brevo_not_selected"
        if not settings.brevo_enabled:
            return "brevo_disabled"
        if not settings.brevo_api_key:
            return "brevo_api_key_missing"
        if not settings.brevo_sender_email:
            return "brevo_sender_missing"
        allowed = (settings.brevo_test_recipient or "").strip().casefold()
        if allowed and recipient.strip().casefold() != allowed:
            return "brevo_test_recipient_mismatch"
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
        return SendReceipt("brevo-message-id")


class FakeBrevoResponse:
    def __init__(self, status_code: int, body: dict[str, str]) -> None:
        self.status_code = status_code
        self._body = body
        self.is_error = status_code >= 400

    def json(self) -> dict[str, str]:
        return self._body


def _mock_brevo_client(
    monkeypatch: pytest.MonkeyPatch,
    result: FakeBrevoResponse | Exception,
) -> list[dict[str, object]]:
    calls: list[dict[str, object]] = []

    class MockAsyncClient:
        def __init__(self, *, timeout: float) -> None:
            calls.append({"timeout": timeout})

        async def __aenter__(self) -> Self:
            return self

        async def __aexit__(self, *args: object) -> None:
            return None

        async def post(
            self,
            url: str,
            *,
            headers: dict[str, str],
            json: dict[str, object],
        ) -> FakeBrevoResponse:
            calls.append({"url": url, "headers": headers, "json": json})
            if isinstance(result, Exception):
                raise result
            return result

    monkeypatch.setattr(httpx, "AsyncClient", MockAsyncClient)
    return calls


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
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "email_provider", "smtp")
    monkeypatch.setattr(settings, "resend_enabled", False)
    monkeypatch.setattr(settings, "brevo_enabled", False)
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
    brevo_sender = FakeBrevoSender()
    await NotificationService(session).consume_event(
        event,
        contact,
        sender,
        resend_sender,
        brevo_sender,
    )
    await NotificationService(session).consume_event(
        event,
        contact,
        sender,
        resend_sender,
        brevo_sender,
    )

    count = await session.scalar(select(func.count()).select_from(Notification))
    delivery_count = await session.scalar(
        select(func.count()).select_from(EmailDelivery)
    )
    notification = await session.scalar(
        select(Notification).where(Notification.event_id == event.event_id)
    )
    assert count == 1
    assert delivery_count == 3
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
    brevo_delivery = await session.scalar(
        select(EmailDelivery).where(
            EmailDelivery.event_id == event.event_id,
            EmailDelivery.channel == "brevo",
        )
    )
    assert brevo_delivery is not None
    assert brevo_delivery.status == "disabled"
    assert "Hello Asha" in notification.message


@pytest.mark.parametrize(
    ("event_type", "expected_title"),
    [
        ("account.registered.v1", "Welcome to JebicksonShop"),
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
        FakeBrevoSender(),
    )

    notification = await session.scalar(
        select(Notification).where(Notification.event_id == event.event_id)
    )
    assert notification is not None
    assert notification.title == expected_title
    assert sender.sent == []


@pytest.mark.asyncio
@pytest.mark.parametrize("event_type", [
    "order.cancelled.v1", "return.requested.v1", "return.approved.v1", "return.rejected.v1",
    "refund.initiated.v1", "refund.completed.v1", "refund.failed.v1",
])
async def test_after_sales_queues_registered_customer_brevo_and_inbox(notification_context, monkeypatch, event_type):
    session = notification_context["db_session"]
    monkeypatch.setattr(settings, "email_provider", "brevo")
    monkeypatch.setattr(settings, "brevo_enabled", True)
    monkeypatch.setattr(settings, "brevo_api_key", SecretStr("fake-after-sales-key"))
    monkeypatch.setattr(settings, "brevo_sender_email", "shop@example.test")
    monkeypatch.setattr(settings, "brevo_test_recipient", None)
    event = _event(notification_context["user_id"], event_type).model_copy(update={"email": None, "first_name": None})
    contact = UserContact(email="registered@example.test", first_name="Sam", last_name="Test")
    service = NotificationService(session)
    for _ in range(2):
        await service.consume_event(event, contact, FakeEmailSender(), FakeResendSender(), FakeBrevoSender())
    inbox = list(await session.scalars(select(Notification).where(Notification.event_id == event.event_id)))
    assert len(inbox) == 1 and inbox[0].user_id == event.user_id
    deliveries = list(await session.scalars(select(EmailDelivery).where(
        EmailDelivery.event_id == event.event_id, EmailDelivery.channel == "brevo",
    )))
    assert len(deliveries) == 1
    assert deliveries[0].recipient_email == contact.email and deliveries[0].status == "pending"


@pytest.mark.asyncio
async def test_review_notifications_send_only_approval_email(notification_context, monkeypatch):
    session = notification_context["db_session"]
    monkeypatch.setattr(settings, "email_provider", "brevo")
    monkeypatch.setattr(settings, "brevo_enabled", True)
    monkeypatch.setattr(settings, "brevo_api_key", SecretStr("fake-review-key"))
    monkeypatch.setattr(settings, "brevo_sender_email", "shop@example.test")
    monkeypatch.setattr(settings, "brevo_test_recipient", None)
    product_id = uuid.uuid4()
    contact = UserContact(email="shopper@example.test", first_name="Sam", last_name="Test")
    service = NotificationService(session)
    for event_type in ("review.approved.v1", "review.responded.v1"):
        event = DomainEvent(event_id=uuid.uuid4(), event_type=event_type,
                            user_id=notification_context["user_id"], product_id=product_id)
        for _ in range(2):
            await service.consume_event(event, contact, FakeEmailSender(), FakeResendSender(), FakeBrevoSender())
        notification = await session.scalar(select(Notification).where(Notification.event_id == event.event_id))
        deliveries = list(await session.scalars(select(EmailDelivery).where(EmailDelivery.event_id == event.event_id)))
        assert notification.data["product_id"] == str(product_id)
        if event_type == "review.approved.v1":
            brevo, = [delivery for delivery in deliveries if delivery.channel == "brevo"]
            assert brevo.status == "pending"
            assert f"/products/{product_id}#reviews" in brevo.payload["html_body"]
        else:
            assert deliveries == []
        await session.rollback()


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
    monkeypatch.setattr(settings, "email_provider", "resend")
    monkeypatch.setattr(settings, "resend_enabled", True)
    monkeypatch.setattr(settings, "resend_api_key", SecretStr("mocked-key"))
    monkeypatch.setattr(settings, "resend_test_recipient", "customer@example.com")
    monkeypatch.setattr(settings, "brevo_enabled", False)
    smtp_sender = FakeEmailSender()
    resend_sender = FakeResendSender()
    brevo_sender = FakeBrevoSender()
    await NotificationService(session).consume_event(
        event,
        contact,
        smtp_sender,
        resend_sender,
        brevo_sender,
    )

    worker = EmailDeliveryWorker(
        smtp_sender,
        resend_sender,
        brevo_sender,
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
        "brevo": "disabled",
    }
    assert {
        delivery.provider_message_id
        for delivery in deliveries
        if delivery.status == "accepted"
    } == {
        "smtp-message-id",
        "resend-message-id",
    }
    assert notification is not None
    assert notification.email_status == "sent"
    assert notification.email_attempts == 1
    assert len(smtp_sender.sent) == 1
    assert len(resend_sender.sent) == 1
    assert brevo_sender.sent == []
    assert "Oak side table × 2" in smtp_sender.sent[0][3]


@pytest.mark.asyncio
async def test_resend_failure_is_retried_without_blocking_smtp_or_inbox(
    notification_context: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = notification_context["db_session"]
    event = _event(notification_context["user_id"], "payment.completed.v1")
    monkeypatch.setattr(settings, "email_provider", "resend")
    monkeypatch.setattr(settings, "smtp_host", "mailpit")
    monkeypatch.setattr(settings, "resend_enabled", True)
    monkeypatch.setattr(settings, "resend_api_key", SecretStr("mocked-key"))
    monkeypatch.setattr(settings, "resend_test_recipient", "customer@example.com")
    monkeypatch.setattr(settings, "brevo_enabled", False)
    smtp_sender = FakeEmailSender()
    brevo_sender = FakeBrevoSender()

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
        brevo_sender,
    )
    worker = EmailDeliveryWorker(
        smtp_sender,
        resend_sender,
        brevo_sender,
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
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr(settings, "email_provider", "resend")
    monkeypatch.setattr(settings, "brevo_enabled", False)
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
        FakeBrevoSender(),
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
        FakeBrevoSender(),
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
    assert "resend_test_recipient_mismatch" in caplog.text
    assert "other@example.com" not in caplog.text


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
    monkeypatch.setattr(settings, "email_provider", "resend")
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
async def test_brevo_sender_posts_forme_email_and_returns_message_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "email_provider", "brevo")
    monkeypatch.setattr(settings, "brevo_enabled", True)
    monkeypatch.setattr(settings, "brevo_api_key", SecretStr("mocked-brevo-key"))
    monkeypatch.setattr(settings, "brevo_sender_email", "sender@example.test")
    monkeypatch.setattr(settings, "brevo_sender_name", "JebicksonShop")
    monkeypatch.setattr(settings, "brevo_test_recipient", "buyer@example.test")
    calls = _mock_brevo_client(
        monkeypatch,
        FakeBrevoResponse(201, {"messageId": "brevo-message-201"}),
    )

    result = await BrevoEmailSender().send(
        "buyer@example.test",
        "Order confirmed",
        "<p>JebicksonShop order confirmed</p>",
        "JebicksonShop order confirmed",
        str(uuid.uuid4()),
    )

    assert result.provider_message_id == "brevo-message-201"
    assert calls[1]["url"] == "https://api.brevo.com/v3/smtp/email"
    assert calls[1]["headers"]["api-key"] == "mocked-brevo-key"
    assert calls[1]["json"]["sender"] == {
        "email": "sender@example.test",
        "name": "JebicksonShop",
    }
    assert calls[1]["json"]["to"] == [{"email": "buyer@example.test"}]
    assert calls[1]["json"]["htmlContent"] == "<p>JebicksonShop order confirmed</p>"
    assert calls[1]["json"]["textContent"] == "JebicksonShop order confirmed"


@pytest.mark.asyncio
async def test_invoice_event_persists_pdf_attachment_for_retryable_email(notification_context, monkeypatch):
    from app import services as notification_services

    class MockResponse:
        content = b"%PDF-mocked-invoice"
        def raise_for_status(self):
            return None

    class MockClient:
        def __init__(self, *args, **kwargs):
            self.request = None
        async def __aenter__(self):
            return self
        async def __aexit__(self, *args):
            return None
        async def get(self, url, headers):
            self.request = (url, headers)
            return MockResponse()

    monkeypatch.setattr(notification_services.httpx, "AsyncClient", MockClient)
    user_id = notification_context["user_id"]
    invoice_id = uuid.uuid4()
    event = DomainEvent(event_id=uuid.uuid4(), event_type="invoice.generated.v1", user_id=user_id,
                        order_id=uuid.uuid4(), order_number="JBS-ORDER-1", invoice_id=invoice_id,
                        invoice_number="JBS-2026-TEST", currency="INR", amount_paise=21000)
    await NotificationService(notification_context["db_session"]).consume_event(
        event, UserContact(email="registered@example.test", first_name="Asha", last_name="Rao"),
        FakeEmailSender(), FakeResendSender(), FakeBrevoSender())
    rows = await notification_context["db_session"].scalars(select(EmailDelivery).where(EmailDelivery.event_id == event.event_id))
    deliveries = rows.all()
    assert len(deliveries) == 3
    assert all(row.recipient_email == "registered@example.test" for row in deliveries)
    assert all(row.payload["attachments"][0]["filename"] == "JBS-2026-TEST.pdf" for row in deliveries)
    assert all("JVBERi1tb2NrZWQtaW52b2ljZQ==" == row.payload["attachments"][0]["content"] for row in deliveries)


@pytest.mark.asyncio
async def test_brevo_invoice_attachment_is_encoded_for_provider(monkeypatch):
    monkeypatch.setattr(settings, "email_provider", "brevo")
    monkeypatch.setattr(settings, "brevo_enabled", True)
    monkeypatch.setattr(settings, "brevo_api_key", SecretStr("mocked-brevo-key"))
    monkeypatch.setattr(settings, "brevo_sender_email", "sender@example.test")
    monkeypatch.setattr(settings, "brevo_test_recipient", "buyer@example.test")
    calls = _mock_brevo_client(monkeypatch, FakeBrevoResponse(201, {"messageId": "invoice-message"}))
    await BrevoEmailSender().send("buyer@example.test", "Invoice", "<p>Invoice</p>", "Invoice", "invoice-event",
                                  attachments=(EmailAttachment("invoice.pdf", b"%PDF-test"),))
    assert calls[1]["json"]["attachment"] == [{"name": "invoice.pdf", "content": "JVBERi10ZXN0"}]


@pytest.mark.asyncio
async def test_brevo_uses_each_customer_address_when_test_restriction_is_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "email_provider", "brevo")
    monkeypatch.setattr(settings, "brevo_enabled", True)
    monkeypatch.setattr(settings, "brevo_api_key", SecretStr("mocked-brevo-key"))
    monkeypatch.setattr(settings, "brevo_sender_email", "sender@example.test")
    monkeypatch.setattr(settings, "brevo_test_recipient", "")
    calls = _mock_brevo_client(
        monkeypatch,
        FakeBrevoResponse(201, {"messageId": "brevo-message-201"}),
    )
    sender = BrevoEmailSender()

    for recipient in ("customer-one@example.test", "customer-two@example.test"):
        assert sender.suppression_reason(recipient) is None
        await sender.send(
            recipient,
            "Order confirmed",
            "<p>Synthetic order confirmation</p>",
            "Synthetic order confirmation",
            str(uuid.uuid4()),
        )

    assert [
        call["json"]["to"] for call in calls if "json" in call
    ] == [
        [{"email": "customer-one@example.test"}],
        [{"email": "customer-two@example.test"}],
    ]


@pytest.mark.parametrize(
    ("status_code", "provider_code", "retryable"),
    [
        (401, "unauthorized", False),
        (429, "rate_limit_exceeded", True),
        (503, "temporary_error", True),
    ],
)
@pytest.mark.asyncio
async def test_brevo_http_errors_are_sanitized_and_classified(
    monkeypatch: pytest.MonkeyPatch,
    status_code: int,
    provider_code: str,
    retryable: bool,
) -> None:
    monkeypatch.setattr(settings, "email_provider", "brevo")
    monkeypatch.setattr(settings, "brevo_enabled", True)
    monkeypatch.setattr(settings, "brevo_api_key", SecretStr("mocked-brevo-key"))
    monkeypatch.setattr(settings, "brevo_sender_email", "sender@example.test")
    monkeypatch.setattr(settings, "brevo_test_recipient", None)
    _mock_brevo_client(
        monkeypatch,
        FakeBrevoResponse(
            status_code,
            {
                "code": provider_code,
                "message": "provider response contains private recipient data",
            },
        ),
    )

    with pytest.raises(BrevoAPIError) as error:
        await BrevoEmailSender().send(
            "buyer@example.test",
            "Test",
            "<p>Test</p>",
            "Test",
            str(uuid.uuid4()),
        )

    assert sanitized_error(error.value) == f"brevo:{status_code}:{provider_code}"
    assert retryable_email_error(error.value) is retryable
    assert "private" not in sanitized_error(error.value)


@pytest.mark.asyncio
async def test_brevo_network_failure_is_retryable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "email_provider", "brevo")
    monkeypatch.setattr(settings, "brevo_enabled", True)
    monkeypatch.setattr(settings, "brevo_api_key", SecretStr("mocked-brevo-key"))
    monkeypatch.setattr(settings, "brevo_sender_email", "sender@example.test")
    monkeypatch.setattr(settings, "brevo_test_recipient", None)
    _mock_brevo_client(
        monkeypatch,
        httpx.ConnectTimeout("temporary network timeout"),
    )

    with pytest.raises(httpx.ConnectTimeout) as error:
        await BrevoEmailSender().send(
            "buyer@example.test",
            "Test",
            "<p>Test</p>",
            "Test",
            str(uuid.uuid4()),
        )
    assert retryable_email_error(error.value)


@pytest.mark.asyncio
@pytest.mark.parametrize("event_type", [
    "order.confirmed.v1", "return.requested.v1", "return.approved.v1",
    "return.rejected.v1", "refund.initiated.v1", "refund.completed.v1", "refund.failed.v1",
])
async def test_brevo_worker_tracks_success_and_deduplicates_event(
    notification_context: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
    event_type: str,
) -> None:
    monkeypatch.setattr(settings, "email_provider", "brevo")
    monkeypatch.setattr(settings, "smtp_host", "mailpit")
    monkeypatch.setattr(settings, "brevo_enabled", True)
    monkeypatch.setattr(settings, "brevo_api_key", SecretStr("mocked-brevo-key"))
    monkeypatch.setattr(settings, "brevo_sender_email", "sender@example.test")
    monkeypatch.setattr(settings, "brevo_test_recipient", "buyer@example.test")
    calls = _mock_brevo_client(
        monkeypatch,
        FakeBrevoResponse(201, {"messageId": "brevo-message-201"}),
    )
    session = notification_context["db_session"]
    event = _event(notification_context["user_id"], event_type)
    event.email = "buyer@example.test"
    smtp_sender = FakeEmailSender()
    resend_sender = FakeResendSender()
    brevo_sender = BrevoEmailSender()
    service = NotificationService(session)

    await service.consume_event(
        event,
        None,
        smtp_sender,
        resend_sender,
        brevo_sender,
    )
    worker = EmailDeliveryWorker(
        smtp_sender,
        resend_sender,
        brevo_sender,
        session_factory=notification_context["session_factory"],
    )
    assert await worker.run_once() == 2
    await service.consume_event(
        event,
        None,
        smtp_sender,
        resend_sender,
        brevo_sender,
    )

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
        "resend": "disabled",
        "brevo": "accepted",
    }
    assert len(deliveries) == 3
    assert notification is not None
    assert notification.event_type == event_type
    assert notification.email_status == "sent"
    assert len(calls) == 2


@pytest.mark.asyncio
async def test_brevo_rate_limit_retries_without_blocking_inbox_or_mailpit(
    notification_context: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "email_provider", "brevo")
    monkeypatch.setattr(settings, "smtp_host", "mailpit")
    monkeypatch.setattr(settings, "brevo_enabled", True)
    monkeypatch.setattr(settings, "brevo_api_key", SecretStr("mocked-brevo-key"))
    monkeypatch.setattr(settings, "brevo_sender_email", "sender@example.test")
    monkeypatch.setattr(settings, "brevo_test_recipient", "buyer@example.test")
    _mock_brevo_client(
        monkeypatch,
        FakeBrevoResponse(
            429,
            {"code": "rate_limit_exceeded", "message": "retry later"},
        ),
    )
    session = notification_context["db_session"]
    event = _event(notification_context["user_id"], "payment.completed.v1")
    event.email = "buyer@example.test"
    smtp_sender = FakeEmailSender()
    resend_sender = FakeResendSender()
    brevo_sender = BrevoEmailSender()
    await NotificationService(session).consume_event(
        event,
        None,
        smtp_sender,
        resend_sender,
        brevo_sender,
    )

    worker = EmailDeliveryWorker(
        smtp_sender,
        resend_sender,
        brevo_sender,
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
    assert by_channel["brevo"].status == "retrying"
    assert by_channel["brevo"].error_details == "brevo:429:rate_limit_exceeded"
    assert notification is not None
    assert notification.email_status == "sent"


def test_brevo_optional_test_recipient_never_redirects_recipients(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "email_provider", "brevo")
    monkeypatch.setattr(settings, "brevo_enabled", True)
    monkeypatch.setattr(settings, "brevo_api_key", SecretStr("mocked-brevo-key"))
    monkeypatch.setattr(settings, "brevo_sender_email", "sender@example.test")
    sender = BrevoEmailSender()
    monkeypatch.setattr(settings, "brevo_test_recipient", None)
    assert sender.suppression_reason("customer@example.test") is None

    monkeypatch.setattr(settings, "brevo_test_recipient", "permitted@example.test")
    assert sender.suppression_reason("permitted@example.test") is None
    assert sender.suppression_reason("customer@example.test") == (
        "brevo_test_recipient_mismatch"
    )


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
