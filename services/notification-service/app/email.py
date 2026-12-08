import asyncio
import base64
import hashlib
import html
import logging
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr
from typing import Any

import httpx
import resend
from resend.exceptions import ResendError
from resend.http_client_requests import RequestsClient

from app.config import settings

logger = logging.getLogger(__name__)
RESEND_TEST_SENDER = "onboarding@resend.dev"
BREVO_API_URL = "https://api.brevo.com/v3/smtp/email"


@dataclass(frozen=True)
class EmailContent:
    subject: str
    html_body: str
    text_body: str


@dataclass(frozen=True)
class SendReceipt:
    provider_message_id: str | None


@dataclass(frozen=True)
class EmailAttachment:
    filename: str
    content: bytes
    content_type: str = "application/pdf"


class ResendRecipientNotAllowed(Exception):
    pass


class BrevoRecipientNotAllowed(Exception):
    pass


class BrevoAPIError(Exception):
    def __init__(self, status_code: int, code: str) -> None:
        super().__init__(f"Brevo returned HTTP {status_code}.")
        self.status_code = status_code
        self.code = code


def build_email_content(
    title: str,
    message: str,
    cta_url: str,
    event_data: dict[str, Any] | None = None,
    *,
    cta_label: str = "View your order",
) -> EmailContent:
    event_data = event_data or {}
    safe_title = html.escape(title)
    safe_message = html.escape(message)
    safe_url = html.escape(cta_url, quote=True)
    detail_rows: list[str] = []
    text_rows: list[str] = []

    ticket_reference = event_data.get("ticket_reference")
    if ticket_reference:
        detail_rows.append(_detail_row("Ticket", str(ticket_reference)))
        text_rows.append(f"Ticket: {ticket_reference}")
    ticket_subject = event_data.get("ticket_subject")
    if ticket_subject:
        detail_rows.append(_detail_row("Subject", str(ticket_subject)))
        text_rows.append(f"Subject: {ticket_subject}")

    order_number = event_data.get("order_number")
    if order_number:
        detail_rows.append(_detail_row("Order", str(order_number)))
        text_rows.append(f"Order: {order_number}")

    status_text = event_data.get("status")
    if status_text:
        detail_rows.append(_detail_row("Status", str(status_text)))
        text_rows.append(f"Status: {status_text}")

    discount = _inr(event_data.get("discount_amount"))
    if discount and event_data.get("coupon_code"):
        label = f"Coupon {event_data['coupon_code']}"
        detail_rows.append(_detail_row(label, f"−{discount}"))
        text_rows.append(f"{label}: −{discount}")

    amount = _amount_text(event_data)
    if amount:
        detail_rows.append(_detail_row("Order total", amount))
        text_rows.append(f"Order total: {amount}")

    address = event_data.get("shipping_address")
    if isinstance(address, dict):
        city = address.get("city")
        state = address.get("state")
        delivery_area = ", ".join(str(part) for part in (city, state) if part)
        if delivery_area:
            detail_rows.append(_detail_row("Delivery area", delivery_area))
            text_rows.append(f"Delivery area: {delivery_area}")

    eta = event_data.get("estimated_delivery_at")
    if eta:
        detail_rows.append(_detail_row("Estimated delivery", str(eta)))
        text_rows.append(f"Estimated delivery: {eta}")

    tracking_number = event_data.get("tracking_number")
    if tracking_number:
        detail_rows.append(_detail_row("Tracking", str(tracking_number)))
        text_rows.append(f"Tracking: {tracking_number}")

    product_rows: list[str] = []
    for item in event_data.get("items", []):
        if not isinstance(item, dict):
            continue
        name = str(item.get("product_name", "Product"))
        quantity = item.get("quantity", 1)
        line_total = _inr(item.get("line_subtotal"))
        safe_name = html.escape(name)
        safe_total = html.escape(line_total or "")
        product_rows.append(
            "<tr>"
            '<td style="padding:12px 0;border-bottom:1px solid #e8eee8;'
            f'color:#333a34;font-size:14px">{safe_name} × {html.escape(str(quantity))}'
            "</td>"
            '<td align="right" style="padding:12px 0;border-bottom:1px solid '
            f'#e8eee8;color:#333a34;font-size:14px">{safe_total}</td>'
            "</tr>"
        )
        text_rows.append(f"{name} × {quantity}: {line_total or 'Price unavailable'}")

    details_html = ""
    if detail_rows or product_rows:
        product_section = ""
        if product_rows:
            product_section = (
                '<h2 style="margin:24px 0 4px;color:#303830;font-size:15px">'
                "Items in your order</h2>"
                '<table role="presentation" width="100%" cellspacing="0" '
                f'cellpadding="0">{"".join(product_rows)}</table>'
            )
        details_html = (
            '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
            'style="margin-top:22px;border-top:1px solid #e8eee8">'
            f"{''.join(detail_rows)}</table>{product_section}"
        )

    html_body = f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta name="color-scheme" content="light">
    <title>{safe_title}</title>
  </head>
  <body style="margin:0;background:#f3f5f0;color:#303830;font-family:Arial,Helvetica,sans-serif">
    <table role="presentation" width="100%" cellspacing="0" cellpadding="0"
      style="padding:28px 12px;background:#f3f5f0">
      <tr><td align="center">
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0"
          style="max-width:580px;background:#fff;border:1px solid #e6ebe3;border-radius:20px;overflow:hidden">
          <tr><td style="padding:28px 32px;background:#34443a;color:#fff">
            <div style="font-size:27px;font-weight:700;letter-spacing:-2px">
              jebicksonshop<span style="color:#a8b99a">.</span>
            </div>
            <div style="margin-top:8px;font-size:10px;letter-spacing:2px;color:#e0e8dc">
              THOUGHTFUL OBJECTS, MADE TO LAST
            </div>
          </td></tr>
          <tr><td style="padding:34px 32px 38px">
            <p style="margin:0 0 10px;color:#71806f;font-size:11px;font-weight:700;letter-spacing:1.6px;text-transform:uppercase">
              A note from JebicksonShop
            </p>
            <h1 style="margin:0 0 14px;color:#303830;font-size:25px;line-height:1.3">{safe_title}</h1>
            <p style="margin:0;color:#626a61;font-size:15px;line-height:1.75">{safe_message}</p>
            {details_html}
            <a href="{safe_url}"
              style="display:inline-block;margin-top:27px;padding:14px 22px;border-radius:999px;
                background:#526b56;color:#fff;text-decoration:none;font-size:13px;font-weight:700">
              {html.escape(cta_label)}
            </a>
          </td></tr>
          <tr><td style="padding:20px 32px;border-top:1px solid #e8eee8;background:#fafbf9">
            <p style="margin:0;color:#788076;font-size:11px;line-height:1.7">
              Thank you for choosing JebicksonShop. Thoughtful design, for everyday living.<br>
              You received this message because of activity on your JebicksonShop account.
            </p>
          </td></tr>
        </table>
      </td></tr>
    </table>
  </body>
