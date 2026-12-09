from __future__ import annotations

import asyncio
import hmac
import json
import logging
import os
import uuid
from html import escape
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any

import aio_pika
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import FileResponse
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import AsyncSessionLocal, get_db
from app.dependencies import AdminUserId, UserId
from app.models import CreditNote, Invoice, Order, OrderOutboxEvent

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Invoices"])
admin_router = APIRouter(prefix="/admin/invoices", tags=["Invoice Administration"])


def _money(value: Decimal | str | int) -> str:
    amount = Decimal(str(value))
    symbol = "₹" if _register_rupee_font() else "INR "
    return f"{symbol}{amount:,.2f}"


def _register_rupee_font() -> bool:
    if "DejaVu" in pdfmetrics.getRegisteredFontNames():
        return True
    for font_path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "C:/Windows/Fonts/arial.ttf",
    ):
        if os.path.isfile(font_path):
            pdfmetrics.registerFont(TTFont("DejaVu", font_path))
            return True
    return False


def render_invoice(snapshot: dict[str, Any], invoice_number: str) -> bytes:
    from io import BytesIO

    output = BytesIO()
    doc = SimpleDocTemplate(output, pagesize=A4, rightMargin=18 * mm, leftMargin=18 * mm,
                            topMargin=18 * mm, bottomMargin=18 * mm, title=f"Invoice {invoice_number}",
                            author=settings.invoice_business_name)
    styles = getSampleStyleSheet()
    body = ParagraphStyle("InvoiceBody", parent=styles["BodyText"], fontName="DejaVu" if _register_rupee_font() else "Helvetica", leading=14)
    title = ParagraphStyle("InvoiceTitle", parent=styles["Title"], textColor=colors.HexColor("#526b56"),
                           fontName="DejaVu" if _register_rupee_font() else "Helvetica-Bold", alignment=TA_RIGHT)
    invoice_heading = "TAX INVOICE" if settings.invoice_gst_number else "INVOICE"
    story = [Table([[Paragraph(f"<font color='#526b56'><b>jebicksonshop</b><font color='#a8b99a'>.</font></font><br/>Thoughtful design, for everyday living", body),
                     Paragraph(invoice_heading, title)]], colWidths=[95 * mm, 75 * mm], style=TableStyle([
                         ("VALIGN", (0, 0), (-1, -1), "TOP"), ("ALIGN", (1, 0), (1, 0), "RIGHT"),
                         ("BOTTOMPADDING", (0, 0), (-1, -1), 12), ("LINEBELOW", (0, 0), (-1, -1), 1, colors.HexColor("#dbe4d9"))]))]
    business_rows = ([settings.invoice_business_name] if settings.invoice_business_name != "JebicksonShop" else [])
    business_rows += [value for value in (settings.invoice_business_address, settings.invoice_business_email, settings.invoice_business_phone) if value]
    if settings.invoice_gst_number:
        business_rows.append(f"GSTIN: {settings.invoice_gst_number}")
    if business_rows:
        story.append(Paragraph("<br/>".join(escape(value) for value in business_rows), body))
    story += [Spacer(1, 8 * mm)]
    address = snapshot["billing_address"]
    address_text = "<br/>".join(escape(str(address[key])) for key in ("recipient_name", "address_line1", "address_line2", "city", "state", "postal_code", "country", "phone") if address.get(key))
    metadata = [[Paragraph(f"<b>Invoice number</b><br/>{invoice_number}", body),
                 Paragraph(f"<b>Invoice date</b><br/>{snapshot['invoice_date']}", body),
                 Paragraph(f"<b>Order ID</b><br/>{snapshot['order_number']}", body)],
                [Paragraph(f"<b>Bill to / Ship to</b><br/>{address_text}", body), "", ""]]
    story.append(Table(metadata, colWidths=[56 * mm, 56 * mm, 58 * mm], style=TableStyle([
        ("SPAN", (0, 1), (2, 1)), ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f6f8f4")),
        ("BOX", (0, 0), (-1, -1), .5, colors.HexColor("#dbe4d9")), ("INNERGRID", (0, 0), (-1, -1), .35, colors.HexColor("#e3e8e1")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9), ("TOPPADDING", (0, 0), (-1, -1), 9), ("BOTTOMPADDING", (0, 0), (-1, -1), 9)])))
    story += [Spacer(1, 8 * mm)]
    rows: list[list[Any]] = [["Product", "Qty", "Unit price", "Amount"]]
    for item in snapshot["items"]:
        rows.append([Paragraph(escape(str(item["product_name"])), body), str(item["quantity"]), _money(item["unit_price"]), _money(item["line_subtotal"])])
    table = Table(rows, repeatRows=1, colWidths=[84 * mm, 18 * mm, 34 * mm, 34 * mm])
    table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#526b56")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONTNAME", (0, 0), (-1, -1), "DejaVu" if _register_rupee_font() else "Helvetica"),
        ("GRID", (0, 0), (-1, -1), .35, colors.HexColor("#dbe4d9")), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#fafbf9")]),
        ("ALIGN", (1, 1), (-1, -1), "RIGHT"), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
    story.append(table)
    coupon_label = f" ({escape(str(snapshot['coupon_code']))})" if snapshot.get("coupon_code") else ""
    summary = [["Product subtotal", _money(snapshot["product_subtotal"])],
               [f"Coupon discount{coupon_label}", f"−{_money(snapshot['discount_amount'])}"],
               ["Shipping charged", _money(snapshot["shipping_amount"])],
               ["Taxes separately charged", _money(snapshot["tax_amount"])],
               ["Amount paid", _money(snapshot["paid_amount"])]]
    totals = Table(summary, colWidths=[130 * mm, 40 * mm], hAlign="RIGHT")
    totals.setStyle(TableStyle([("ALIGN", (1, 0), (1, -1), "RIGHT"), ("LINEABOVE", (0, -1), (-1, -1), 1.2, colors.HexColor("#526b56")),
        ("FONTNAME", (0, -1), (-1, -1), "DejaVu" if _register_rupee_font() else "Helvetica-Bold"), ("TOPPADDING", (0, 0), (-1, -1), 7)]))
    story += [Spacer(1, 5 * mm), totals, Spacer(1, 6 * mm),
              Paragraph(f"Payment method: {snapshot['payment_method']} &nbsp;&nbsp; Payment reference: {snapshot['payment_reference']}", body),
              Spacer(1, 3 * mm), Paragraph("Shipping and separately charged tax are shown as zero because checkout did not collect separate amounts. Tax registration details are shown only when configured.", styles["Italic"])]
    doc.build(story)
    return output.getvalue()


