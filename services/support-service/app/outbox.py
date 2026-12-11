import asyncio
import json
import logging
from datetime import UTC, datetime
import aio_pika
from shop_resilience import backoff
from sqlalchemy import select
from app.config import rabbitmq_url, settings
from app.database import SessionLocal
from app.models import OutboxEvent

logger = logging.getLogger(__name__)

class SupportOutboxPublisher:
    def __init__(self): self.connection = None; self.channel = None
    async def run(self):
        failures = 0
        while True:
            rows = []
            try:
                if self.connection is None or self.connection.is_closed:
                    self.connection = await aio_pika.connect_robust(rabbitmq_url(), timeout=5)
                    self.channel = await self.connection.channel(publisher_confirms=True, on_return_raises=True)
                    self.exchange = await self.channel.declare_exchange(settings.domain_event_exchange, aio_pika.ExchangeType.TOPIC, durable=True)
                async with SessionLocal() as session:
                    rows = (await session.scalars(select(OutboxEvent).where(OutboxEvent.published_at.is_(None)).order_by(OutboxEvent.created_at).limit(50).with_for_update(skip_locked=True))).all()
                    for row in rows:
                        await self.exchange.publish(event_message(row), routing_key=row.event_type, mandatory=True, timeout=5)
                        row.published_at = datetime.now(UTC)
                    await session.commit()
                failures = 0
                await asyncio.sleep(1 if rows else 3)
            except asyncio.CancelledError: raise
            except Exception as exc:
                logger.warning("Support event publishing will retry (%s).", type(exc).__name__)
                await self.close()
                await asyncio.sleep(backoff(failures, base=3, limit=30))
                failures += 1
    async def close(self):
        connection, self.connection, self.channel = self.connection, None, None
        if connection and not connection.is_closed: await connection.close()


def event_message(row: OutboxEvent) -> aio_pika.Message:
    return aio_pika.Message(
        body=json.dumps(row.payload, default=str).encode(),
        content_type="application/json",
        delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
        message_id=row.payload["event_id"],
        type=row.event_type,
    )
