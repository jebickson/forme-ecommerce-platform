from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status

from app.dependencies import Database, UserId
from app.schemas import (
    NotificationPage,
    NotificationResponse,
    ReadAllResponse,
    UnreadCountResponse,
)
from app.services import NotificationService

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("", response_model=NotificationPage)
async def list_notifications(
    session: Database,
    user_id: UserId,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> NotificationPage:
    return await NotificationService(session).list_for_user(user_id, offset, limit)


@router.get("/unread-count", response_model=UnreadCountResponse)
async def unread_count(
    session: Database,
    user_id: UserId,
) -> UnreadCountResponse:
    count = await NotificationService(session).unread_count(user_id)
    return UnreadCountResponse(unread_count=count)


@router.patch(
    "/{notification_id}/read",
    response_model=NotificationResponse,
    status_code=status.HTTP_200_OK,
)
async def mark_notification_read(
    notification_id: UUID,
    session: Database,
    user_id: UserId,
) -> NotificationResponse:
    return await NotificationService(session).mark_read(user_id, notification_id)


@router.post("/read-all", response_model=ReadAllResponse)
async def mark_all_read(
    session: Database,
    user_id: UserId,
) -> ReadAllResponse:
    return await NotificationService(session).mark_all_read(user_id)