def render_credit_note(snapshot: dict[str, Any], note_number: str) -> bytes:
    from io import BytesIO
    output = BytesIO()
    doc = SimpleDocTemplate(output, pagesize=A4, rightMargin=20 * mm, leftMargin=20 * mm, title=f"Credit note {note_number}")
    styles = getSampleStyleSheet()
    body = ParagraphStyle("CreditBody", parent=styles["BodyText"], fontName="DejaVu" if _register_rupee_font() else "Helvetica", leading=15)
    title = ParagraphStyle("CreditTitle", parent=styles["Title"], textColor=colors.HexColor("#526b56"), fontName="DejaVu" if _register_rupee_font() else "Helvetica-Bold", alignment=TA_RIGHT)
    story = [Table([[Paragraph(f"<font color='#526b56'><b>jebicksonshop</b><font color='#a8b99a'>.</font></font><br/>Reference to original invoice {escape(snapshot['invoice_number'])}", body), Paragraph("CREDIT NOTE", title)]], colWidths=[105 * mm, 65 * mm]),
             Spacer(1, 12 * mm), Paragraph(f"<b>Credit note:</b> {escape(note_number)}<br/><b>Issued:</b> {escape(snapshot['issued_at'])}<br/><b>Order:</b> {escape(snapshot['order_number'])}<br/><b>Refund reference:</b> {escape(snapshot['refund_reference'])}", body),
             Spacer(1, 10 * mm)]
    table = Table([["Refund amount", _money(Decimal(snapshot["amount_paise"]) / 100)]], colWidths=[130 * mm, 40 * mm])
    table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f6f8f4")), ("BOX", (0, 0), (-1, -1), .5, colors.HexColor("#dbe4d9")), ("ALIGN", (1, 0), (1, 0), "RIGHT"), ("FONTNAME", (0, 0), (-1, -1), "DejaVu" if _register_rupee_font() else "Helvetica-Bold"), ("PADDING", (0, 0), (-1, -1), 10)]))
    story += [table, Spacer(1, 10 * mm), Paragraph("This credit note records a refund confirmed by the payment provider. It does not change the original invoice.", body)]
    doc.build(story)
    return output.getvalue()