</html>"""
    text_body = "\n".join(
        [
            title,
            "",
            message,
            *text_rows,
            "",
            f"{cta_label}: {cta_url}",
            "",
            "Thank you for choosing JebicksonShop. Thoughtful design, for everyday living.",
        ]
    )
    return EmailContent(subject=title, html_body=html_body, text_body=text_body)


def render_email(title: str, message: str, cta_url: str) -> str:
    """Keep the original template helper signature available to callers."""
    return build_email_content(title, message, cta_url).html_body


class EmailSender:
    @property
    def enabled(self) -> bool:
        return bool(settings.smtp_host)

    async def send(
        self,
        recipient: str,
        subject: str,
        html_body: str,
        text_body: str,
        event_id: str,
        attachments: tuple[EmailAttachment, ...] = (),
    ) -> SendReceipt:
        if not settings.smtp_host:
            raise RuntimeError("SMTP is not configured.")
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = formataddr((settings.email_from_name, settings.email_from))
        message["To"] = recipient
        message["Message-ID"] = f"<{_message_hash(event_id, recipient)}@forme.local>"
        message.set_content(text_body)
        message.add_alternative(html_body, subtype="html")
        for attachment in attachments:
            message.add_attachment(attachment.content, maintype="application", subtype="pdf", filename=attachment.filename)
        await asyncio.to_thread(self._send_sync, message)
        return SendReceipt(provider_message_id=message["Message-ID"])

    @staticmethod
    def _send_sync(message: EmailMessage) -> None:
        if not settings.smtp_host:
            raise RuntimeError("SMTP is not configured.")
        if settings.smtp_use_tls:
            with smtplib.SMTP_SSL(
                settings.smtp_host,
                settings.smtp_port,
                timeout=settings.email_request_timeout_seconds,
            ) as client:
                EmailSender._authenticate(client)
                client.send_message(message)
            return
        with smtplib.SMTP(
            settings.smtp_host,
            settings.smtp_port,
            timeout=settings.email_request_timeout_seconds,
        ) as client:
            if settings.smtp_starttls:
                client.starttls()
            EmailSender._authenticate(client)
            client.send_message(message)

    @staticmethod
    def _authenticate(client: smtplib.SMTP) -> None:
        if settings.smtp_username and settings.smtp_password:
            client.login(
                settings.smtp_username,
                settings.smtp_password.get_secret_value(),
            )


class ResendEmailSender:
    @property
    def enabled(self) -> bool:
        return settings.resend_enabled and settings.email_provider == "resend"

    @property
    def configured(self) -> bool:
        return self.enabled and bool(settings.resend_api_key)

    def suppression_reason(self, recipient: str) -> str | None:
        if settings.email_provider != "resend":
            return "resend_not_selected"
        if not settings.resend_enabled:
            return "resend_disabled"
        if not settings.resend_api_key:
            return "resend_api_key_missing"
        if settings.resend_from_email.casefold() == RESEND_TEST_SENDER:
            allowed = (settings.resend_test_recipient or "").strip().casefold()
            if not allowed:
                return "resend_test_recipient_missing"
            if recipient.strip().casefold() != allowed:
                return "resend_test_recipient_mismatch"
        return None

    async def send(
        self,
        recipient: str,
        subject: str,
        html_body: str,
        text_body: str,
        event_id: str,
        attachments: tuple[EmailAttachment, ...] = (),
    ) -> SendReceipt:
        reason = self.suppression_reason(recipient)
        if reason is not None:
            raise ResendRecipientNotAllowed(reason)
        return await asyncio.to_thread(
            self._send_sync,
            recipient,
            subject,
            html_body,
            text_body,
            event_id,
            attachments,
        )

    @staticmethod
    def _send_sync(
        recipient: str,
        subject: str,
        html_body: str,
        text_body: str,
        event_id: str,
        attachments: tuple[EmailAttachment, ...] = (),
    ) -> SendReceipt:
        api_key = settings.resend_api_key
        if api_key is None:
            raise RuntimeError("Resend API key is not configured.")
        resend.api_key = api_key.get_secret_value()
        resend.default_http_client = RequestsClient(
            timeout=max(1, int(settings.email_request_timeout_seconds))
        )
        sender = formataddr((settings.resend_from_name, settings.resend_from_email))
        body = {
                "from": sender,
                "to": [recipient],
                "subject": subject,
                "html": html_body,
                "text": text_body,
            }
        if attachments:
            body["attachments"] = [
                    {"filename": attachment.filename,
                     "content": base64.b64encode(attachment.content).decode("ascii")}
                    for attachment in attachments
                ]
        response = resend.Emails.send(
            body,
            {
                "idempotency_key": (
                    f"forme-email/{event_id}/resend/"
                    f"{_message_hash(event_id, recipient)}"
                )
            },
        )
        provider_id = response.get("id") if isinstance(response, dict) else None
        return SendReceipt(
            provider_message_id=str(provider_id) if provider_id else None
        )


class BrevoEmailSender:
    @property
    def enabled(self) -> bool:
        return settings.brevo_enabled and settings.email_provider == "brevo"

    def suppression_reason(self, recipient: str) -> str | None:
        if settings.email_provider != "brevo":
            return "brevo_not_selected"
        if not settings.brevo_enabled:
            return "brevo_disabled"
        if not settings.brevo_api_key:
            return "brevo_api_key_missing"
        if not settings.brevo_sender_email:
            return "brevo_sender_missing"
        allowed = (settings.brevo_test_recipient or "").strip().casefold()
        if allowed and recipient.strip().casefold() != allowed:
            return "brevo_test_recipient_mismatch"
        return None

    async def send(
        self,
        recipient: str,
        subject: str,
        html_body: str,
        text_body: str,
        event_id: str,
        attachments: tuple[EmailAttachment, ...] = (),
    ) -> SendReceipt:
        reason = self.suppression_reason(recipient)
        if reason is not None:
            raise BrevoRecipientNotAllowed(reason)

        api_key = settings.brevo_api_key
        sender_email = settings.brevo_sender_email
        if api_key is None or sender_email is None:
            raise RuntimeError("Brevo sender configuration is incomplete.")

        request_body = {
            "sender": {
                "email": sender_email.strip(),
                "name": settings.brevo_sender_name,
            },
            "to": [{"email": recipient}],
            "subject": subject,
            "htmlContent": html_body,
            "textContent": text_body,
        }
        if attachments:
            request_body["attachment"] = [
                {"name": attachment.filename,
                 "content": base64.b64encode(attachment.content).decode("ascii")}
                for attachment in attachments
            ]
        headers = {
            "api-key": api_key.get_secret_value(),
            "accept": "application/json",
            "content-type": "application/json",
        }
        async with httpx.AsyncClient(
            timeout=settings.email_request_timeout_seconds
        ) as client:
            response = await client.post(
                BREVO_API_URL,
                headers=headers,
                json=request_body,
            )

        try:
            response_body = response.json()
        except ValueError:
            response_body = {}
        if response.is_error:
            raw_code = (
                response_body.get("code") if isinstance(response_body, dict) else None
            )
            code = _safe_provider_code(raw_code)
            raise BrevoAPIError(response.status_code, code)
        if not isinstance(response_body, dict):
            response_body = {}
        message_id = response_body.get("messageId")
        return SendReceipt(provider_message_id=str(message_id) if message_id else None)


def retryable_email_error(error: Exception) -> bool:
    if isinstance(error, BrevoAPIError):
        return error.status_code in {408, 429} or error.status_code >= 500
    if isinstance(error, ResendError):
        try:
            status_code = int(error.code)
        except (TypeError, ValueError):
            return True
        return status_code == 429 or status_code >= 500
    if isinstance(error, smtplib.SMTPResponseException):
        return 400 <= error.smtp_code < 500
    return not isinstance(
        error,
        (ValueError, ResendRecipientNotAllowed, BrevoRecipientNotAllowed),
    )


def sanitized_error(error: Exception) -> str:
    if isinstance(error, BrevoAPIError):
        return f"brevo:{error.status_code}:{error.code}"[:200]
    if isinstance(error, BrevoRecipientNotAllowed):
        return "brevo:recipient_not_allowed"
    if isinstance(error, ResendError):
        code = str(error.code)
        error_type = "".join(
            char for char in error.error_type if char.isalnum() or char in "_-"
        )[:60]
        return f"resend:{code}:{error_type or 'provider_error'}"[:200]
    if isinstance(error, smtplib.SMTPResponseException):
        return f"smtp:{error.smtp_code}:{type(error).__name__}"[:200]
    return f"{type(error).__name__}"[:200]


def _detail_row(label: str, value: str) -> str:
    return (
        '<tr><td style="padding:11px 0;border-bottom:1px solid #e8eee8;'
        'color:#788076;font-size:13px">'
        f"{html.escape(label)}</td>"
        '<td align="right" style="padding:11px 0;border-bottom:1px solid '
        f'#e8eee8;color:#303830;font-size:13px;font-weight:600">{html.escape(value)}</td></tr>'
    )


def _amount_text(event_data: dict[str, Any]) -> str | None:
    amount_paise = event_data.get("amount_paise")
    if isinstance(amount_paise, int):
        return f"₹{amount_paise / 100:,.2f}"
    return _inr(event_data.get("subtotal"))


def _inr(value: object) -> str | None:
    if value is None:
        return None
    from decimal import Decimal, InvalidOperation

    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return f"₹{amount:,.2f}"


def _message_hash(event_id: str, recipient: str) -> str:
    value = f"{event_id}:{recipient.casefold()}".encode()
    return hashlib.sha256(value).hexdigest()


def _safe_provider_code(value: object) -> str:
    if value is None:
        return "provider_error"
    code = "".join(char for char in str(value) if char.isalnum() or char in "_-.")[:60]
    return code or "provider_error"
