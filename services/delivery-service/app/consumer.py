import asyncio
import logging

import aio_pika
from aio_pika.abc import AbstractIncomingMessage, AbstractRobustConnection
from pydantic import ValidationError
from shop_resilience import backoff

from app.config import rabbitmq_url, settings
from app.database import AsyncSessionLocal
from app.schemas import PaymentCompletedEvent
from app.services import DeliveryService

logger = logging.getLogger(__name__)
RECOVERY_EXCHANGE = "forme.delivery.payment.recovery.v1"
RETRY_QUEUE = "forme.delivery.payment.retry.v1"
DEAD_LETTER_QUEUE = "forme.delivery.payment.dead-letter.v1"
MAX_RETRIES = 3


class PaymentEventConsumer:
    def __init__(self) -> None:
        self._connection: AbstractRobustConnection | None = None
        self._recovery = None

    @property
    def connected(self) -> bool:
        connection = self._connection
        if connection is None or connection.is_closed:
            return False
        connected_event = getattr(connection, "connected", None)
        return bool(connected_event and connected_event.is_set())

    async def run(self) -> None:
        failures = 0
        while True:
            try:
                await self._consume()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.warning("Payment event consumer disconnected; it will retry.")
                await self.close()
                await asyncio.sleep(backoff(failures, base=3, limit=30))
                failures += 1

    async def _consume(self) -> None:
        self._connection = await aio_pika.connect_robust(
            rabbitmq_url(),
            timeout=5,
        )
        channel = await self._connection.channel(publisher_confirms=True, on_return_raises=True)
        await channel.set_qos(prefetch_count=10)
        exchange = await channel.declare_exchange(
            settings.payment_event_exchange,
            aio_pika.ExchangeType.DIRECT,
            durable=True,
        )
        queue = await channel.declare_queue(
            settings.payment_event_queue,
            durable=True,
        )
        await queue.bind(exchange, routing_key="payment.completed.v1")
        recovery = await channel.declare_exchange(RECOVERY_EXCHANGE, aio_pika.ExchangeType.DIRECT, durable=True)
        retry = await channel.declare_queue(RETRY_QUEUE, durable=True, arguments={
            "x-message-ttl": 5000, "x-dead-letter-exchange": RECOVERY_EXCHANGE, "x-dead-letter-routing-key": "redelivery",
        })
        dead = await channel.declare_queue(DEAD_LETTER_QUEUE, durable=True)
        await retry.bind(recovery, routing_key="retry")
        await dead.bind(recovery, routing_key="dead")
        await queue.bind(recovery, routing_key="redelivery")
        self._recovery = recovery
        await queue.consume(self._process_message, no_ack=False)
        await asyncio.Future()

    async def _process_message(self, message: AbstractIncomingMessage) -> None:
        try:
            event = PaymentCompletedEvent.model_validate_json(message.body)
        except ValidationError:
            logger.warning("Rejected a malformed payment-completion message.")
            await self._defer(message, "dead")
            return
        if message.message_id != str(event.event_id):
            logger.warning("Rejected a payment event with a mismatched message ID.")
            await self._defer(message, "dead")
            return

        try:
            async with AsyncSessionLocal() as session:
                await DeliveryService(session).create_from_payment_event(event)
                await session.commit()
        except asyncio.CancelledError:
            raise
        except Exception as error:
            raw = (message.headers or {}).get("x-shop-delivery-retries")
            retries = max(0, raw) if type(raw) is int else 0
            destination = "retry" if retries < MAX_RETRIES else "dead"
            logger.warning("Payment event processing failed (%s); destination %s.", type(error).__name__, destination)
            await self._defer(message, destination, retries + 1)
            return
        await message.ack()

    async def _defer(self, message, route, retries=0):
        try:
            if self._recovery is None:
                raise RuntimeError("Delivery retry exchange is unavailable")
            await self._recovery.publish(aio_pika.Message(
                message.body, content_type=message.content_type, message_id=message.message_id,
                type=message.type, timestamp=message.timestamp, delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
                headers={"x-shop-delivery-retries": retries},
            ), routing_key=route, mandatory=True, timeout=5)
        except Exception:
            # Keep the original when a confirmed durable transfer is unavailable, with a local pause to avoid hot requeue.
            await asyncio.sleep(backoff(0, base=2, limit=2))
            await message.nack(requeue=True)
        else:
            await message.ack()

    async def close(self) -> None:
        connection = self._connection
        self._connection = None
        self._recovery = None
        if connection is not None and not connection.is_closed:
            await connection.close()