def _snapshot(order: Order, payment_id: str, invoice_date: datetime) -> dict[str, Any]:
    address = dict(order.shipping_address)
    subtotal = sum((Decimal(item.line_subtotal) for item in order.items), Decimal("0.00"))
    paid = Decimal(order.subtotal)
    discount = Decimal(order.discount_amount or 0)
    return {"order_id": str(order.id), "order_number": order.order_number,
            "user_id": str(order.user_id), "invoice_date": invoice_date.isoformat(),
            "currency": order.currency, "billing_address": address, "shipping_address": address,
            "items": [{"product_id": str(item.product_id), "product_name": item.product_name,
                       "sku": item.sku, "quantity": item.quantity,
                       "unit_price": str(item.unit_price), "line_subtotal": str(item.line_subtotal)} for item in order.items],
            "product_subtotal": str(subtotal), "coupon_code": order.coupon_code,
            "discount_amount": str(discount), "shipping_amount": "0.00", "tax_amount": "0.00",
            "paid_amount": str(paid), "payment_method": "Razorpay", "payment_reference": payment_id}


async def generate_for_payment(order_id: uuid.UUID, user_id: uuid.UUID, payment_id: str, paid_amount: Decimal,
                              session_factory=AsyncSessionLocal) -> Invoice:
    async with session_factory() as session:
        async with session.begin():
            order = await session.scalar(select(Order).where(Order.id == order_id).with_for_update())
            if order is None or order.user_id != user_id or order.status != "paid" or order.payment_reference != payment_id or Decimal(order.subtotal) != paid_amount:
                raise ValueError("Captured payment did not match the confirmed order snapshot.")
            invoice = await session.scalar(select(Invoice).where(Invoice.order_id == order_id).with_for_update())
            if invoice is None:
                now = datetime.now(UTC)
                invoice = Invoice(id=uuid.uuid4(), order_id=order.id, user_id=order.user_id,
                                  invoice_number=f"JBS-{now:%Y}-{uuid.uuid4().hex.upper()}",
                                  status="pending", snapshot=_snapshot(order, payment_id, now))
                session.add(invoice)
                await session.flush()
            if invoice.status == "generated":
                return invoice
            if invoice.status == "generating" and invoice.generation_started_at and invoice.generation_started_at > datetime.now(UTC) - timedelta(minutes=5):
                return invoice
            invoice.status = "generating"
            invoice.generation_started_at = datetime.now(UTC)
            invoice.failure_reason = None
            invoice_id, invoice_number, snapshot = invoice.id, invoice.invoice_number, dict(invoice.snapshot)
    try:
        pdf = await asyncio.to_thread(render_invoice, snapshot, invoice_number)
        root = Path(settings.invoice_storage_path).resolve()
        root.mkdir(parents=True, exist_ok=True)
        final_path = root / f"{invoice_id}.pdf"
        temp_path = root / f".{invoice_id}.{uuid.uuid4().hex}.tmp"
        await asyncio.to_thread(temp_path.write_bytes, pdf)
        await asyncio.to_thread(os.replace, temp_path, final_path)
        async with session_factory() as session, session.begin():
            invoice = await session.scalar(select(Invoice).where(Invoice.id == invoice_id).with_for_update())
            if invoice is None:
                raise RuntimeError("Invoice record disappeared during generation.")
            invoice.storage_key = final_path.name
            invoice.status = "generated"
            invoice.generated_at = datetime.now(UTC)
            invoice.generation_started_at = None
            event_id = uuid.uuid5(uuid.NAMESPACE_URL, f"invoice.generated:{invoice.id}")
            invoice.email_event_id = event_id
            from app.models import OrderOutboxEvent
            session.add(OrderOutboxEvent(event_key=f"invoice.generated:{invoice.id}", event_type="invoice.generated.v1",
                payload={"event_id": str(event_id), "event_type": "invoice.generated.v1", "user_id": str(invoice.user_id),
                         "order_id": str(invoice.order_id), "order_number": snapshot["order_number"],
                         "invoice_id": str(invoice.id), "invoice_number": invoice.invoice_number,
                         "amount_paise": int(Decimal(snapshot["paid_amount"]) * 100), "currency": "INR"}))
        return invoice
    except Exception as error:
        logger.warning("Invoice generation failed for %s (%s).", invoice_id, type(error).__name__)
        async with session_factory() as session, session.begin():
            invoice = await session.scalar(select(Invoice).where(Invoice.id == invoice_id).with_for_update())
            if invoice is not None:
                invoice.status = "failed"
                invoice.generation_started_at = None
                invoice.failure_reason = type(error).__name__[:120]
        raise


