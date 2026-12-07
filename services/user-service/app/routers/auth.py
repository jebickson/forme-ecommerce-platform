from fastapi import APIRouter, Depends, status
from fastapi.security import OAuth2PasswordRequestForm

from app.dependencies import CurrentUser, UserServiceDep
from app.schemas import LoginRequest, TokenResponse, UserRegister, UserResponse
from app.services.auth import create_access_token, create_refresh_token

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
async def register(data: UserRegister, service: UserServiceDep) -> UserResponse:
    user = await service.register(data)
    return UserResponse.model_validate(user)


@router.post(
    "/login",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
)
async def login(
    service: UserServiceDep,
    form_data: OAuth2PasswordRequestForm = Depends(),
) -> TokenResponse:
    user = await service.authenticate(form_data.username, form_data.password)
    return TokenResponse(
        access_token=create_access_token(str(user.id), user.session_version),
        refresh_token=create_refresh_token(str(user.id), user.session_version),
    )

@router.get("/session", status_code=status.HTTP_204_NO_CONTENT)
async def check_session(_user: CurrentUser) -> None:
    return None
