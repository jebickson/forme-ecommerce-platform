import asyncio
import logging
import traceback
from datetime import UTC, datetime
from uuid import uuid5

import aio_pika
from aio_pika.abc import AbstractIncomingMessage, AbstractRobustConnection
from prometheus_client import Counter, Histogram
from pydantic import ValidationError
from shop_resilience import backoff

from app.clients import UserContactClient
from app.config import rabbitmq_url, settings
from app.database import AsyncSessionLocal
from app.email import BrevoEmailSender, EmailSender, ResendEmailSender
from app.schemas import BACK_IN_STOCK_EVENT, INVENTORY_ADMIN_EVENTS, DomainEvent, InventoryAdminEvent, STAFF_SUPPORT_EVENTS
from app.services import NotificationService
from app.security_email import SECURITY_EVENTS, SecurityEmailEvent, send_security_email

logger = logging.getLogger(__name__)
processing = Histogram("shop_notification_processing_seconds", "Time spent processing a notification delivery")
event_age = Histogram(
    "shop_notification_event_age_seconds", "Age of a timestamped notification at receipt",
    buckets=(0.1, 0.5, 1, 5, 10, 30, 60, 300, 900, 3600),
)
retry_events = Counter("shop_notification_republishes", "Attempts to republish notification deliveries", ("destination",))


