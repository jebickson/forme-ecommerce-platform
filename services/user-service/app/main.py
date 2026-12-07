import asyncio
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.database import engine
from app.outbox import UserOutboxPublisher
from app.routers import auth, password_reset, users, wishlist


@asynccontextmanager
async def lifespan(app: FastAPI):
    publisher = UserOutboxPublisher()
    task = asyncio.create_task(publisher.run())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        await publisher.close()
        await engine.dispose()


app = FastAPI(
    title="User Service",
    description="Handles user authentication and profile management",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(wishlist.router)
app.include_router(password_reset.router)
app.include_router(users.router)
app.include_router(users.internal_router)
app.include_router(users.admin_router)


@app.get("/health", tags=["Health"])
async def health_check() -> dict:
    return {"status": "ok", "service": settings.app_name}