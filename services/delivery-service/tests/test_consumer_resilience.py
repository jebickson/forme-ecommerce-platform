from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.consumer import MAX_RETRIES, PaymentEventConsumer


def delivery(payment_event, retries=0):
    return SimpleNamespace(body=payment_event.model_dump_json().encode(), type=payment_event.event_type,
                           message_id=str(payment_event.event_id), content_type="application/json", timestamp=None,
                           headers={"x-shop-delivery-retries": retries}, ack=AsyncMock(), nack=AsyncMock())


@pytest.mark.asyncio
@pytest.mark.parametrize(("retries", "route"), [(0, "retry"), (MAX_RETRIES, "dead")])
async def test_database_failure_is_confirmed_to_retry_or_dead_letter(monkeypatch, payment_event, retries, route):
    @asynccontextmanager
    async def database():
        raise OSError("simulated PostgreSQL interruption")
        yield

    monkeypatch.setattr("app.consumer.AsyncSessionLocal", database)
    consumer = PaymentEventConsumer()
    consumer._recovery = SimpleNamespace(publish=AsyncMock())
    message = delivery(payment_event, retries)
    await consumer._process_message(message)
    sent = consumer._recovery.publish.await_args
    assert sent.kwargs["routing_key"] == route and sent.kwargs["mandatory"] is True
    assert sent.args[0].message_id == message.message_id
    assert sent.args[0].headers["x-shop-delivery-retries"] == retries + 1
    message.ack.assert_awaited_once()


@pytest.mark.asyncio
async def test_broker_failure_preserves_original_delivery(monkeypatch, payment_event):
    monkeypatch.setattr("app.consumer.asyncio.sleep", pause := AsyncMock())
    consumer = PaymentEventConsumer()
    consumer._recovery = SimpleNamespace(publish=AsyncMock(side_effect=OSError("simulated AMQP interruption")))
    message = delivery(payment_event)
    message.body = b"malformed event"
    await consumer._process_message(message)
    pause.assert_awaited_once()
    message.ack.assert_not_awaited()
    message.nack.assert_awaited_once_with(requeue=True)
