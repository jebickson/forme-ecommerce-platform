import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import engine, get_db
from app.routers import categories, inventory, products, reviews, recommendations, search, stock_alerts
from app.review_outbox import ReviewOutboxPublisher
from app.services.inventory import inventory_expiry_loop
from redis.asyncio import Redis

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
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
)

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
