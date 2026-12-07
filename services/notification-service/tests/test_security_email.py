import uuid

import pytest
from sqlalchemy import func, select

from app.config import settings
from app.models import EmailDelivery, Notification, SecurityEmailReceipt
from app.schemas import UserContact
from app.security_email import SecurityEmailEvent, send_security_email


class Contacts:
    async def get_reset_delivery(self, _reset_id):
        return {"email": "buyer@example.test", "first_name": "Buyer", "token": "a" * 64}

    async def get_contact(self, _user_id):
        return UserContact(email="buyer@example.test", first_name="Buyer", last_name="Test")


class Email:
    def __init__(self):
        self.calls = []

    async def send(self, *args):
        self.calls.append(args)


@pytest.mark.asyncio
@pytest.mark.parametrize("event_type", ["account.password_reset_requested.v1", "account.password_changed.v1"])
async def test_security_email_is_sent_once_without_in_app_or_message_storage(notification_context, monkeypatch, event_type):
    monkeypatch.setattr(settings, "public_frontend_url", "https://shop.example.test")
    session = notification_context["db_session"]
    sender = Email()
    event = SecurityEmailEvent(event_id=uuid.uuid4(), reset_id=uuid.uuid4(),
                               user_id=notification_context["user_id"], event_type=event_type)
    for _ in range(2):
        await send_security_email(session, event, Contacts(), sender)
        await session.commit()
    assert len(sender.calls) == 1
    recipient, subject, html, body, _ = sender.calls[0]
    assert recipient == "buyer@example.test" and "JebicksonShop" in subject
    if event_type.endswith("_requested.v1"):
        assert "https://shop.example.test/reset-password#token=" in html
        assert "Reset Password" in html
    else:
        assert "password was changed" in body and "#token=" not in html
    assert await session.scalar(select(func.count()).select_from(Notification)) == 0
    assert await session.scalar(select(func.count()).select_from(EmailDelivery)) == 0
    assert (await session.get(SecurityEmailReceipt, event.event_id)).event_id == event.event_id
