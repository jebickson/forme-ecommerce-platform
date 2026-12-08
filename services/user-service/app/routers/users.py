import secrets
import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Query, status

from app.config import settings
from app.dependencies import AdminUser, CurrentUser, UserRepo, UserServiceDep
from app.schemas import (
    MessageResponse,
    UserContactResponse,
    UserPage,
    UserResponse,
    UserUpdate,
)

router = APIRouter(prefix="/users", tags=["Users"])
internal_router = APIRouter(prefix="/internal/users", tags=["Internal Users"])
admin_router = APIRouter(prefix="/admin/users", tags=["User Administration"])


def require_service_token(token: str | None) -> None:
    expected = settings.user_service_token.get_secret_value()
    if not expected or token is None or not secrets.compare_digest(token, expected):
        raise HTTPException(status_code=401, detail="Service authentication is required.")


def configured_ids(raw: str) -> set[uuid.UUID]:
    ids = set()
    for item in raw.split(","):
        try:
            ids.add(uuid.UUID(item.strip()))
        except ValueError:
            continue
    return ids


@internal_router.get("/support-recipients", include_in_schema=False)
async def support_recipients(
    repository: UserRepo,
    assigned_to: uuid.UUID | None = None,
    exclude: uuid.UUID | None = None,
    service_token: Annotated[str | None, Header(alias="X-Internal-Service-Token")] = None,
) -> dict[str, list[uuid.UUID]]:
    require_service_token(service_token)
    admins = configured_ids(settings.admin_user_ids)
    eligible = admins | configured_ids(settings.support_agent_user_ids)
    active = await repository.active_ids(eligible)
    if assigned_to in active:
        recipients = {assigned_to}
    else:
        recipients = (admins & active) or active
    return {"items": sorted(recipients - {exclude})}


@internal_router.get("/inventory-recipients", include_in_schema=False)
async def inventory_recipients(
    repository: UserRepo,
    service_token: Annotated[str | None, Header(alias="X-Internal-Service-Token")] = None,
) -> dict[str, list[uuid.UUID]]:
    require_service_token(service_token)
    return {"items": sorted(await repository.active_ids(configured_ids(settings.admin_user_ids)))}


@admin_router.get("", response_model=UserPage)
async def list_customers(
    repository: UserRepo,
    _admin: AdminUser,
    q: str | None = Query(default=None, min_length=1, max_length=200),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
) -> UserPage:
    users, total = await repository.list_users(
        query=q,
        offset=offset,
        limit=limit,
    )
    return UserPage(
        items=[UserResponse.model_validate(user) for user in users],
        total=total,
        offset=offset,
        limit=limit,
    )


@admin_router.get("/metrics")
async def customer_metrics(
    repository: UserRepo,
    _admin: AdminUser,
) -> dict[str, int]:
    return {"total_customers": await repository.count_users()}


@admin_router.get("/analytics")
async def customer_analytics(
    repository: UserRepo,
    _admin: AdminUser,
    start_date: date = Query(...),
    end_date: date = Query(...),
) -> dict[str, int]:
    if end_date < start_date or (end_date - start_date).days > 365:
        from fastapi import HTTPException
        raise HTTPException(status_code=422, detail="Date range must be valid and no longer than 366 days.")
    return await repository.registration_analytics(start_date, end_date)


@admin_router.get("/session", response_model=UserResponse)
async def admin_session(admin: AdminUser) -> UserResponse:
    return UserResponse.model_validate(admin)


@admin_router.get("/{user_id}", response_model=UserResponse)
async def get_customer(
    user_id: uuid.UUID, service: UserServiceDep, _admin: AdminUser,
) -> UserResponse:
    return UserResponse.model_validate(await service.get_by_id(user_id))


@router.get(
    "/me",
    response_model=UserResponse,
)
async def get_me(current_user: CurrentUser) -> UserResponse:
    return UserResponse.model_validate(current_user)


@router.patch(
    "/me",
    response_model=UserResponse,
)
async def update_me(
    data: UserUpdate,
    current_user: CurrentUser,
    service: UserServiceDep,
) -> UserResponse:
    user = await service.update(current_user, data)
    return UserResponse.model_validate(user)


@router.delete(
    "/me",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
)
async def delete_me(
    current_user: CurrentUser,
    service: UserServiceDep,
) -> MessageResponse:
    await service.delete(current_user)
    return MessageResponse(message="Account deleted successfully")


@router.get(
    "/{user_id}",
    response_model=UserResponse,
)
async def get_user(user_id: uuid.UUID, current_user: CurrentUser) -> UserResponse:
    if user_id != current_user.id:
        raise HTTPException(status_code=404, detail="User not found")
    return UserResponse.model_validate(current_user)


@internal_router.get(
    "/{user_id}/contact",
    response_model=UserContactResponse,
    include_in_schema=False,
)
async def get_internal_contact(
    user_id: uuid.UUID,
    service: UserServiceDep,
    service_token: Annotated[
        str | None,
        Header(alias="X-Internal-Service-Token"),
    ] = None,
    active_only: bool = False,
) -> UserContactResponse:
    require_service_token(service_token)
    user = await service.get_by_id(user_id)
    if active_only and not user.is_active:
        raise HTTPException(status_code=404, detail="User not found.")
    return UserContactResponse.model_validate(user)
