import asyncio
import logging

from app.after_sales import reconcile_after_sales
from app.clients import OrderClients
from app.config import settings
from app.database import AsyncSessionLocal
from app.services.orders import (
    reconcile_release_requests,
    release_finished_reservations,
    retry_pending_reservations,
)

logger = logging.getLogger(__name__)


async def reconciliation_loop(clients: OrderClients) -> None:
    while True:
        try:
            async with AsyncSessionLocal() as session:
                await retry_pending_reservations(session, clients)
                await release_finished_reservations(session, clients)
                await reconcile_release_requests(session, clients)
                await reconcile_after_sales(session, clients)
        except Exception:
            logger.exception("Order reservation reconciliation failed")
        await asyncio.sleep(settings.reconcile_interval_seconds)
