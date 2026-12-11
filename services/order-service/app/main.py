import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients import CartClient, OrderClients, ProductClient
from shop_api_docs import install_documentation
from shop_resilience import liveness

from app.config import settings
from app.database import engine, get_db
from app.outbox import OrderOutboxPublisher
from app.reconciler import reconciliation_loop
from app.routers import after_sales, addresses, orders, payments, recommendations
from app.routers import invoices
from app.routers import analytics
from app.coupons import router as coupons_router

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    from app.dependencies import session_http_pool

    async with session_http_pool(), service_lifespan(app):
        yield


@asynccontextmanager
async def service_lifespan(app: FastAPI):
    clients = OrderClients(
        cart=CartClient(
            base_url=settings.cart_service_url,
            connect_timeout=settings.request_connect_timeout,
            read_timeout=settings.request_read_timeout,
        ),
        products=ProductClient(
            base_url=settings.product_service_url,
            service_token=settings.order_to_product_token or settings.internal_service_token,
            connect_timeout=settings.request_connect_timeout,
            read_timeout=settings.request_read_timeout,
        ),
    )
    app.state.order_clients = clients
    publisher = OrderOutboxPublisher()
    tasks = [
        asyncio.create_task(reconciliation_loop(clients)),
        asyncio.create_task(publisher.run()),
        asyncio.create_task(invoices.consume_payment_events()),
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
        await clients.close()
        await engine.dispose()


app = FastAPI(
    title="Order Service",
    description=(
        "Customer orders, immutable item and shipping snapshots, idempotent checkout, "
        "and expiring Product Service inventory reservations. Captured payments are "
        "confirmed through the Payment Service."
    ),
    version="1.0.0",
    lifespan=lifespan,
    docs_url=None, redoc_url=None, openapi_url=None,
)
app.include_router(addresses.router)
app.include_router(coupons_router)
app.include_router(orders.router)
app.include_router(recommendations.router)
app.include_router(after_sales.router)
app.include_router(after_sales.admin_router)
app.include_router(orders.admin_router)
app.include_router(payments.router)
app.include_router(invoices.router)
app.include_router(invoices.admin_router)
app.include_router(analytics.router)


app.add_api_route("/livez", liveness, methods=["GET"], include_in_schema=False)
install_documentation(app)


@app.get("/health", tags=["Health"])
async def health_check(
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, str]:
    try:
        await session.execute(text("SELECT 1"))
    except SQLAlchemyError as error:
        logger.exception("Order Service database health check failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database unavailable",
        ) from error
    return {"status": "ok", "service": settings.app_name, "database": "ok"}
