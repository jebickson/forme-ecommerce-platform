import asyncio
from logging.config import fileConfig

from alembic import context
from app.config import settings
from app.database import Base
from app.review_models import HelpfulVote, Review, ReviewOutboxEvent  # noqa: F401
from app.stock_alerts import StockSubscription  # noqa: F401
from app.models import ProductInteraction, RecommendationPreference, RecommendationConfig, SearchEvent, SearchPromotion, SearchSynonym  # noqa: F401
from app.models import (  # noqa: F401
    AdminAuditLog,
    Category,
    InventoryReservation,
    Product,
)
from sqlalchemy.ext.asyncio import create_async_engine

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=settings.database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        transaction_per_migration=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata, transaction_per_migration=True)
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    async with engine.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