async def generate_credit_note(order_id: uuid.UUID, user_id: uuid.UUID, payment_id: str,
                               refund_id: str, amount_paise: int,
                               session_factory=AsyncSessionLocal) -> CreditNote:
    if amount_paise < 100:
        raise ValueError("Confirmed refund amount is invalid.")
    async with session_factory() as session, session.begin():
        invoice = await session.scalar(select(Invoice).where(Invoice.order_id == order_id, Invoice.user_id == user_id).with_for_update())
        if invoice is None or invoice.status != "generated" or invoice.snapshot["payment_reference"] != payment_id:
            raise ValueError("A matching generated invoice is required for a confirmed refund.")
        if amount_paise > int(Decimal(invoice.snapshot["paid_amount"]) * 100):
            raise ValueError("Confirmed refund exceeds the captured invoice total.")
        note = await session.scalar(select(CreditNote).where(CreditNote.refund_reference == refund_id).with_for_update())
        if note is not None and note.status == "generated":
            return note
        now = datetime.now(UTC)
        if note is None:
            note = CreditNote(id=uuid.uuid4(), invoice_id=invoice.id, order_id=order_id, user_id=user_id,
                              refund_reference=refund_id, credit_note_number=f"JBS-CN-{now:%Y}-{uuid.uuid4().hex.upper()}",
                              amount_paise=amount_paise, status="pending", snapshot={
                                  "invoice_number": invoice.invoice_number, "order_number": invoice.snapshot["order_number"],
                                  "payment_reference": payment_id, "refund_reference": refund_id,
                                  "amount_paise": amount_paise, "issued_at": now.isoformat()})
            session.add(note)
            await session.flush()
        note.status = "pending"
        note_id, note_number, snapshot = note.id, note.credit_note_number, dict(note.snapshot)
    try:
        pdf = await asyncio.to_thread(render_credit_note, snapshot, note_number)
        root = Path(settings.invoice_storage_path).resolve()
        root.mkdir(parents=True, exist_ok=True)
        final_path = root / f"{note_id}.pdf"
        temp_path = root / f".{note_id}.{uuid.uuid4().hex}.tmp"
        await asyncio.to_thread(temp_path.write_bytes, pdf)
        await asyncio.to_thread(os.replace, temp_path, final_path)
        async with session_factory() as session, session.begin():
            note = await session.scalar(select(CreditNote).where(CreditNote.id == note_id).with_for_update())
            note.storage_key = final_path.name
            note.status = "generated"
            note.generated_at = datetime.now(UTC)
            event_id = uuid.uuid5(uuid.NAMESPACE_URL, f"credit-note.generated:{note.id}")
            session.add(OrderOutboxEvent(event_key=f"credit-note.generated:{note.id}", event_type="credit-note.generated.v1",
                payload={"event_id": str(event_id), "event_type": "credit-note.generated.v1", "user_id": str(note.user_id),
                         "order_id": str(note.order_id), "order_number": snapshot["order_number"],
                         "credit_note_id": str(note.id), "credit_note_number": note.credit_note_number,
                         "invoice_number": snapshot["invoice_number"], "amount_paise": amount_paise, "currency": "INR"}))
        return note
    except Exception:
        async with session_factory() as session, session.begin():
            note = await session.scalar(select(CreditNote).where(CreditNote.id == note_id).with_for_update())
            if note is not None:
                note.status = "failed"
        raise


