import uuid
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from app.clients import OrderClients
from app.database import Base, get_db
from app.dependencies import get_access_token, get_current_user_id
from app.main import app
from app.models import Order, OrderItem, OrderStatusEvent, ShippingAddress  # noqa: F401
from app.schemas import CartResponse, ProductSnapshot, ReservationResponse
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool


class FakeCartClient:
    def __init__(self) -> None:
        self.clear_count = 0
        self.cart = CartResponse.model_validate({"items": []})

    async def get_cart(self, _token: str) -> CartResponse:
        return self.cart

    async def clear_cart(self, _token: str, version: uuid.UUID) -> bool:
        self.clear_count += 1
        return self.cart.checkout_version == version


class FakeProductClient:
    def __init__(self, product: ProductSnapshot) -> None:
        self.product = product
        self.reservations = []
        self.releases = []
        self.commits = []

    async def get_product(self, _product_id: uuid.UUID) -> ProductSnapshot:
        return self.product

    async def reserve(self, request) -> ReservationResponse:
        self.reservations.append(request)
        return ReservationResponse(
            reservation_id=request.reservation_id,
            status="reserved",
        )

    async def release(self, reservation_id: uuid.UUID, reason: str) -> str:
        self.releases.append((reservation_id, reason))
        return "expired" if reason == "expired" else "released"

    async def commit(self, reservation_id: uuid.UUID) -> str:
        self.commits.append(reservation_id)
        return "committed"


@pytest_asyncio.fixture
async def db_session() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
    async with factory() as session:
        yield session

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest_asyncio.fixture
async def test_context(db_session: AsyncSession) -> AsyncIterator[dict]:
    user_id = uuid.uuid4()
    identity = {"user_id": user_id}
    product_id = uuid.uuid4()
    product = ProductSnapshot.model_validate(
        {
            "id": str(product_id),
            "name": "Stoneware table lamp",
            "description": "A test product.",
            "sku": "LAMP-001",
            "price": "125.50",
            "stock_quantity": 5,
            "image_urls": ["https://example.com/lamp.jpg"],
        }
    )
    cart = FakeCartClient()
    cart.cart = CartResponse.model_validate(
        {
            "checkout_version": uuid.uuid4(),
            "items": [
                {
                    "product": {
                        "id": str(product_id),
                        "name": "Untrusted cart name",
                        "sku": "UNTRUSTED",
                        "price": "999.99",
                        "stock_quantity": 99,
                        "image_urls": [],
                    },
                    "quantity": 2,
                    "is_available": True,
                }
            ]
        }
    )
    products = FakeProductClient(product)
    clients = OrderClients(cart, products)
    app.state.order_clients = clients

    async def override_get_db() -> AsyncIterator[AsyncSession]:
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user_id] = lambda: identity["user_id"]
    app.dependency_overrides[get_access_token] = lambda: "test-access-token"
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        yield {
            "client": client,
            "user_id": user_id,
            "identity": identity,
            "product_id": product_id,
            "cart": cart,
            "products": products,
            "clients": clients,
            "db_session": db_session,
        }
    app.dependency_overrides.clear()


@pytest.fixture
def address_payload() -> dict[str, object]:
    return {
        "recipient_name": "Asha Rao",
        "phone": "+91 98765 43210",
        "address_line1": "42 Example Street",
        "address_line2": None,
        "city": "Bengaluru",
        "state": "Karnataka",
        "postal_code": "560001",
        "country": "India",
        "is_default": True,
    }
