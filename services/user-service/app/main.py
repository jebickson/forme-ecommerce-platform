import asyncio
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from shop_api_docs import install_documentation
from shop_resilience import liveness

from app.config import settings
from app.database import engine
from app.outbox import UserOutboxPublisher
from app.request_limits import RequestBodyLimit
from app.routers import auth, mfa, password_reset, security, session, users, wishlist


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.redis = Redis.from_url(
        settings.redis_url, decode_responses=True, max_connections=20,
        socket_connect_timeout=1.0, socket_timeout=1.0, health_check_interval=30,
    )
    publisher = UserOutboxPublisher()
    task = asyncio.create_task(publisher.run())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        await publisher.close()
        await app.state.redis.aclose()
        await engine.dispose()


app = FastAPI(
    title="User Service",
    description="Handles user authentication and profile management",
    version="0.1.0",
    lifespan=lifespan,
    docs_url=None, redoc_url=None, openapi_url=None,
)

app.add_middleware(RequestBodyLimit, maximum=32 * 1024)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[value.strip() for value in settings.allowed_origins.split(",") if value.strip() and value.strip() != "*"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

app.include_router(auth.router)
app.include_router(session.router)
app.include_router(security.router)
app.include_router(mfa.router)
app.include_router(wishlist.router)
app.include_router(password_reset.router)
app.include_router(users.router)
app.include_router(users.internal_router)
app.include_router(users.admin_router)


@app.exception_handler(RequestValidationError)
async def validation_error(_request: Request, error: RequestValidationError) -> JSONResponse:
    return JSONResponse({"detail": [
        {key: item[key] for key in ("type", "loc", "msg")} for item in error.errors()
    ]}, status_code=422, headers={"Cache-Control": "no-store"})


app.add_api_route("/livez", liveness, methods=["GET"], include_in_schema=False)
install_documentation(app)


@app.get("/health", tags=["Health"])
async def health_check(request: Request):
    try:
        async with asyncio.timeout(2):
            async with engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
            await request.app.state.redis.ping()
    except (TimeoutError, SQLAlchemyError, RedisError, OSError):
        return JSONResponse({"status": "unavailable", "service": settings.app_name}, status_code=503)
    return {"status": "ok", "service": settings.app_name}
