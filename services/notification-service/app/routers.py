from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status
from sqlalchemy import func, select

from app.dependencies import AdminUserId, Database, UserId
from app.models import EmailDelivery, Notification
from app.schemas import (
    AdminEmailDeliveryPage,
    NotificationPage,
    NotificationResponse,
    ReadAllResponse,
    UnreadCountResponse,
)
from app.services import NotificationService

router = APIRouter(prefix="/notifications", tags=["Notifications"])
admin_router = APIRouter(
    prefix="/admin/email-deliveries",
    tags=["Notification Administration"],
)


@admin_router.get("", response_model=AdminEmailDeliveryPage)
async def list_email_deliveries(
    session: Database,
    _admin_user_id: AdminUserId,
    channel: str | None = Query(default=None, min_length=1, max_length=16),
    delivery_status: str | None = Query(
        default=None,
        alias="status",
        min_length=1,
        max_length=16,
    ),
    event_type: str | None = Query(default=None, min_length=1, max_length=80),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
) -> AdminEmailDeliveryPage:
    statement = select(
        EmailDelivery,
        Notification.event_type,
        Notification.title,
    ).join(Notification, Notification.id == EmailDelivery.notification_id)
    filters = []
    if channel:
        filters.append(EmailDelivery.channel == channel)
    if delivery_status:
        filters.append(EmailDelivery.status == delivery_status)
    if event_type:
        filters.append(Notification.event_type == event_type)
    if filters:
        statement = statement.where(*filters)
    count_statement = select(func.count()).select_from(EmailDelivery).join(
        Notification,
        Notification.id == EmailDelivery.notification_id,
    )
    if filters:
        count_statement = count_statement.where(*filters)
    total = await session.scalar(count_statement)
    rows = await session.execute(
        statement.order_by(EmailDelivery.created_at.desc())
        .offset(offset)
        .limit(limit)
    )
    items = [
        {
            "id": delivery.id,
            "event_id": delivery.event_id,
            "user_id": delivery.user_id,
            "notification_id": delivery.notification_id,
            "event_type": row_event_type,
            "title": title,
            "channel": delivery.channel,
            "status": delivery.status,
            "retry_count": delivery.retry_count,
            "provider_message_id": delivery.provider_message_id,
            "error_details": delivery.error_details,
            "created_at": delivery.created_at,
            "sent_at": delivery.sent_at,
        }
        for delivery, row_event_type, title in rows.all()
    ]
    return AdminEmailDeliveryPage(
        items=items,
        total=total or 0,
        offset=offset,
        limit=limit,
    )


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
