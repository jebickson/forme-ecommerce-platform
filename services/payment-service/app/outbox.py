import asyncio
import json
import logging
from datetime import UTC, datetime

import aio_pika
from shop_resilience import backoff
from aio_pika.abc import AbstractRobustConnection
from sqlalchemy import select

from app.config import rabbitmq_url, settings
from app.database import AsyncSessionLocal
from app.models import PaymentOutboxEvent

logger = logging.getLogger(__name__)


class PaymentOutboxPublisher:
    def __init__(self) -> None:
        self._connection: AbstractRobustConnection | None = None

    async def run(self) -> None:
        failures = 0
        while True:
            try:
                async with asyncio.timeout(25):
                    published = await self.publish_pending()
                failures = 0
                delay = 0.1 if published else settings.outbox_publish_interval_seconds
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.warning("Payment outbox publishing failed; it will retry.")
                delay = backoff(failures, base=settings.outbox_publish_interval_seconds, limit=60)
                failures += 1
            await asyncio.sleep(delay)

    async def publish_pending(self) -> int:
        connection = self._connection
        if connection is None or connection.is_closed:
            connection = await aio_pika.connect_robust(
                rabbitmq_url(),
                timeout=5,
            )
            self._connection = connection
        channel = await connection.channel(publisher_confirms=True, on_return_raises=True)
        payment_exchange = await channel.declare_exchange(
            settings.payment_event_exchange,
            aio_pika.ExchangeType.DIRECT,
            durable=True,
        )
        domain_exchange = await channel.declare_exchange(
            settings.domain_event_exchange,
            aio_pika.ExchangeType.TOPIC,
            durable=True,
        )
        if settings.declare_delivery_queue:
            queue = await channel.declare_queue(settings.payment_event_queue, durable=True)
            await queue.bind(payment_exchange, routing_key="payment.completed.v1")
        published = 0
        try:
            async with AsyncSessionLocal() as session:
                failed = False
                async with session.begin():
                    events = await session.scalars(
                        select(PaymentOutboxEvent)
                        .where(PaymentOutboxEvent.published_at.is_(None))
                        .order_by(PaymentOutboxEvent.created_at)
                        .limit(10)
                        .with_for_update(skip_locked=True)
                    )
                    for event in events:
                        event.attempts += 1
                        try:
                            message = aio_pika.Message(
                                body=json.dumps(
                                    event.payload,
                                    separators=(",", ":"),
                                ).encode("utf-8"),
                                content_type="application/json",
                                delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
                                message_id=str(event.id),
                                type=event.event_type,
                            )
                            if event.event_type == "payment.completed.v1":
                                await payment_exchange.publish(
                                    message,
                                    routing_key=event.event_type,
                                    mandatory=True,
                                    timeout=5,
                                )
                            await domain_exchange.publish(
                                message,
                                routing_key=event.event_type,
                                mandatory=True,
                                timeout=5,
                            )
                        except Exception as error:
                            event.last_error = type(error).__name__
                            failed = True
                            break
                        event.published_at = datetime.now(UTC)
                        event.last_error = None
                        published += 1
                if failed:
                    raise RuntimeError("At least one payment event could not be published.")
        finally:
            await channel.close()
        return published

    async def close(self) -> None:
        if self._connection is not None and not self._connection.is_closed:
            await self._connection.close()
            self._connection = None
