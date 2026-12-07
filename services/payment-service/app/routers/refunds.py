import secrets
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.managed_refunds import RefundAuthorization, authorize, refund_statuses


async def require_order_service(
    token: Annotated[str | None, Header(alias="X-Order-Refund-Token")] = None,
) -> None:
    if not token or not settings.order_refund_token or not secrets.compare_digest(token, settings.order_refund_token):
        raise HTTPException(status_code=401, detail="Order service authentication required.")


router = APIRouter(prefix="/internal/refunds", dependencies=[Depends(require_order_service)])
Database = Annotated[AsyncSession, Depends(get_db)]


@router.post("", status_code=202)
async def authorize_refund(request: RefundAuthorization, session: Database):
    return await authorize(session, request)


@router.get("")
async def statuses(case_id: Annotated[list[UUID], Query(min_length=1, max_length=100)], session: Database):
    return await refund_statuses(session, case_id)