async def consume_payment_events() -> None:
    while True:
        connection = None
        try:
            from app.config import settings
            from urllib.parse import quote
            url = f"amqp://{quote(settings.rabbitmq_user, safe='')}:{quote(settings.rabbitmq_password, safe='')}@{settings.rabbitmq_host}:{settings.rabbitmq_port}/"
            connection = await aio_pika.connect_robust(url, timeout=5)
            channel = await connection.channel()
            exchange = await channel.declare_exchange(settings.domain_event_exchange, aio_pika.ExchangeType.TOPIC, durable=True)
            queue = await channel.declare_queue("forme.order.invoices.v1", durable=True)
            await queue.bind(exchange, routing_key="payment.completed.v1")
            await queue.bind(exchange, routing_key="refund.completed.v1")
            async with queue.iterator() as iterator:
                async for message in iterator:
                    try:
                        data = json.loads(message.body)
                        if data.get("event_type") == "payment.completed.v1":
                            await generate_for_payment(uuid.UUID(data["order_id"]), uuid.UUID(data["user_id"]), data["payment_id"], Decimal(data["subtotal"]))
                        elif data.get("event_type") == "refund.completed.v1" and data.get("status") == "processed":
                            await generate_credit_note(uuid.UUID(data["order_id"]), uuid.UUID(data["user_id"]), data["payment_reference"], data["refund_reference"], int(data["amount_paise"]))
                    except asyncio.CancelledError:
                        raise
                    except Exception as error:
                        logger.warning("Invoice payment event could not be processed (%s).", type(error).__name__)
                    await message.ack()
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.warning("Invoice event consumer disconnected (%s); retrying.", type(error).__name__)
            await asyncio.sleep(3)
        finally:
            if connection is not None and not connection.is_closed:
                await connection.close()


def _response(invoice: Invoice) -> dict[str, Any]:
    return {"id": invoice.id, "order_id": invoice.order_id, "user_id": invoice.user_id,
            "invoice_number": invoice.invoice_number, "status": invoice.status,
            "amount": invoice.snapshot["paid_amount"], "currency": invoice.snapshot["currency"],
            "customer_name": invoice.snapshot["billing_address"].get("recipient_name", ""),
            "order_number": invoice.snapshot["order_number"], "created_at": invoice.created_at,
            "generated_at": invoice.generated_at, "failure_reason": invoice.failure_reason}


@router.get("/orders/{order_id}/invoice")
async def get_customer_invoice(order_id: uuid.UUID, user_id: UserId,
                               session: Annotated[AsyncSession, Depends(get_db)]) -> dict[str, Any]:
    invoice = await session.scalar(select(Invoice).where(Invoice.order_id == order_id, Invoice.user_id == user_id))
    if invoice is None:
        order = await session.scalar(select(Order.id).where(Order.id == order_id, Order.user_id == user_id, Order.payment_reference.is_not(None)))
        if order is None:
            raise HTTPException(404, "Invoice was not found.")
        return {"status": "pending", "invoice_number": None}
    return _response(invoice)


@router.get("/orders/{order_id}/invoice/download")
async def download_customer_invoice(order_id: uuid.UUID, user_id: UserId,
                                    session: Annotated[AsyncSession, Depends(get_db)]) -> Response:
    invoice = await session.scalar(select(Invoice).where(Invoice.order_id == order_id, Invoice.user_id == user_id))
    if invoice is None or invoice.status != "generated" or not invoice.storage_key:
        raise HTTPException(404, "A generated invoice is not available for this order yet.")
    path = Path(settings.invoice_storage_path).resolve() / invoice.storage_key
    if not path.is_file():
        raise HTTPException(503, "The invoice file is temporarily unavailable.")
    return FileResponse(path, media_type="application/pdf", filename=f"{invoice.invoice_number}.pdf")


