import asyncio
import hashlib
import hmac
from typing import Any

import razorpay

from app.config import settings


class GatewayError(Exception):
    pass


class InvalidSignature(Exception):
    pass


class RazorpayGateway:
    def __init__(self) -> None:
        self._client = razorpay.Client(
            auth=(
                settings.razorpay_key_id,
                settings.razorpay_key_secret.get_secret_value(),
            )
        )

    async def create_order(
        self,
        receipt: str,
        amount_paise: int,
        currency: str,
    ) -> dict[str, Any]:
        try:
            result = await asyncio.to_thread(
                self._client.order.create,
                {
                    "receipt": receipt,
                    "amount": amount_paise,
                    "currency": currency,
                },
            )
        except Exception as error:
            raise GatewayError("Razorpay could not create a checkout order.") from error
        if not isinstance(result, dict) or not isinstance(result.get("id"), str):
            raise GatewayError("Razorpay returned an invalid checkout order.")
        return result

    def verify_payment_signature(
        self,
        order_id: str,
        payment_id: str,
        signature: str,
    ) -> None:
        message = f"{order_id}|{payment_id}".encode()
        expected = hmac.new(
            settings.razorpay_key_secret.get_secret_value().encode(),
            message,
            hashlib.sha256,
        ).hexdigest()
        if not hmac.compare_digest(expected, signature):
            raise InvalidSignature

    async def fetch_payment(self, payment_id: str) -> dict[str, Any]:
        try:
            result = await asyncio.to_thread(self._client.payment.fetch, payment_id)
        except Exception as error:
            raise GatewayError("Razorpay payment could not be verified.") from error
        if not isinstance(result, dict):
            raise GatewayError("Razorpay returned an invalid payment.")
        return result

    async def capture_payment(self, payment_id: str, amount_paise: int) -> None:
        try:
            await asyncio.to_thread(
                self._client.payment.capture,
                payment_id,
                {"amount": amount_paise},
            )
        except Exception as error:
            raise GatewayError("Razorpay could not capture the authorized payment.") from error

    async def refund_payment(
        self,
        payment_id: str,
        amount_paise: int,
        receipt: str,
    ) -> dict[str, Any]:
        try:
            result = await asyncio.to_thread(
                self._client.payment.refund,
                payment_id,
                {
                    "amount": amount_paise,
                    "notes": {
                        "reason": "Order reservation expired before payment confirmation",
                        "payment_attempt": receipt,
                    },
                },
            )
        except Exception as error:
            raise GatewayError("Razorpay refund could not be initiated.") from error
        if not isinstance(result, dict) or not isinstance(result.get("id"), str):
            raise GatewayError("Razorpay returned an invalid refund.")
        return result

    async def fetch_refund(self, refund_id: str) -> dict[str, Any]:
        try:
            result = await asyncio.to_thread(self._client.refund.fetch, refund_id)
        except Exception as error:
            raise GatewayError("Razorpay refund status is temporarily unavailable.") from error
        if not isinstance(result, dict):
            raise GatewayError("Razorpay returned an invalid refund status.")
        return result


def verify_webhook_signature(raw_body: bytes, signature: str, secret: str) -> bool:
    expected = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)
