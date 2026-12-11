import asyncio
import json
import logging
from datetime import UTC, datetime
from urllib.parse import quote

import aio_pika
from shop_resilience import backoff
from aio_pika.abc import AbstractRobustConnection
from sqlalchemy import select

from app.config import settings
from app.database import AsyncSessionLocal
from app.models import UserOutboxEvent

logger = logging.getLogger(__name__)


def _rabbitmq_url() -> str:
    username = quote(settings.rabbitmq_user, safe="")
    password = quote(settings.rabbitmq_password.get_secret_value(), safe="")
    return (
        f"amqp://{username}:{password}@"
        f"{settings.rabbitmq_host}:{settings.rabbitmq_port}/"
    )


class UserOutboxPublisher:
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
                logger.warning("User outbox publishing failed; it will retry.")
                delay = backoff(failures, base=settings.outbox_publish_interval_seconds, limit=60)
                failures += 1
            await asyncio.sleep(delay)

    async def publish_pending(self) -> int:
        if self._connection is None or self._connection.is_closed:
            self._connection = await aio_pika.connect_robust(_rabbitmq_url(), timeout=5)
        channel = await self._connection.channel(publisher_confirms=True, on_return_raises=True)
        exchange = await channel.declare_exchange(
            settings.domain_event_exchange,
            aio_pika.ExchangeType.TOPIC,
            durable=True,
        )
        published = 0
        try:
            async with AsyncSessionLocal() as session:
                async with session.begin():
                    events = await session.scalars(
                        select(UserOutboxEvent)
                        .where(UserOutboxEvent.published_at.is_(None))
                        .order_by(UserOutboxEvent.created_at)
                        .limit(10)
                        .with_for_update(skip_locked=True)
                    )
                    for event in events:
                        event.attempts += 1
                        try:
                            await exchange.publish(
                                aio_pika.Message(
                                    body=json.dumps(
                                        event.payload,
                                        separators=(",", ":"),
                                    ).encode(),
                                    content_type="application/json",
                                    delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
                                    message_id=str(event.id),
                                    type=event.event_type,
                                ),
                                routing_key=event.event_type,
                                mandatory=True,
                                timeout=5,
                            )
                        except Exception as error:
                            event.last_error = type(error).__name__
                            break
                        event.published_at = datetime.now(UTC)
                        event.last_error = None
                        published += 1
        finally:
            await channel.close()
        return published

    async def close(self) -> None:
        if self._connection is not None and not self._connection.is_closed:
            await self._connection.close()
            self._connection = None