@router.get("/internal/invoices/{invoice_id}/pdf")
async def download_internal_invoice(invoice_id: uuid.UUID,
    session: Annotated[AsyncSession, Depends(get_db)],
    x_invoice_service_token: Annotated[str | None, Header(alias="X-Invoice-Service-Token")] = None,
    ) -> Response:
    if not settings.invoice_service_token or not hmac.compare_digest(
        (x_invoice_service_token or "").encode(), settings.invoice_service_token.encode()
    ):
        raise HTTPException(403, "Invoice service authorization failed.")
    invoice = await session.get(Invoice, invoice_id)
    if invoice is None or invoice.status != "generated" or not invoice.storage_key:
        raise HTTPException(404, "Invoice file was not found.")
    path = Path(settings.invoice_storage_path).resolve() / invoice.storage_key
    if not path.is_file():
        raise HTTPException(404, "Invoice file was not found.")
    return FileResponse(path, media_type="application/pdf", filename=f"{invoice.invoice_number}.pdf")


@router.get("/orders/{order_id}/credit-notes")
async def customer_credit_notes(order_id: uuid.UUID, user_id: UserId,
    session: Annotated[AsyncSession, Depends(get_db)]) -> list[dict[str, Any]]:
    rows = await session.scalars(select(CreditNote).where(CreditNote.order_id == order_id, CreditNote.user_id == user_id).order_by(CreditNote.created_at))
    return [{"id": note.id, "credit_note_number": note.credit_note_number, "invoice_number": note.snapshot["invoice_number"],
             "amount": str(Decimal(note.amount_paise) / 100), "status": note.status, "created_at": note.created_at} for note in rows.all()]


@router.get("/orders/{order_id}/credit-notes/{note_id}/download")
async def customer_download_credit_note(order_id: uuid.UUID, note_id: uuid.UUID, user_id: UserId,
    session: Annotated[AsyncSession, Depends(get_db)]) -> Response:
    note = await session.scalar(select(CreditNote).where(CreditNote.id == note_id, CreditNote.order_id == order_id, CreditNote.user_id == user_id))
    if note is None or note.status != "generated" or not note.storage_key:
        raise HTTPException(404, "Credit note was not found.")
    return FileResponse(Path(settings.invoice_storage_path).resolve() / note.storage_key, media_type="application/pdf", filename=f"{note.credit_note_number}.pdf")


@router.get("/internal/credit-notes/{note_id}/pdf")
async def internal_credit_note_pdf(note_id: uuid.UUID, session: Annotated[AsyncSession, Depends(get_db)],
    x_invoice_service_token: Annotated[str | None, Header(alias="X-Invoice-Service-Token")] = None) -> Response:
    if not settings.invoice_service_token or not hmac.compare_digest(
        (x_invoice_service_token or "").encode(), settings.invoice_service_token.encode()
    ):
        raise HTTPException(403, "Invoice service authorization failed.")
    note = await session.get(CreditNote, note_id)
    if note is None or note.status != "generated" or not note.storage_key:
        raise HTTPException(404, "Credit note was not found.")
    return FileResponse(Path(settings.invoice_storage_path).resolve() / note.storage_key, media_type="application/pdf", filename=f"{note.credit_note_number}.pdf")


@admin_router.get("")
async def list_invoices(_admin: AdminUserId, session: Annotated[AsyncSession, Depends(get_db)],
    q: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    status: Annotated[str | None, Query(max_length=16)] = None,
    offset: Annotated[int, Query(ge=0)] = 0, limit: Annotated[int, Query(ge=1, le=100)] = 20) -> dict[str, Any]:
    query = select(Invoice).order_by(Invoice.created_at.desc())
    count_query = select(func.count()).select_from(Invoice)
    if q:
        term = f"%{q}%"
        filter_clause = or_(Invoice.invoice_number.ilike(term), Invoice.snapshot["order_number"].as_string().ilike(term), Invoice.snapshot["billing_address"]["recipient_name"].as_string().ilike(term))
        query, count_query = query.where(filter_clause), count_query.where(filter_clause)
    if status:
        query, count_query = query.where(Invoice.status == status), count_query.where(Invoice.status == status)
    rows = await session.scalars(query.offset(offset).limit(limit))
    total = await session.scalar(count_query)
    return {"items": [_response(row) for row in rows.all()], "total": total or 0, "offset": offset, "limit": limit}


