import os
from base64 import b64encode
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import httpx
import pytest
import pytest_asyncio
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from redis.asyncio import Redis

os.environ.setdefault("SECRET_KEY", "cart-service-test-signing-key")

from app.config import settings
from app.dependencies import get_product_client, get_redis
from app.main import app
from app.products import ProductNotFound, ProductServiceUnavailable
from app.schemas import ProductSnapshot

if settings.algorithm == "RS256":
    signing_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    settings.jwt_public_key_b64 = b64encode(signing_key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    )).decode("ascii")
else:
    signing_key = settings.secret_key

PRODUCT_ID = UUID("caa9c3cf-a2d9-4b79-9c2a-0cf2e7ec78ec")


def product_snapshot(
    product_id: UUID = PRODUCT_ID,
    price: str = "10.25",
    stock: int = 10,
) -> ProductSnapshot:
    now = datetime.now(UTC)
    return ProductSnapshot(
        id=product_id,
        category_id=None,
        name="Sample product",
        description="A test product",
        sku="TEST-001",
        price=price,
        stock_quantity=stock,
        image_urls=["https://example.com/product.jpg"],
        created_at=now,
        updated_at=now,
    )


class FakeProductClient:
    def __init__(self) -> None:
        self.products = {PRODUCT_ID: product_snapshot()}
        self.unavailable = False

    async def get_product(self, product_id: str) -> ProductSnapshot:
        if self.unavailable:
            raise ProductServiceUnavailable
        product = self.products.get(UUID(product_id))
        if product is None:
            raise ProductNotFound
        return product


def access_token(user_id: UUID) -> str:
    return jwt.encode(
        {
            "sub": str(user_id),
            "type": "access",
            "exp": datetime.now(UTC) + timedelta(minutes=10),
        },
        signing_key,
        algorithm=settings.algorithm,
    )


@pytest.fixture(autouse=True)
def session_verifier(monkeypatch):
    async def valid_session(_token):
        return None

    monkeypatch.setattr("app.dependencies.verify_session", valid_session)


@pytest_asyncio.fixture
async def cart_client():
    redis = Redis.from_url(
        os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/15"),
        encoding="utf-8",
        decode_responses=True,
    )
    await redis.ping()
    settings.cart_key_prefix = f"test:cart:{uuid4()}"
    products = FakeProductClient()
    app.dependency_overrides[get_redis] = lambda: redis
    app.dependency_overrides[get_product_client] = lambda: products

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://cart-service.test",
    ) as client:
        try:
            yield client, redis, products
        finally:
            keys = [
                key async for key in redis.scan_iter(f"{settings.cart_key_prefix}:*")
            ]
            if keys:
                await redis.delete(*keys)
            app.dependency_overrides.clear()
            await redis.aclose()
