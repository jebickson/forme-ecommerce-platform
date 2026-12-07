import pytest
from app.config import settings
from app.models import AdminAuditLog
from app.services import DeliveryService
from sqlalchemy import select


@pytest.mark.asyncio
async def test_admin_shipments_are_protected_and_updates_are_audited(
    delivery_context,
    payment_event,
    monkeypatch,
):
    client = delivery_context["client"]
    shipment = await DeliveryService(
        delivery_context["db_session"]
    ).create_from_payment_event(payment_event)
    monkeypatch.setattr(settings, "admin_user_ids", "")
    forbidden = await client.get("/admin/shipments")
    assert forbidden.status_code == 403

    monkeypatch.setattr(
        settings,
        "admin_user_ids",
        str(delivery_context["user_id"]),
    )
    page = await client.get("/admin/shipments")
    update = await client.patch(
        f"/admin/shipments/{shipment.id}/status",
        json={"status": "Packed"},
    )

    assert page.status_code == 200
    assert page.json()["total"] == 1
    assert update.status_code == 200
    log = await delivery_context["db_session"].scalar(
        select(AdminAuditLog).where(
            AdminAuditLog.action == "shipment.status_updated"
        )
    )
    assert log is not None
    assert log.details == {"from": "Processing", "to": "Packed"}
