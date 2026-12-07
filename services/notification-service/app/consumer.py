import asyncio
import logging

import aio_pika
from aio_pika.abc import AbstractIncomingMessage, AbstractRobustConnection
from pydantic import ValidationError

from app.clients import UserContactClient
from app.config import rabbitmq_url, settings
from app.database import AsyncSessionLocal
from app.email import BrevoEmailSender, EmailSender, ResendEmailSender
from app.schemas import DomainEvent, UserContact
from app.services import NotificationService
from app.security_email import SECURITY_EVENTS, SecurityEmailEvent, send_security_email

logger = logging.getLogger(__name__)


class NotificationEventConsumer:
    def __init__(
        self,
        contacts: UserContactClient,
        email_sender: EmailSender,
        resend_sender: ResendEmailSender,
        brevo_sender: BrevoEmailSender,
    ) -> None:
        self._connection: AbstractRobustConnection | None = None
        self._channel = None
        self._contacts = contacts
        self._email_sender = email_sender
        self._resend_sender = resend_sender
        self._brevo_sender = brevo_sender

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
            except Exception:  # noqa: BLE001 - supervise and reconnect the consumer
                logger.warning("Notification event consumer disconnected; retrying.")
                await self.close()
                await asyncio.sleep(3)

    async def _consume(self) -> None:
        self._connection = await aio_pika.connect_robust(rabbitmq_url(), timeout=5)
        self._channel = await self._connection.channel(publisher_confirms=True)
        await self._channel.set_qos(prefetch_count=1)
        exchange = await self._channel.declare_exchange(
            settings.domain_event_exchange,
            aio_pika.ExchangeType.TOPIC,
            durable=True,
        )
        queue = await self._channel.declare_queue(
            settings.notification_queue,
            durable=True,
        )
        await queue.bind(exchange, routing_key="#")
        await self._channel.declare_queue(
            settings.retry_queue,
            durable=True,
            arguments={
                "x-message-ttl": settings.retry_delay_ms,
                "x-dead-letter-exchange": settings.domain_event_exchange,
                "x-dead-letter-routing-key": "notification.retry",
            },
        )
        await self._channel.declare_queue(
            settings.dead_letter_queue,
            durable=True,
        )
        await queue.consume(self._process_message, no_ack=False)
        await asyncio.Future()

    async def _process_message(self, message: AbstractIncomingMessage) -> None:
        try:
            if message.type in SECURITY_EVENTS:
                event = SecurityEmailEvent.model_validate_json(message.body)
                if message.message_id != str(event.event_id) or message.type != event.event_type:
                    raise ValueError("Security event metadata does not match its payload.")
                async with AsyncSessionLocal() as session:
                    await send_security_email(session, event, self._contacts, self._brevo_sender)
                    await session.commit()
                await message.ack()
                return
            event = DomainEvent.model_validate_json(message.body)
            if message.message_id != str(event.event_id):
                raise ValueError("Message ID does not match the event ID.")
            contact: UserContact | None
            if event.email:
                contact = None
            else:
                contact = await self._contacts.get_contact(event.user_id)
            async with AsyncSessionLocal() as session:
                await NotificationService(session).consume_event(
                    event,
                    contact,
                    self._email_sender,
                    self._resend_sender,
                    self._brevo_sender,
                )
                await session.commit()
        except asyncio.CancelledError:
            raise
        except ValidationError as error:
            logger.warning(
                "A malformed notification event was sent to the dead-letter queue."
            )
            await self._republish(message, settings.dead_letter_queue, error)
            await message.ack()
            return
        except Exception as error:  # noqa: BLE001 - retry transient event dependencies
            retries = int((message.headers or {}).get("x-forme-retry-count", 0))
            destination = self.retry_destination(retries)
            logger.warning(
                "Notification event processing failed (%s).",
                type(error).__name__,
            )
            try:
                await self._republish(
                    message,
                    destination,
                    error,
                    retry_count=(
                        retries + 1 if destination == settings.retry_queue else None
                    ),
                )
            except Exception:  # noqa: BLE001 - nack if republishing cannot complete
                await message.nack(requeue=True)
                return
            await message.ack()
            return
        await message.ack()

    @staticmethod
    def retry_destination(retries: int) -> str:
        return (
            settings.retry_queue
            if retries < settings.max_retries
            else settings.dead_letter_queue
        )

    async def _republish(
        self,
        message: AbstractIncomingMessage,
        destination: str,
        error: Exception,
        *,
        retry_count: int | None = None,
    ) -> None:
        if self._channel is None or self._channel.is_closed:
            raise RuntimeError("RabbitMQ channel is unavailable.")
        headers = dict(message.headers or {})
        if retry_count is not None:
            headers["x-forme-retry-count"] = retry_count
        headers["x-forme-last-error"] = type(error).__name__
        await self._channel.default_exchange.publish(
            aio_pika.Message(
                body=message.body,
                content_type=message.content_type or "application/json",
                delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
                message_id=message.message_id,
                type=message.type,
                headers=headers,
            ),
            routing_key=destination,
            mandatory=True,
        )

    async def close(self) -> None:
        connection = self._connection
        self._connection = None
        self._channel = None
        if connection is not None and not connection.is_closed:
            await connection.close()
