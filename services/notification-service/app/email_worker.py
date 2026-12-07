import asyncio
import base64
import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import settings
from app.database import AsyncSessionLocal
from app.email import (
    BrevoEmailSender,
    EmailAttachment,
    EmailSender,
    ResendEmailSender,
    SendReceipt,
    retryable_email_error,
    sanitized_error,
)
from app.models import EmailDelivery, Notification

logger = logging.getLogger(__name__)
BATCH_SIZE = 10
DELIVERY_LEASE_SECONDS = 60


class EmailDeliveryWorker:
    def __init__(
        self,
        smtp_sender: EmailSender,
        resend_sender: ResendEmailSender,
        brevo_sender: BrevoEmailSender,
        session_factory: async_sessionmaker[AsyncSession] | None = None,
    ) -> None:
        self._senders = {
            "smtp": smtp_sender,
            "resend": resend_sender,
            "brevo": brevo_sender,
        }
        self._session_factory = session_factory or AsyncSessionLocal

    async def run(self) -> None:
        logger.info(
            "Email delivery worker configuration loaded.",
            extra={
                "smtp_enabled": bool(settings.smtp_host),
                "resend_enabled": settings.resend_enabled,
                "resend_api_key_configured": bool(settings.resend_api_key),
                "resend_from_email": settings.resend_from_email,
                "resend_test_recipient_configured": bool(
                    settings.resend_test_recipient
                ),
                "brevo_enabled": settings.brevo_enabled,
                "brevo_api_key_configured": bool(settings.brevo_api_key),
                "brevo_sender_configured": bool(settings.brevo_sender_email),
                "brevo_test_recipient_configured": bool(settings.brevo_test_recipient),
                "email_provider": settings.email_provider,
            },
        )
        if not settings.resend_enabled:
            logger.warning("Resend delivery is disabled by RESEND_ENABLED.")
        elif not settings.resend_api_key:
            logger.warning("Resend delivery disabled because its API key is missing.")
        elif (
            settings.resend_from_email.casefold() == "onboarding@resend.dev"
            and not settings.resend_test_recipient
        ):
            logger.warning(
                "Resend delivery disabled because RESEND_TEST_RECIPIENT is missing "
                "for the restricted onboarding sender."
            )
        if settings.email_provider == "brevo":
            if not settings.brevo_enabled:
                logger.warning("Brevo delivery is disabled by BREVO_ENABLED.")
            elif not settings.brevo_api_key:
                logger.warning(
                    "Brevo delivery is disabled because its API key is missing."
                )
            elif not settings.brevo_sender_email:
                logger.warning(
                    "Brevo delivery is disabled because its sender is missing."
                )
        while True:
            try:
                processed = await self.run_once()
            except asyncio.CancelledError:
                raise
            except Exception as error:  # noqa: BLE001 - keep the worker task alive
                logger.warning(
                    "Email delivery scan failed.",
                    extra={"error_type": type(error).__name__},
                )
                processed = 0
            await asyncio.sleep(
                0 if processed else settings.email_delivery_poll_seconds
            )

    async def run_once(self) -> int:
        now = datetime.now(UTC)
        eligible = or_(
            and_(
                EmailDelivery.status.in_(("pending", "retrying")),
                or_(
                    EmailDelivery.next_attempt_at.is_(None),
                    EmailDelivery.next_attempt_at <= now,
                ),
            ),
            and_(
                EmailDelivery.status == "sending",
                EmailDelivery.lease_expires_at <= now,
            ),
        )
        async with self._session_factory() as session, session.begin():
            result = await session.scalars(
                select(EmailDelivery.id)
                .where(eligible)
                .order_by(EmailDelivery.created_at)
                .limit(BATCH_SIZE)
                .with_for_update(skip_locked=True)
            )
            delivery_ids = list(result.all())
        processed = 0
        for delivery_id in delivery_ids:
            if await self._process_delivery(delivery_id):
                processed += 1
        return processed

    async def _process_delivery(self, delivery_id: uuid.UUID) -> bool:
        async with self._session_factory() as session, session.begin():
            delivery = await session.scalar(
                select(EmailDelivery)
                .where(EmailDelivery.id == delivery_id)
                .with_for_update()
            )
            if delivery is None or not self._is_due(delivery):
                return False
            delivery.status = "sending"
            delivery.lease_expires_at = datetime.now(UTC) + timedelta(
                seconds=DELIVERY_LEASE_SECONDS
            )
            delivery.next_attempt_at = None
            channel = delivery.channel
            recipient = delivery.recipient_email
            event_id = str(delivery.event_id)
            payload = dict(delivery.payload)
            notification_id = delivery.notification_id
            attachments = tuple(
                EmailAttachment(
                    filename=item["filename"],
                    content=base64.b64decode(item["content"], validate=True),
                    content_type=item.get("content_type", "application/pdf"),
                )
                for item in payload.get("attachments", [])
            )
            if channel == "smtp":
                notification = await session.get(Notification, notification_id)
                if notification is not None:
                    notification.email_status = "sending"
                    notification.email_attempts += 1
                    notification.email_error = None

        sender = self._senders[channel]
        try:
            receipt = await asyncio.wait_for(
                sender.send(
                    recipient,
                    payload["subject"].replace("Forme", "JebicksonShop"),
                    payload["html_body"].replace("Forme", "JebicksonShop").replace("forme<span", "jebicksonshop<span"),
                    payload["text_body"].replace("Forme", "JebicksonShop"),
                    event_id,
                    **({"attachments": attachments} if attachments else {}),
                ),
                timeout=settings.email_request_timeout_seconds,
            )
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 - a provider must not block other channels
            await self._record_failure(delivery_id, event_id, channel, error)
            return True
        await self._record_acceptance(delivery_id, event_id, channel, receipt)
        return True

    async def _record_acceptance(
        self,
        delivery_id: uuid.UUID,
        event_id: str,
        channel: str,
        receipt: SendReceipt,
    ) -> None:
        async with self._session_factory() as session, session.begin():
            delivery = await session.get(EmailDelivery, delivery_id)
            if delivery is None:
                return
            delivery.status = "accepted"
            delivery.provider_message_id = receipt.provider_message_id
            delivery.sent_at = datetime.now(UTC)
            delivery.lease_expires_at = None
            delivery.error_details = None
            if channel == "smtp":
                notification = await session.get(
                    Notification,
                    delivery.notification_id,
                )
                if notification is not None:
                    notification.email_status = "sent"
                    notification.email_error = None
        logger.info(
            "Email provider accepted a notification.",
            extra={
                "event_id": event_id,
                "channel": channel,
                "delivery_status": "accepted",
            },
        )

    async def _record_failure(
        self,
        delivery_id: uuid.UUID,
        event_id: str,
        channel: str,
        error: Exception,
    ) -> None:
        details = sanitized_error(error)
        retryable = retryable_email_error(error)
        async with self._session_factory() as session, session.begin():
            delivery = await session.get(EmailDelivery, delivery_id)
            if delivery is None:
                return
            delivery.retry_count += 1
            delivery.lease_expires_at = None
            delivery.error_details = details
            if retryable and delivery.retry_count <= settings.email_max_retries:
                delivery.status = "retrying"
                delay = min(
                    settings.email_retry_base_seconds
                    * (2 ** (delivery.retry_count - 1)),
                    settings.email_retry_max_seconds,
                )
                delivery.next_attempt_at = datetime.now(UTC) + timedelta(seconds=delay)
            else:
                delivery.status = "failed"
                delivery.next_attempt_at = None
            if channel == "smtp":
                notification = await session.get(
                    Notification,
                    delivery.notification_id,
                )
                if notification is not None:
                    notification.email_status = (
                        "pending" if delivery.status == "retrying" else "failed"
                    )
                    notification.email_error = details
        logger.warning(
            "Email delivery attempt failed.",
            extra={
                "event_id": event_id,
                "channel": channel,
                "delivery_status": delivery.status,
                "error_details": details,
                "retry_count": delivery.retry_count,
            },
        )

    @staticmethod
    def _is_due(delivery: EmailDelivery) -> bool:
        now = datetime.now(UTC)
        if delivery.status in {"pending", "retrying"}:
            return delivery.next_attempt_at is None or delivery.next_attempt_at <= now
        return (
            delivery.status == "sending"
            and delivery.lease_expires_at is not None
            and delivery.lease_expires_at <= now
        )
