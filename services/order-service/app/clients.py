import logging
from uuid import UUID

import httpx
from shop_resilience import ResilientClient
from pydantic import ValidationError

from app.schemas import (
    CartResponse,
    ProductSnapshot,
    ReservationReleaseRequest,
    ReservationRequest,
    ReservationResponse,
)

logger = logging.getLogger(__name__)


class DownstreamError(Exception):
    def __init__(
        self,
        message: str,
        *,
        status_code: int = 503,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code


class InventoryRejected(DownstreamError):
    pass


def _error_detail(response: httpx.Response) -> str:
    try:
        detail = response.json().get("detail")
    except (ValueError, AttributeError):
        detail = None
    return detail if isinstance(detail, str) else "A downstream service rejected the request."


class CartClient:
    def __init__(
        self,
        base_url: str,
        connect_timeout: float,
        read_timeout: float,
    ) -> None:
        self._client = ResilientClient(
            dependency="cart-service",
            base_url=base_url.rstrip("/"),
            timeout=httpx.Timeout(
                connect=connect_timeout,
                read=read_timeout,
                write=read_timeout,
                pool=connect_timeout,
            ),
            limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
        )

    async def get_cart(self, access_token: str) -> CartResponse:
        response = await self._request(
            "GET",
            "/cart",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        try:
            return CartResponse.model_validate(response.json())
        except (ValueError, ValidationError) as error:
            raise DownstreamError("The Cart Service returned an invalid response.") from error

    async def clear_cart(self, access_token: str, version: UUID) -> bool:
        try:
            await self._request(
                "POST",
                "/cart/checkout-clear",
                json={"version": str(version)},
                headers={"Authorization": f"Bearer {access_token}"},
            )
        except DownstreamError as error:
            if error.status_code == 409:
                return False
            raise
        return True

    async def _request(
        self,
        method: str,
        path: str,
        **kwargs: object,
    ) -> httpx.Response:
        try:
            response = await self._client.request(method, path, **kwargs)
        except httpx.HTTPError as error:
            raise DownstreamError("The Cart Service is temporarily unavailable.") from error
        if response.status_code >= 400:
            raise DownstreamError(
                _error_detail(response),
                status_code=(
                    response.status_code
                    if response.status_code in {401, 403, 404, 409, 422}
                    else 503
                ),
            )
        return response

    async def close(self) -> None:
        await self._client.aclose()


class ProductClient:
    def __init__(
        self,
        base_url: str,
        service_token: str,
        connect_timeout: float,
        read_timeout: float,
    ) -> None:
        self._service_token = service_token
        self._client = ResilientClient(
            dependency="product-service",
            base_url=base_url.rstrip("/"),
            timeout=httpx.Timeout(
                connect=connect_timeout,
                read=read_timeout,
                write=read_timeout,
                pool=connect_timeout,
            ),
            limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
        )

    async def get_product(self, product_id: UUID) -> ProductSnapshot:
        try:
            response = await self._client.get(f"/products/{product_id}")
        except httpx.HTTPError as error:
            raise DownstreamError(
                "The Product Service is temporarily unavailable."
            ) from error
        if response.status_code == 404:
            raise InventoryRejected(
                "A product in your cart is no longer available.",
                status_code=409,
            )
        if response.status_code != 200:
            raise DownstreamError("The Product Service is temporarily unavailable.")
        try:
            product = ProductSnapshot.model_validate(response.json())
        except (ValueError, ValidationError) as error:
            raise DownstreamError(
                "The Product Service returned an invalid product."
            ) from error
        if product.id != product_id:
            raise DownstreamError("The Product Service returned an unexpected product.")
        return product

    async def reserve(self, request: ReservationRequest) -> ReservationResponse:
        response = await self._request(
            "POST",
            "/internal/inventory/reservations",
            json=request.model_dump(mode="json"),
        )
        try:
            return ReservationResponse.model_validate(response.json())
        except (ValueError, ValidationError) as error:
            raise DownstreamError(
                "The Product Service returned an invalid reservation."
            ) from error

    async def release(self, reservation_id: UUID, reason: str) -> str:
        response = await self._request(
            "POST",
            f"/internal/inventory/reservations/{reservation_id}/release",
            json=ReservationReleaseRequest(reason=reason).model_dump(),
        )
        try:
            payload = ReservationResponse.model_validate(response.json())
        except (ValueError, ValidationError) as error:
            raise DownstreamError(
                "The Product Service returned an invalid release response."
            ) from error
        return payload.status

    async def commit(self, reservation_id: UUID) -> str:
        response = await self._request(
            "POST",
            f"/internal/inventory/reservations/{reservation_id}/commit",
        )
        try:
            payload = ReservationResponse.model_validate(response.json())
        except (ValueError, ValidationError) as error:
            raise DownstreamError(
                "The Product Service returned an invalid commit response."
            ) from error
        return payload.status

    async def _request(self, method: str, path: str, **kwargs: object) -> httpx.Response:
        try:
            response = await self._client.request(
                method,
                path,
                headers={"X-Service-Token": self._service_token},
                **kwargs,
            )
        except httpx.HTTPError as error:
            raise DownstreamError(
                "The Product Service is temporarily unavailable."
            ) from error
        if response.status_code >= 400:
            detail = _error_detail(response)
            if response.status_code in {404, 409, 422}:
                raise InventoryRejected(detail, status_code=response.status_code)
            raise DownstreamError(detail)
        return response

    async def close(self) -> None:
        await self._client.aclose()


class OrderClients:
    def __init__(self, cart: CartClient, products: ProductClient) -> None:
        self.cart = cart
        self.products = products

    async def close(self) -> None:
        await self.cart.close()
        await self.products.close()
