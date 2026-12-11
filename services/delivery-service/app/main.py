import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from typing import Annotated

from shop_api_docs import install_documentation
from shop_resilience import liveness

from fastapi import Depends, FastAPI, HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.consumer import PaymentEventConsumer
from app.database import engine, get_db
from app.outbox import DeliveryOutboxPublisher
from app.routers import admin_router, internal_router, shipments_router

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    from app.dependencies import session_http_pool

    async with session_http_pool(), service_lifespan(app):
        yield


@asynccontextmanager
async def service_lifespan(app: FastAPI):
    consumer = PaymentEventConsumer()
    publisher = DeliveryOutboxPublisher()
    app.state.payment_consumer = consumer
    tasks = [
        asyncio.create_task(consumer.run()),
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
        await consumer.close()
        await publisher.close()
        await engine.dispose()


app = FastAPI(
    title="Delivery Service",
    description=(
        "Simulated shipment creation from confirmed payments, customer shipment "
        "tracking, and administrator-managed status updates."
    ),
    version="1.0.0",
    lifespan=lifespan,
    docs_url=None, redoc_url=None, openapi_url=None,
)
app.include_router(shipments_router)
app.include_router(admin_router)
app.include_router(internal_router)


app.add_api_route("/livez", liveness, methods=["GET"], include_in_schema=False)
install_documentation(app)


@app.get("/health", tags=["Health"])
async def health_check(
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, str]:
    try:
        await session.execute(text("SELECT 1"))
    except SQLAlchemyError as error:
        logger.exception("Delivery Service database health check failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database unavailable",
        ) from error
    consumer: PaymentEventConsumer | None = getattr(
        app.state,
        "payment_consumer",
        None,
    )
    if consumer is not None and not consumer.connected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Payment event consumer unavailable",
        )
    return {
        "status": "ok",
        "service": "delivery-service",
        "database": "ok",
        "rabbitmq": "ok" if consumer is not None and consumer.connected else "not_started",
    }
