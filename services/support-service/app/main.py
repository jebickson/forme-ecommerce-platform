import asyncio
from contextlib import asynccontextmanager, suppress
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from shop_api_docs import install_documentation
from shop_resilience import liveness

from app.config import settings
from app.database import engine, get_db
from app.outbox import SupportOutboxPublisher
from app.realtime import redis
from app.routers import admin, router

@asynccontextmanager
async def lifespan(app: FastAPI):
    from app.auth import session_http_pool

    async with session_http_pool(), service_lifespan(app):
        yield


@asynccontextmanager
async def service_lifespan(app: FastAPI):
    publisher = SupportOutboxPublisher()
    task = asyncio.create_task(publisher.run())
    try: yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError): await task
        await publisher.close(); await redis.aclose(); await engine.dispose()

app = FastAPI(title="JebicksonShop Support Service", version="1.0.0", lifespan=lifespan,
              docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(CORSMiddleware, allow_origins=[item.strip() for item in settings.allowed_origins.split(",") if item.strip() and item.strip() != "*"], allow_credentials=False, allow_methods=["GET", "POST", "PATCH"], allow_headers=["Authorization", "Content-Type"])
app.include_router(router)
app.include_router(admin)

app.add_api_route("/livez", liveness, methods=["GET"], include_in_schema=False)
install_documentation(app)


@app.get("/health")
async def health():
    try:
        async with asyncio.timeout(2):
            async with engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
            await redis.ping()
        return {"status": "ok", "service": settings.app_name, "database": "ok", "redis": "ok"}
    except Exception as error: raise HTTPException(503, "Support dependencies are unavailable.") from error
