import httpx
from shop_resilience import ResilientClient
from pydantic import ValidationError

from app.schemas import ProductSnapshot


class ProductNotFound(Exception):
    pass


class ProductServiceUnavailable(Exception):
    pass


class ProductClient:
    def __init__(
        self,
        base_url: str,
        connect_timeout: float,
        read_timeout: float,
    ) -> None:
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

    async def get_product(self, product_id: str) -> ProductSnapshot:
        try:
            response = await self._client.get(f"/products/{product_id}")
        except httpx.HTTPError as error:
            raise ProductServiceUnavailable from error

        if response.status_code == 404:
            raise ProductNotFound
        if response.status_code != 200:
            raise ProductServiceUnavailable

        try:
            product = ProductSnapshot.model_validate(response.json())
        except (ValueError, ValidationError) as error:
            raise ProductServiceUnavailable from error
        if str(product.id) != product_id:
            raise ProductServiceUnavailable
        return product

    async def close(self) -> None:
        await self._client.aclose()
