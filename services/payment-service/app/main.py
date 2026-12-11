import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients import OrderClient
from shop_api_docs import install_documentation
from shop_resilience import liveness

from app.config import settings
from app.database import AsyncSessionLocal, engine, get_db
from app.gateway import RazorpayGateway
from app.outbox import PaymentOutboxPublisher
from app.routers import payments, refunds, webhooks
from app.services import PaymentService

logger = logging.getLogger(__name__)


async def reconciliation_loop(app: FastAPI) -> None:
    while True:
        await asyncio.sleep(30)
        try:
            async with AsyncSessionLocal() as session:
                await PaymentService(
                    session,
                    app.state.order_client,
                    app.state.razorpay_gateway,
                    app.state.razorpay_key_id,
                ).reconcile()
                await session.commit()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("Payment reconciliation failed; it will retry.")


@asynccontextmanager
async def lifespan(app: FastAPI):
    from app.dependencies import session_http_pool

    async with session_http_pool(), service_lifespan(app):
        yield


@asynccontextmanager
async def service_lifespan(app: FastAPI):
    order_client = OrderClient()
    app.state.order_client = order_client
    app.state.razorpay_gateway = RazorpayGateway()
    app.state.razorpay_key_id = settings.razorpay_key_id
    publisher = PaymentOutboxPublisher()
    app.state.payment_outbox_publisher = publisher
    tasks = [
        asyncio.create_task(reconciliation_loop(app)),
        asyncio.create_task(publisher.run()),
    ]
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        for task in tasks:
            with suppress(asyncio.CancelledError):
                await task
        await publisher.close()
        await order_client.close()
        await engine.dispose()


app = FastAPI(
    title="Payment Service",
    description=(
        "Razorpay Test Mode checkout, signature verification, captured payment "
        "confirmation, transaction history, and signed webhook handling."
    ),
    version="1.0.0",
    lifespan=lifespan,
    docs_url=None, redoc_url=None, openapi_url=None,
)
app.include_router(payments.router)
app.include_router(payments.admin_router)
app.include_router(webhooks.router)
app.include_router(refunds.router)


app.add_api_route("/livez", liveness, methods=["GET"], include_in_schema=False)
install_documentation(app)


@app.get("/health", tags=["Health"])
async def health_check(
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, str]:
    try:
        await session.execute(text("SELECT 1"))
    except SQLAlchemyError as error:
        logger.exception("Payment Service database health check failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database unavailable",
        ) from error
    return {"status": "ok", "service": "payment-service", "database": "ok"}