class InvalidEventMetadata(ValueError):
    pass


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
        self._retry_exchange = None
        self._dead_letter_exchange = None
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
        failures = 0
        while True:
            try:
                await self._consume()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - supervise and reconnect the consumer
                logger.warning("Notification event consumer disconnected; retrying.")
                await self.close()
                await asyncio.sleep(backoff(failures, base=3, limit=30))
                failures += 1

    async def _consume(self) -> None:
        self._connection = await aio_pika.connect_robust(rabbitmq_url(), timeout=5)
        self._channel = await self._connection.channel(publisher_confirms=True, on_return_raises=True)
        await self._channel.set_qos(prefetch_count=settings.notification_prefetch)
        exchange = await self._channel.declare_exchange(
            settings.domain_event_exchange,
            aio_pika.ExchangeType.TOPIC,
            durable=True,
        )
        retry_exchange = await self._channel.declare_exchange(
            f"{settings.retry_queue}.exchange",
            aio_pika.ExchangeType.DIRECT,
            durable=True,
        )
        dead_letter_exchange = await self._channel.declare_exchange(
            f"{settings.dead_letter_queue}.exchange",
            aio_pika.ExchangeType.DIRECT,
            durable=True,
        )
        self._retry_exchange = retry_exchange
        self._dead_letter_exchange = dead_letter_exchange
        queue = await self._channel.declare_queue(
            settings.notification_queue,
            durable=True,
        )
        await queue.bind(exchange, routing_key="#")
        retry_queue = await self._channel.declare_queue(
            settings.retry_queue,
            durable=True,
            arguments={
                "x-message-ttl": settings.retry_delay_ms,
                "x-dead-letter-exchange": settings.domain_event_exchange,
                "x-dead-letter-routing-key": "notification.retry",
            },
        )
        await retry_queue.bind(retry_exchange, routing_key=settings.retry_queue)
        dead_letter_queue = await self._channel.declare_queue(
            settings.dead_letter_queue,
            durable=True,
        )
        await dead_letter_queue.bind(dead_letter_exchange, routing_key=settings.dead_letter_queue)
        await queue.consume(self._measure_message, no_ack=False)
        await asyncio.Future()

    async def _measure_message(self, message: AbstractIncomingMessage) -> None:
        with processing.time():
            timestamp = message.timestamp
            if timestamp is not None:
                if timestamp.tzinfo is None:
                    timestamp = timestamp.replace(tzinfo=UTC)
                event_age.observe(max(0, (datetime.now(UTC) - timestamp).total_seconds()))
            await self._process_message(message)

    async def _process_message(self, message: AbstractIncomingMessage) -> None:
        try:
            if message.type in SECURITY_EVENTS:
                event = SecurityEmailEvent.model_validate_json(message.body)
                if message.message_id != str(event.event_id) or message.type != event.event_type:
                    raise InvalidEventMetadata("Security event metadata does not match its payload.")
                async with AsyncSessionLocal() as session:
                    # Local Mailpit can exercise real recovery events without
                    # adding a fallback to external SMTP in a Brevo deployment.
                    sender = self._email_sender if settings.email_provider == "smtp" and settings.smtp_host == "mailpit" else self._brevo_sender
                    await send_security_email(session, event, self._contacts, sender)
                    await session.commit()
                await message.ack()
                return
            inventory_alert = message.type in INVENTORY_ADMIN_EVENTS
            schema = InventoryAdminEvent if inventory_alert else DomainEvent
            event = schema.model_validate_json(message.body)
            if message.message_id != str(event.event_id) or (message.type and message.type != event.event_type):
                raise InvalidEventMetadata("AMQP message metadata does not match the payload.")
            if isinstance(event, InventoryAdminEvent):
                for user in sorted(await self._contacts.inventory_recipients()):
                    item = event.model_dump()
                    item.update(user_id=user, event_id=uuid5(event.event_id, str(user)))
                    await self._deliver(DomainEvent.model_validate(item))
            else:
                if event.event_type in INVENTORY_ADMIN_EVENTS:
                    raise InvalidEventMetadata("Inventory alert requires its event type in the envelope.")
                if event.event_type == BACK_IN_STOCK_EVENT and (
                    not event.product_id or not event.product_name or not event.available_quantity
                ):
                    raise InvalidEventMetadata("Back-in-stock event is missing product availability.")
                await self._deliver(event)
        except asyncio.CancelledError:
            raise
        except (ValidationError, InvalidEventMetadata) as error:
            logger.warning(
                "Malformed notification event (%s) will be dead-lettered.",
                type(error).__name__,
            )
            try:
                await self._republish(message, settings.dead_letter_queue, error)
            except Exception:
                await asyncio.sleep(backoff(0, base=2, limit=2))
                await message.nack(requeue=True)
                return
            await message.ack()
            return
        except Exception as error:  # noqa: BLE001 - retry transient event dependencies
            count = (message.headers or {}).get("x-forme-retry-count", 0)
            retries = max(0, count) if isinstance(count, int) else 0
            destination = self.retry_destination(retries)
            logger.warning(
                "Notification event processing failed (%s), retry %s, stack %s.",
                type(error).__name__,
                retries,
                " > ".join(f"{frame.name}:{frame.lineno}" for frame in traceback.extract_tb(error.__traceback__)),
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
                await asyncio.sleep(backoff(0, base=2, limit=2))
                await message.nack(requeue=True)
                return
            await message.ack()
            return
        await message.ack()

    async def _deliver(self, event: DomainEvent) -> None:
        events = [event]
        support = event.event_type.startswith("support.ticket.")
        staff = event.event_type in STAFF_SUPPORT_EVENTS
        if staff and event.support_staff:
            recipients = await self._contacts.support_recipients(event.assigned_to, event.user_id)
            if event.event_type == "support.ticket.assigned.v1":
                recipients &= {event.assigned_to}
            events = [event.model_copy(update={"user_id": user, "event_id": uuid5(event.event_id, str(user))})
                      for user in sorted(recipients)]
        elif staff:
            # Legacy customer-reply events already specify one staff recipient.
            recipients = await self._contacts.support_recipients(event.user_id)
            if event.user_id not in recipients:
                return
        for item in events:
            if item.event_type == BACK_IN_STOCK_EVENT:
                contact = await self._contacts.get_contact(item.user_id, active_only=True)
                if contact is None:
                    continue
            elif staff or item.event_type in INVENTORY_ADMIN_EVENTS or (item.email and not support):
                contact = None
            else:
                contact = await self._contacts.get_contact(item.user_id)
            async with AsyncSessionLocal() as session:
                await NotificationService(session).consume_event(
                    item, contact, self._email_sender, self._resend_sender, self._brevo_sender,
                )
                await session.commit()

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
        if destination == settings.retry_queue:
            exchange = self._retry_exchange
            routing_key = settings.retry_queue
        elif destination == settings.dead_letter_queue:
            exchange = self._dead_letter_exchange
            routing_key = settings.dead_letter_queue
        else:
            raise ValueError("Unsupported notification retry destination.")
        if exchange is None:
            raise RuntimeError("Notification retry exchange is unavailable.")
        await exchange.publish(
            aio_pika.Message(
                body=message.body,
                content_type=message.content_type or "application/json",
                delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
                message_id=message.message_id,
                type=message.type,
                timestamp=getattr(message, "timestamp", None),
                headers=headers,
            ),
            routing_key=routing_key,
            mandatory=True,
        )
        retry_events.labels("retry" if destination == settings.retry_queue else "dead_letter").inc()

    async def close(self) -> None:
        connection = self._connection
        self._connection = None
        self._channel = None
        if connection is not None and not connection.is_closed:
            await connection.close()
