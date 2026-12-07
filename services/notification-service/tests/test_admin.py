import uuid

import pytest
from app.config import settings
from app.models import EmailDelivery, Notification


@pytest.mark.asyncio
async def test_email_delivery_monitor_is_admin_only_and_redacts_recipient(
    notification_context,
    monkeypatch,
):
    user_id = notification_context["user_id"]
    session = notification_context["db_session"]
    event_id = uuid.uuid4()
    notification = Notification(
        id=uuid.uuid4(),
        event_id=event_id,
        user_id=user_id,
        event_type="payment.completed.v1",
        title="Payment confirmed",
        message="Synthetic test notification",
        data={},
        email_status="failed",
    )
    session.add(notification)
    await session.flush()
    session.add(
        EmailDelivery(
            id=uuid.uuid4(),
            notification_id=notification.id,
            event_id=event_id,
            user_id=user_id,
            recipient_email="customer@example.test",
            recipient_key="a" * 64,
            channel="brevo",
            status="failed",
            payload={},
            error_details="brevo:503:temporary_error",
        )
    )
    await session.flush()
    monkeypatch.setattr(settings, "admin_user_ids", "")
    client = notification_context["client"]
    forbidden = await client.get("/admin/email-deliveries")
    assert forbidden.status_code == 403

    monkeypatch.setattr(settings, "admin_user_ids", str(user_id))
    response = await client.get("/admin/email-deliveries?status=failed")

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["error_details"] == "brevo:503:temporary_error"
    assert "recipient_email" not in body["items"][0]
