import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from typing import Annotated

from shop_api_docs import install_documentation
from shop_resilience import liveness, metrics_lines

from fastapi import Depends, FastAPI, HTTPException, Response, status
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients import UserContactClient
from app.consumer import NotificationEventConsumer
from app.database import engine, get_db
from app.email import BrevoEmailSender, EmailSender, ResendEmailSender
from app.email_worker import EmailDeliveryWorker
from app.routers import admin_router, router

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    from app.dependencies import session_http_pool

    async with session_http_pool(), service_lifespan(app):
        yield


@asynccontextmanager
async def service_lifespan(app: FastAPI):
    contacts = UserContactClient()
    email_sender = EmailSender()
    resend_sender = ResendEmailSender()
    brevo_sender = BrevoEmailSender()
    consumer = NotificationEventConsumer(
        contacts,
        email_sender,
        resend_sender,
        brevo_sender,
    )
    email_worker = EmailDeliveryWorker(email_sender, resend_sender, brevo_sender)
    app.state.notification_consumer = consumer
    tasks = [
        asyncio.create_task(consumer.run()),
        asyncio.create_task(email_worker.run()),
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
        await contacts.close()
        await engine.dispose()


app = FastAPI(
    title="Notification Service",
    description=(
        "Event-driven customer in-app notifications and email delivery with "
        "idempotent persistence, bounded retries, and dead-letter handling."
    ),
    version="1.0.0",
    lifespan=lifespan,
    docs_url=None, redoc_url=None, openapi_url=None,
)
app.include_router(router)
app.include_router(admin_router)


@app.get("/metrics", include_in_schema=False)
async def metrics() -> Response:
    body = generate_latest() + ("\n".join(metrics_lines()) + "\n").encode()
    return Response(body, headers={"Content-Type": CONTENT_TYPE_LATEST})


app.add_api_route("/livez", liveness, methods=["GET"], include_in_schema=False)
install_documentation(app)


@app.get("/health", tags=["Health"])
async def health_check(
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, str]:
    try:
        await session.execute(text("SELECT 1"))
    except SQLAlchemyError as error:
        logger.exception("Notification Service database health check failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database unavailable",
        ) from error
    consumer: NotificationEventConsumer | None = getattr(
        app.state,
        "notification_consumer",
        None,
    )
    if consumer is not None and not consumer.connected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="RabbitMQ consumer unavailable",
        )
    return {
        "status": "ok",
        "service": "notification-service",
        "database": "ok",
        "rabbitmq": "ok"
        if consumer is not None and consumer.connected
        else "not_started",
    }
