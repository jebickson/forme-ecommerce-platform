from decimal import Decimal
import uuid
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models import CreditNote, Invoice, Order, OrderOutboxEvent
from app.config import settings
from app.routers.invoices import generate_credit_note, generate_for_payment, render_invoice


@pytest.mark.asyncio
async def test_verified_capture_generates_one_coupon_adjusted_invoice(test_context, address_payload, monkeypatch, tmp_path):
    client = test_context["client"]
    created_address = await client.post("/addresses", json=address_payload)
    order_result = await client.post("/orders", json={"address_id": created_address.json()["id"]}, headers={"Idempotency-Key": "invoice-order-0001"})
    order_id = order_result.json()["order"]["id"]
    order = await test_context["db_session"].get(Order, uuid.UUID(order_id))
    order.status = "paid"
    order.payment_reference = "pay_test_invoice_1"
    order.subtotal = Decimal("210.00")
    order.discount_amount = Decimal("41.00")
    order.coupon_code = "SAVE41"
    await test_context["db_session"].commit()

    factory = async_sessionmaker(bind=test_context["db_session"].bind, expire_on_commit=False)
    monkeypatch.setattr("app.routers.invoices.settings.invoice_storage_path", str(tmp_path))
    invoice = await generate_for_payment(order.id, order.user_id, order.payment_reference, order.subtotal, factory)
    repeated = await generate_for_payment(order.id, order.user_id, order.payment_reference, order.subtotal, factory)
    assert repeated.id == invoice.id
    assert invoice.status == "generated"
    assert invoice.snapshot["discount_amount"] == "41.00"
    assert invoice.snapshot["paid_amount"] == "210.00"
    assert invoice.snapshot["payment_reference"] == "pay_test_invoice_1"
    assert (tmp_path / invoice.storage_key).read_bytes().startswith(b"%PDF-")
    events = await test_context["db_session"].scalars(select(OrderOutboxEvent).where(OrderOutboxEvent.event_type == "invoice.generated.v1"))
    assert len(events.all()) == 1
    note = await generate_credit_note(order.id, order.user_id, order.payment_reference, "rfnd_test_1", 5000, factory)
    note_again = await generate_credit_note(order.id, order.user_id, order.payment_reference, "rfnd_test_1", 5000, factory)
    assert note.id == note_again.id
    assert note.status == "generated"
    assert note.snapshot["invoice_number"] == invoice.invoice_number
    assert note.amount_paise == 5000
    assert (tmp_path / note.storage_key).read_bytes().startswith(b"%PDF-")
    assert note.snapshot["amount_paise"] == 5000
    credit_notes = await test_context["db_session"].scalars(select(CreditNote).where(CreditNote.refund_reference == "rfnd_test_1"))
    assert len(credit_notes.all()) == 1
    visible_notes = await client.get(f"/orders/{order.id}/credit-notes")
    assert visible_notes.status_code == 200
    assert visible_notes.json()[0]["credit_note_number"] == note.credit_note_number
    note_download = await client.get(f"/orders/{order.id}/credit-notes/{note.id}/download")
    assert note_download.content.startswith(b"%PDF-")
    assert (await client.get(f"/internal/invoices/{invoice.id}/pdf")).status_code == 403
    response = await client.get(f"/orders/{order.id}/invoice")
    assert response.json()["invoice_number"] == invoice.invoice_number
    download = await client.get(f"/orders/{order.id}/invoice/download")
    assert download.content.startswith(b"%PDF-")


@pytest.mark.asyncio
async def test_invoice_download_is_order_owner_only(test_context, address_payload, monkeypatch, tmp_path):
    client = test_context["client"]
    address = (await client.post("/addresses", json=address_payload)).json()
    order = (await client.post("/orders", json={"address_id": address["id"]}, headers={"Idempotency-Key": "invoice-owner-test-1"})).json()["order"]
    row = await test_context["db_session"].get(Order, uuid.UUID(order["id"]))
    row.status = "paid"
    row.payment_reference = "pay_invoice_owner"
    await test_context["db_session"].commit()
    factory = async_sessionmaker(bind=test_context["db_session"].bind, expire_on_commit=False)
    monkeypatch.setattr("app.routers.invoices.settings.invoice_storage_path", str(tmp_path))
    invoice = await generate_for_payment(row.id, row.user_id, row.payment_reference, row.subtotal, factory)
    note = await generate_credit_note(row.id, row.user_id, row.payment_reference, "rfnd_owner_check", 5000, factory)
    other = __import__("uuid").uuid4()
    test_context["identity"]["user_id"] = other
    assert (await client.get(f"/orders/{row.id}/invoice")).status_code == 404
    assert (await client.get(f"/orders/{row.id}/invoice/download")).status_code == 404
    assert (await client.get(f"/orders/{row.id}/credit-notes")).status_code == 200
    assert (await client.get(f"/orders/{row.id}/credit-notes/{note.id}/download")).status_code == 404
    assert invoice.user_id != other


@pytest.mark.asyncio
async def test_invoice_admin_api_requires_configured_admin(test_context, monkeypatch):
    client = test_context["client"]
    monkeypatch.setattr(settings, "admin_user_ids", "")
    assert (await client.get("/admin/invoices")).status_code == 403
    monkeypatch.setattr(settings, "admin_user_ids", str(test_context["user_id"]))
    result = await client.get("/admin/invoices")
    assert result.status_code == 200
    assert "items" in result.json()


def test_invoice_pdf_renders_multiple_pages():
    snapshot = {"billing_address": {"recipient_name": "Asha", "address_line1": "42 Street", "city": "Pune", "state": "Maharashtra", "postal_code": "411001", "country": "India"},
                "invoice_date": "2026-12-07", "order_number": "JBS-ORDER", "items": [], "product_subtotal": "0.00",
                "coupon_code": None, "discount_amount": "0.00", "shipping_amount": "0.00", "tax_amount": "0.00",
                "paid_amount": "0.00", "payment_method": "Razorpay", "payment_reference": "pay_test"}
    snapshot["items"] = [{"product_name": f"Product {index}", "quantity": 1, "unit_price": "1.00", "line_subtotal": "1.00"} for index in range(100)]
    pdf = render_invoice(snapshot, "JBS-TEST")
    assert pdf.startswith(b"%PDF-")
    assert len(__import__("re").findall(rb"/Type\s*/Page\b", pdf)) > 1
