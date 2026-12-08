import uuid
from typing import ClassVar

import aio_pika

from app.clients import UserContactClient
from app.config import settings
from app.consumer import NotificationEventConsumer
from app.email import BrevoEmailSender, EmailSender, ResendEmailSender


class FakeDefaultExchange:
    def __init__(self) -> None:
        self.published: list[tuple[aio_pika.Message, str]] = []

    async def publish(
        self,
        message: aio_pika.Message,
        routing_key: str,
        mandatory: bool,
    ) -> None:
        assert mandatory
        self.published.append((message, routing_key))


class FakeChannel:
    is_closed = False

    def __init__(self) -> None:
        self.retry_exchange = FakeDefaultExchange()
        self.dead_letter_exchange = FakeDefaultExchange()


class FakeIncomingMessage:
    body = b'{"event_id":"event"}'
    content_type = "application/json"
    delivery_mode = aio_pika.DeliveryMode.PERSISTENT
    message_id = str(uuid.uuid4())
    type = "order.confirmed.v1"
    headers: ClassVar[dict[str, int]] = {"x-forme-retry-count": 2}


async def test_failure_is_delayed_and_retry_count_is_preserved() -> None:
    contacts = UserContactClient()
    consumer = NotificationEventConsumer(
        contacts,
        EmailSender(),
        ResendEmailSender(),
        BrevoEmailSender(),
    )
    channel = FakeChannel()
    consumer._channel = channel
    consumer._retry_exchange = channel.retry_exchange
    consumer._dead_letter_exchange = channel.dead_letter_exchange

    await consumer._republish(
        FakeIncomingMessage(),
        settings.retry_queue,
        RuntimeError("temporary"),
        retry_count=3,
    )

    message, destination = channel.retry_exchange.published[0]
    assert destination == settings.retry_queue
    assert message.headers["x-forme-retry-count"] == 3
    assert message.message_id == FakeIncomingMessage.message_id
    await contacts.close()


async def test_permanent_failure_uses_named_dead_letter_exchange() -> None:
    contacts = UserContactClient()
    consumer = NotificationEventConsumer(contacts, EmailSender(), ResendEmailSender(), BrevoEmailSender())
    channel = FakeChannel()
    consumer._channel = channel
    consumer._retry_exchange = channel.retry_exchange
    consumer._dead_letter_exchange = channel.dead_letter_exchange
    await consumer._republish(FakeIncomingMessage(), settings.dead_letter_queue, RuntimeError("invalid event"))
    _, destination = channel.dead_letter_exchange.published[0]
    assert destination == settings.dead_letter_queue
    await contacts.close()


def test_retry_limit_routes_permanent_failures_to_dead_letter_queue() -> None:
    assert NotificationEventConsumer.retry_destination(0) == settings.retry_queue
    assert (
        NotificationEventConsumer.retry_destination(settings.max_retries)
        == settings.dead_letter_queue
    )
