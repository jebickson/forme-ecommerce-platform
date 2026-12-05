import asyncio
import html
import smtplib
from email.message import EmailMessage
from email.utils import formataddr

from app.config import settings


def render_email(title: str, message: str, cta_url: str) -> str:
    safe_title = html.escape(title)
    safe_message = html.escape(message)
    safe_url = html.escape(cta_url, quote=True)
    return f"""<!doctype html>
<html lang="en">
  <head><meta name="viewport" content="width=device-width, initial-scale=1"></head>
  <body style="margin:0;background:#f4f2ee;color:#262521;font-family:Arial,sans-serif">
    <table role="presentation" width="100%" cellspacing="0" cellpadding="0"
      style="padding:32px 12px;background:#f4f2ee">
      <tr><td align="center">
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0"
          style="max-width:560px;background:#fff;border-radius:20px;overflow:hidden">
          <tr><td style="padding:28px 32px;background:#272822;color:#fff">
            <div style="font-size:25px;font-weight:700;letter-spacing:-2px">
              forme<span style="color:#c48b63">.</span>
            </div>
            <div style="margin-top:8px;font-size:10px;letter-spacing:2px;color:#dedbd4">
              THOUGHTFUL OBJECTS, MADE TO LAST
            </div>
          </td></tr>
          <tr><td style="padding:36px 32px">
            <h1 style="margin:0 0 14px;font-size:25px;line-height:1.3">{safe_title}</h1>
            <p style="margin:0;color:#66645f;font-size:15px;line-height:1.7">
              {safe_message}
            </p>
            <a href="{safe_url}"
              style="display:inline-block;margin-top:26px;padding:13px 20px;
                border-radius:999px;background:#272822;color:#fff;
                text-decoration:none;font-size:13px;font-weight:600">
              View your account
            </a>
          </td></tr>
          <tr><td
            style="padding:18px 32px;border-top:1px solid #eeece8;
              color:#8b8983;font-size:11px;line-height:1.6">
            You received this message because of activity on your Forme account.
          </td></tr>
        </table>
      </td></tr>
    </table>
  </body>
</html>"""


class EmailSender:
    @property
    def enabled(self) -> bool:
        return bool(settings.smtp_host)

    async def send(
        self,
        recipient: str,
        subject: str,
        html_body: str,
        event_id: str,
    ) -> None:
        if not settings.smtp_host:
            return
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = formataddr((settings.email_from_name, settings.email_from))
        message["To"] = recipient
        message["Message-ID"] = f"<{event_id}@forme.local>"
        message.set_content("Please view this message in an HTML-capable email client.")
        message.add_alternative(html_body, subtype="html")
        await asyncio.to_thread(self._send_sync, message)

    @staticmethod
    def _send_sync(message: EmailMessage) -> None:
        if not settings.smtp_host:
            return
        if settings.smtp_use_tls:
            with smtplib.SMTP_SSL(
                settings.smtp_host,
                settings.smtp_port,
                timeout=8,
            ) as client:
                EmailSender._authenticate(client)
                client.send_message(message)
            return
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=8) as client:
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
