import uuid
from typing import Literal
from urllib.parse import urlencode, urlsplit

from pydantic import BaseModel, SecretStr
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients import UserContactClient
from app.config import settings
from app.email import BrevoEmailSender, EmailSender, build_email_content
from app.models import SecurityEmailReceipt

SECURITY_EVENTS = {"account.password_reset_requested.v1", "account.password_changed.v1"}


class SecurityEmailEvent(BaseModel):
    event_id: uuid.UUID
    user_id: uuid.UUID
    reset_id: uuid.UUID
    event_type: Literal["account.password_reset_requested.v1", "account.password_changed.v1"]


class ResetDelivery(BaseModel):
    email: str
    first_name: str
    token: SecretStr


async def send_security_email(
    session: AsyncSession, event: SecurityEmailEvent,
    contacts: UserContactClient, sender: BrevoEmailSender | EmailSender,
) -> None:
    try:
        async with session.begin_nested():
            session.add(SecurityEmailReceipt(event_id=event.event_id))
            await session.flush()
    except IntegrityError:
        # A redelivered event already has a receipt. Receipts contain no link or email address.
        return

    frontend = settings.public_frontend_url.rstrip("/")
    parsed = urlsplit(frontend)
    if (
        not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment
        or (parsed.scheme != "https" and not (
            parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
        ))
    ):
        raise RuntimeError("The password recovery frontend URL must use HTTPS outside local development.")

    if event.event_type == "account.password_reset_requested.v1":
        raw_delivery = await contacts.get_reset_delivery(event.reset_id)
        if raw_delivery is None:
            return
        delivery = ResetDelivery.model_validate(raw_delivery)
        token = delivery.token.get_secret_value()
        if len(token) != 64 or any(ch not in "0123456789abcdef" for ch in token):
            raise RuntimeError("Password reset delivery was rejected.")
        url = f"{frontend}/reset-password#{urlencode({'token': token})}"
        content = build_email_content(
            "Reset your JebicksonShop password",
            f"Hello {delivery.first_name}, use the link below within 15 minutes to reset your password. "
            "If you did not request this change, you can ignore this email.",
            url,
            cta_label="Reset Password",
        )
        recipient = str(delivery.email)
    else:
        contact = await contacts.get_contact(event.user_id)
        if contact is None:
            return
        recipient = contact.email
        content = build_email_content(
            "Your JebicksonShop password was changed",
            f"Hello {contact.first_name}, your password was changed and previous sessions were signed out. "
            "If you did not make this change, reset your password and contact support.",
            f"{frontend}/forgot-password",
            cta_label="Account recovery",
        )
    await sender.send(recipient, content.subject, content.html_body, content.text_body, str(event.event_id))
