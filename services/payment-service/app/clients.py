import logging
from uuid import UUID

import httpx
from shop_resilience import ResilientClient
from pydantic import ValidationError

from app.config import settings
from app.schemas import OrderPaymentSnapshot, PaymentCaptureConfirmation

logger = logging.getLogger(__name__)


class OrderServiceError(Exception):
    def __init__(self, message: str, *, status_code: int = 503) -> None:
        super().__init__(message)
        self.status_code = status_code


class OrderPaymentConflict(OrderServiceError):
    pass


class OrderClient:
    def __init__(
        self,
        base_url: str = settings.order_service_url,
        *,
        service_token: str = settings.payment_service_token,
    ) -> None:
        self._service_token = service_token
        self._client = ResilientClient(
            dependency="order-service",
            base_url=base_url.rstrip("/"),
            timeout=httpx.Timeout(
                connect=settings.request_connect_timeout,
                read=settings.request_read_timeout,
                write=settings.request_read_timeout,
                pool=settings.request_connect_timeout,
            ),
            limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
        )

    async def get_order(
        self,
        order_id: UUID,
        access_token: str,
    ) -> OrderPaymentSnapshot:
        try:
            response = await self._client.get(
                f"/orders/{order_id}",
                headers={"Authorization": f"Bearer {access_token}"},
            )
        except httpx.HTTPError as error:
            raise OrderServiceError("The Order Service is temporarily unavailable.") from error
        if response.status_code == 404:
            raise OrderServiceError("Order was not found.", status_code=404)
        if response.status_code == 401:
            raise OrderServiceError("Your session is no longer valid.", status_code=401)
        if response.status_code != 200:
            raise OrderServiceError("The Order Service is temporarily unavailable.")
        try:
            return OrderPaymentSnapshot.model_validate(response.json())
        except (ValueError, ValidationError) as error:
            raise OrderServiceError(
                "The Order Service returned an invalid order."
            ) from error

    async def record_capture(
        self,
        user_id: UUID,
        order_id: UUID,
        payment_id: str,
        amount_paise: int,
        currency: str,
    ) -> PaymentCaptureConfirmation:
        try:
            response = await self._client.post(
                "/internal/payments/captured",
                headers={"X-Payment-Service-Token": self._service_token},
                json={
                    "order_id": str(order_id),
                    "user_id": str(user_id),
                    "payment_id": payment_id,
                    "amount_paise": amount_paise,
                    "currency": currency,
                },
            )
        except httpx.HTTPError as error:
            raise OrderServiceError(
                "The Order Service is temporarily unavailable."
            ) from error
        if response.status_code == 409:
            raise OrderPaymentConflict(
                "The order cannot accept this captured payment.",
                status_code=409,
            )
        if response.status_code == 404:
            raise OrderPaymentConflict(
                "The order no longer exists.",
                status_code=404,
            )
        if response.status_code >= 400:
            raise OrderServiceError("The Order Service is temporarily unavailable.")
        try:
            confirmation = PaymentCaptureConfirmation.model_validate(response.json())
        except (ValueError, ValidationError) as error:
            raise OrderServiceError(
                "The Order Service returned an invalid payment confirmation."
            ) from error
        if (
            confirmation.order_id != order_id
            or confirmation.user_id != user_id
            or confirmation.payment_reference != payment_id
            or confirmation.status != "paid"
        ):
            raise OrderServiceError(
                "The Order Service returned a mismatched payment confirmation."
            )
        return confirmation

    async def close(self) -> None:
        await self._client.aclose()
