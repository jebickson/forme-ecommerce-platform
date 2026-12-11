import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Response, status
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from shop_api_docs import install_documentation
from shop_resilience import liveness, metrics_lines

from app.config import settings
from app.database import engine, get_db
from app.metrics import MeasureRequests, measure_database
from app.routers import categories, inventory, products, reviews, recommendations, search, stock_alerts
from app.review_outbox import ReviewOutboxPublisher
from app.services.inventory import inventory_expiry_loop
from redis.asyncio import Redis

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    from app.dependencies import session_http_pool

    async with session_http_pool(), service_lifespan(app):
        yield


@asynccontextmanager
async def service_lifespan(app: FastAPI):
    app.state.recommendation_cache = Redis.from_url(
        settings.redis_url,
        decode_responses=True,
        socket_connect_timeout=0.5,
        socket_timeout=0.5,
        max_connections=10,
    )
    publisher = ReviewOutboxPublisher()
    tasks = [asyncio.create_task(publisher.run()), asyncio.create_task(inventory_expiry_loop())]
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        for task in tasks:
            with suppress(asyncio.CancelledError):
                await task
        await publisher.close()
        await app.state.recommendation_cache.aclose()
        await engine.dispose()


app = FastAPI(
    title="Product Service",
    description="Product catalog, categories, pricing, stock, and image URLs",
    version="1.0.0",
    lifespan=lifespan,
    docs_url=None, redoc_url=None, openapi_url=None,
)
app.add_middleware(MeasureRequests)
measure_database(engine.sync_engine)


@app.get("/metrics", include_in_schema=False)
async def metrics() -> Response:
    body = generate_latest() + ("\n".join(metrics_lines()) + "\n").encode()
    return Response(body, headers={"Content-Type": CONTENT_TYPE_LATEST})

app.include_router(products.router)
app.include_router(products.admin_router)
app.include_router(search.router)
app.include_router(search.admin_router)
app.include_router(search.internal_router)
app.include_router(categories.router)
app.include_router(inventory.router)
app.include_router(inventory.admin_router)
app.include_router(stock_alerts.router)
app.include_router(reviews.router)
app.include_router(recommendations.router)
app.include_router(recommendations.admin_router)


app.add_api_route("/livez", liveness, methods=["GET"], include_in_schema=False)
install_documentation(app)


@app.get("/health", tags=["Health"])
async def health_check(
    session: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, str]:
    try:
        await session.execute(text("SELECT 1"))
    except SQLAlchemyError as error:
        logger.exception("Product Service database health check failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database unavailable",
        ) from error
    return {"status": "ok", "service": settings.app_name}