@admin_router.get("/credit-notes")
async def admin_credit_notes(_admin: AdminUserId, session: Annotated[AsyncSession, Depends(get_db)],
    q: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    status: Annotated[str | None, Query(max_length=16)] = None,
    offset: Annotated[int, Query(ge=0)] = 0, limit: Annotated[int, Query(ge=1, le=100)] = 20) -> dict[str, Any]:
    query = select(CreditNote).order_by(CreditNote.created_at.desc())
    count_query = select(func.count()).select_from(CreditNote)
    if q:
        term = f"%{q}%"
        clause = or_(CreditNote.credit_note_number.ilike(term), CreditNote.refund_reference.ilike(term), CreditNote.snapshot["order_number"].as_string().ilike(term))
        query, count_query = query.where(clause), count_query.where(clause)
    if status:
        query, count_query = query.where(CreditNote.status == status), count_query.where(CreditNote.status == status)
    rows = await session.scalars(query.offset(offset).limit(limit))
    total = await session.scalar(count_query)
    return {"items": [{"id": note.id, "credit_note_number": note.credit_note_number, "invoice_number": note.snapshot["invoice_number"],
                        "order_number": note.snapshot["order_number"], "refund_reference": note.refund_reference,
                        "amount": str(Decimal(note.amount_paise) / 100), "status": note.status, "created_at": note.created_at} for note in rows.all()],
            "total": total or 0, "offset": offset, "limit": limit}


@admin_router.get("/credit-notes/{note_id}/download")
async def admin_download_credit_note(note_id: uuid.UUID, _admin: AdminUserId,
    session: Annotated[AsyncSession, Depends(get_db)]) -> Response:
    note = await session.get(CreditNote, note_id)
    if note is None or note.status != "generated" or not note.storage_key:
        raise HTTPException(404, "Credit note was not found.")
    return FileResponse(Path(settings.invoice_storage_path).resolve() / note.storage_key, media_type="application/pdf", filename=f"{note.credit_note_number}.pdf")


@admin_router.get("/{invoice_id}/download")
async def admin_download_invoice(invoice_id: uuid.UUID, _admin: AdminUserId,
    session: Annotated[AsyncSession, Depends(get_db)]) -> Response:
    invoice = await session.get(Invoice, invoice_id)
    if invoice is None or invoice.status != "generated" or not invoice.storage_key:
        raise HTTPException(404, "A generated invoice is not available.")
    path = Path(settings.invoice_storage_path).resolve() / invoice.storage_key
    if not path.is_file():
        raise HTTPException(503, "The invoice file is temporarily unavailable.")
    return FileResponse(path, media_type="application/pdf", filename=f"{invoice.invoice_number}.pdf")


@admin_router.post("/{invoice_id}/retry", status_code=202)
async def retry_invoice(invoice_id: uuid.UUID, _admin: AdminUserId,
    session: Annotated[AsyncSession, Depends(get_db)]) -> dict[str, str]:
    invoice = await session.scalar(select(Invoice).where(Invoice.id == invoice_id).with_for_update())
    if invoice is None:
        raise HTTPException(404, "Invoice was not found.")
    if invoice.status == "generated":
        return {"status": "generated"}
    if invoice.status == "pending" or (invoice.status == "generating" and invoice.generation_started_at and invoice.generation_started_at > datetime.now(UTC) - timedelta(minutes=5)):
        raise HTTPException(409, "Invoice generation is already in progress.")
    invoice.retry_count += 1
    invoice.last_retry_at = datetime.now(UTC)
    await session.commit()
    try:
        await generate_for_payment(invoice.order_id, invoice.user_id, invoice.snapshot["payment_reference"], Decimal(invoice.snapshot["paid_amount"]))
    except Exception:
        raise HTTPException(503, "Invoice retry failed; it can be retried again.") from None
    return {"status": "generated"}
