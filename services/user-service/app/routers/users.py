import secrets
import uuid
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, status

from app.config import settings
from app.dependencies import CurrentUser, UserServiceDep
from app.schemas import (
    MessageResponse,
    UserContactResponse,
    UserResponse,
    UserUpdate,
)

router = APIRouter(prefix="/users", tags=["Users"])
internal_router = APIRouter(prefix="/internal/users", tags=["Internal Users"])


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
async def get_user(user_id: uuid.UUID, service: UserServiceDep) -> UserResponse:
    user = await service.get_by_id(user_id)
    return UserResponse.model_validate(user)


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
) -> UserContactResponse:
    expected = settings.user_service_token.get_secret_value()
    if service_token is None or not secrets.compare_digest(service_token, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Service authentication is required.",
        )
    user = await service.get_by_id(user_id)
    return UserContactResponse.model_validate(user)