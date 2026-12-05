import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
import pytest_asyncio
from pydantic import SecretStr
from app.config import settings
from app.database import Base, get_db
from app.dependencies import get_access_token, get_current_user_id
from app.gateway import InvalidSignature
from app.main import app
from app.schemas import (
    OrderPaymentSnapshot,
    PaymentCaptureConfirmation,
    ShippingAddressSnapshot,
)
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool


class FakeOrderClient:
    def __init__(self) -> None:
        self.order = OrderPaymentSnapshot(
            id=uuid.uuid4(),
            order_number="FORM-TEST-001",
            status="pending_payment",
            currency="INR",
            subtotal=Decimal("251.00"),
            reservation_expires_at=datetime.now(UTC) + timedelta(minutes=10),
        )
        self.captures: list[tuple[uuid.UUID, str, int, str]] = []
        self.capture_conflict = False

    async def get_order(
        self,
        order_id: uuid.UUID,
        _access_token: str,
    ) -> OrderPaymentSnapshot:
        if order_id != self.order.id:
            from app.clients import OrderServiceError

            raise OrderServiceError("Order was not found.", status_code=404)
        return self.order

    async def record_capture(
        self,
        user_id: uuid.UUID,
        order_id: uuid.UUID,
        payment_id: str,
        amount_paise: int,
        currency: str,
    ) -> PaymentCaptureConfirmation:
        if self.capture_conflict:
            from app.clients import OrderPaymentConflict

            raise OrderPaymentConflict("Order expired.", status_code=409)
        if self.order.status != "paid":
            self.captures.append((order_id, payment_id, amount_paise, currency))
            self.order = self.order.model_copy(update={"status": "paid"})
        return PaymentCaptureConfirmation(
            order_id=order_id,
            user_id=user_id,
            order_number=self.order.order_number,
            status="paid",
            payment_reference=payment_id,
            currency=currency,
            subtotal=self.order.subtotal,
            shipping_address=ShippingAddressSnapshot(
                recipient_name="Asha Rao",
                phone="+91 98765 43210",
                address_line1="42 Example Street",
                address_line2=None,
                city="Bengaluru",
                state="Karnataka",
                postal_code="560001",
                country="India",
            ),
            confirmed_at=datetime.now(UTC),
        )


class FakeGateway:
    def __init__(self) -> None:
        self.orders_created: list[dict] = []
        self.payments: dict[str, dict] = {}
        self.captures: list[str] = []
        self.refunds: list[tuple[str, int, str]] = []
        self.refund_status = "processed"

    async def create_order(
        self,
        receipt: str,
        amount_paise: int,
        currency: str,
    ) -> dict:
        result = {
            "id": f"order_gateway_{len(self.orders_created) + 1}",
            "receipt": receipt,
            "amount": amount_paise,
            "currency": currency,
        }
        self.orders_created.append(result)
        return result

    def verify_payment_signature(
        self,
        _order_id: str,
        _payment_id: str,
        signature: str,
    ) -> None:
        if signature != "valid-signature":
            raise InvalidSignature

    async def fetch_payment(self, payment_id: str) -> dict:
        payment = self.payments.get(payment_id)
        if payment is None:
            raise RuntimeError("Unknown fake payment.")
        return dict(payment)

    async def capture_payment(self, payment_id: str, amount_paise: int) -> None:
        self.captures.append(payment_id)
        self.payments[payment_id]["status"] = "captured"
        self.payments[payment_id]["amount"] = amount_paise

    async def refund_payment(
        self,
        payment_id: str,
        amount_paise: int,
        receipt: str,
    ) -> dict:
        self.refunds.append((payment_id, amount_paise, receipt))
        self.payments[payment_id]["amount_refunded"] = amount_paise
        return {
            "id": f"refund_{len(self.refunds)}",
            "status": self.refund_status,
        }

    async def fetch_refund(self, refund_id: str) -> dict:
        return {"id": refund_id, "status": self.refund_status}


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
async def payment_context(
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[dict]:
    user_id = uuid.uuid4()
    identity = {"user_id": user_id}
    token = {"value": "payment-test-access-token"}
    order_client = FakeOrderClient()
    gateway = FakeGateway()
    app.state.order_client = order_client
    app.state.razorpay_gateway = gateway
    app.state.razorpay_key_id = "rzp_test_local_key"
    monkeypatch.setattr(
        settings,
        "razorpay_webhook_secret",
        SecretStr("payment-webhook-secret"),
    )

    async def override_get_db() -> AsyncIterator[AsyncSession]:
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user_id] = lambda: identity["user_id"]
    app.dependency_overrides[get_access_token] = lambda: token["value"]
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        yield {
            "client": client,
            "user_id": user_id,
            "identity": identity,
            "token": token,
            "order_client": order_client,
            "gateway": gateway,
            "db_session": db_session,
        }
    app.dependency_overrides.clear()


@pytest.fixture
def authorization_header() -> dict[str, str]:
    return {"Authorization": "Bearer test-token"}
