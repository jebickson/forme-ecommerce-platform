import logging
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request, status
from redis.asyncio import Redis
from redis.exceptions import RedisError
from starlette.responses import JSONResponse

from shop_api_docs import install_documentation
from shop_resilience import liveness

from app.config import settings
from app.dependencies import get_redis
from app.products import (
    ProductClient,
    ProductNotFound,
    ProductServiceUnavailable,
)
from app.routers.cart import router as cart_router
from app.schemas import HealthResponse

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    from app.dependencies import session_http_pool

    async with session_http_pool(), service_lifespan(app):
        yield


@asynccontextmanager
async def service_lifespan(app: FastAPI):
    app.state.redis = Redis.from_url(
        settings.redis_url,
        encoding="utf-8",
        decode_responses=True,
        health_check_interval=30,
        socket_connect_timeout=1,
        socket_timeout=2,
    )
    app.state.product_client = ProductClient(
        base_url=settings.product_service_url,
        connect_timeout=settings.product_connect_timeout,
        read_timeout=settings.product_read_timeout,
    )
    yield
    await app.state.product_client.close()
    await app.state.redis.aclose()


app = FastAPI(
    title="Cart Service",
    description=(
        "Authenticated Redis-backed shopping carts with Product Service price "
        "and stock validation."
    ),
    version="1.0.0",
    lifespan=lifespan,
    docs_url=None, redoc_url=None, openapi_url=None,
)
app.include_router(cart_router)


@app.exception_handler(ProductNotFound)
async def product_not_found_handler(
    _request: Request,
    _error: ProductNotFound,
) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_404_NOT_FOUND,
        content={"detail": "This product is no longer available."},
    )


@app.exception_handler(ProductServiceUnavailable)
async def product_service_error_handler(
    _request: Request,
    _error: ProductServiceUnavailable,
) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"detail": "The product catalogue is temporarily unavailable."},
    )


@app.exception_handler(RedisError)
async def redis_error_handler(
    _request: Request,
    error: RedisError,
) -> JSONResponse:
    logger.error(
        "Cart Service Redis request failed",
        exc_info=(type(error), error, error.__traceback__),
    )
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"detail": "Cart storage is temporarily unavailable."},
    )


app.add_api_route("/livez", liveness, methods=["GET"], include_in_schema=False)
install_documentation(app)


@app.get("/health", response_model=HealthResponse, tags=["Health"])
async def health_check(
    redis: Annotated[Redis, Depends(get_redis)],
) -> HealthResponse:
    try:
        await redis.ping()
    except RedisError as error:
        logger.exception("Cart Service Redis health check failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Cart storage is unavailable.",
        ) from error
    return HealthResponse(status="ok", service=settings.app_name, redis="ok")
