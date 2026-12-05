import argparse
import asyncio
import uuid

from app.config import settings
from app.email import (
    ResendEmailSender,
    build_email_content,
    sanitized_error,
)


async def send_smoke_email() -> None:
    if not settings.resend_enabled:
        raise RuntimeError("Set RESEND_ENABLED=true before the manual test.")
    if not settings.resend_api_key:
        raise RuntimeError("Set RESEND_API_KEY before the manual test.")
    recipient = (settings.resend_test_recipient or "").strip()
    if not recipient:
        raise RuntimeError("Set RESEND_TEST_RECIPIENT to your permitted address.")

    sender = ResendEmailSender()
    reason = sender.suppression_reason(recipient)
    if reason is not None:
        raise RuntimeError(f"Configured Resend sender is not permitted: {reason}.")
    confirmation = input(
        "Send one synthetic Resend test email to the configured permitted "
        "recipient? Type 'send' to confirm: "
    )
    if confirmation.strip().casefold() != "send":
        print("Resend smoke test cancelled; no email was sent.")
        return

    content = build_email_content(
        "Your Forme email setup is ready",
        "This synthetic test confirms that the Forme Resend channel is configured.",
        settings.public_frontend_url.rstrip("/") or "https://forme.example",
        {
            "order_number": "FORME-TEST-0001",
            "status": "Synthetic test",
            "subtotal": "1234.50",
            "currency": "INR",
            "items": [
                {
                    "product_name": "Sample ceramic vase",
                    "quantity": 1,
                    "unit_price": "1234.50",
                    "line_subtotal": "1234.50",
                }
            ],
        },
    )
    try:
        await sender.send(
            recipient,
            content.subject,
            content.html_body,
            content.text_body,
            str(uuid.uuid4()),
        )
    except Exception as error:  # noqa: BLE001 - expose only sanitized provider details
        raise RuntimeError(
            f"Resend smoke test failed ({sanitized_error(error)})."
        ) from None
    print("Resend accepted the synthetic test email.")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Send one explicitly confirmed synthetic Resend test email."
    )
    parser.add_argument(
        "--send",
        action="store_true",
        help="enable the real send flow; a second interactive confirmation is required",
    )
    args = parser.parse_args()
    if not args.send:
        print("Dry run only. Add --send and confirm interactively to send.")
        return
    asyncio.run(send_smoke_email())


if __name__ == "__main__":
    main()
