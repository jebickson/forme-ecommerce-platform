import asyncio
import logging

import aio_pika
from aio_pika.abc import AbstractIncomingMessage, AbstractRobustConnection
from pydantic import ValidationError

from app.config import rabbitmq_url, settings
from app.database import AsyncSessionLocal
from app.schemas import PaymentCompletedEvent
from app.services import DeliveryService

logger = logging.getLogger(__name__)


class PaymentEventConsumer:
    def __init__(self) -> None:
        self._connection: AbstractRobustConnection | None = None

    @property
    def connected(self) -> bool:
        connection = self._connection
        if connection is None or connection.is_closed:
            return False
        connected_event = getattr(connection, "connected", None)
        return bool(connected_event and connected_event.is_set())

    async def run(self) -> None:
        while True:
            try:
                await self._consume()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.warning("Payment event consumer disconnected; it will retry.")
                await self.close()
                await asyncio.sleep(3)

    async def _consume(self) -> None:
        self._connection = await aio_pika.connect_robust(
            rabbitmq_url(),
            timeout=5,
        )
        channel = await self._connection.channel()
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
        await queue.consume(self._process_message, no_ack=False)
        await asyncio.Future()

    async def _process_message(self, message: AbstractIncomingMessage) -> None:
        try:
            event = PaymentCompletedEvent.model_validate_json(message.body)
        except ValidationError:
            logger.warning("Rejected a malformed payment-completion message.")
            await message.reject(requeue=False)
            return
        if message.message_id != str(event.event_id):
            logger.warning("Rejected a payment event with a mismatched message ID.")
            await message.reject(requeue=False)
            return

        try:
            async with AsyncSessionLocal() as session:
                await DeliveryService(session).create_from_payment_event(event)
                await session.commit()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Payment event processing failed; message will be retried.")
            await message.nack(requeue=True)
            return
        await message.ack()

    async def close(self) -> None:
        connection = self._connection
        self._connection = None
        if connection is not None and not connection.is_closed:
            await connection.close()
