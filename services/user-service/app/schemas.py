import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, SecretStr, field_validator

# ─── Base ────────────────────────────────────────────────────────────────────

class UserBase(BaseModel):
    email: EmailStr
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)


# ─── Requests ────────────────────────────────────────────────────────────────

def validate_password_strength(value: str) -> str:
    if len(value.encode("utf-8")) > 72:
        raise ValueError("Password is too long for secure storage")
    if not any(c.isupper() for c in value):
        raise ValueError("Password must contain at least one uppercase letter")
    if not any(c.isdigit() for c in value):
        raise ValueError("Password must contain at least one digit")
    return value


class UserRegister(UserBase):
    password: str = Field(min_length=8, max_length=64)

    @field_validator("password")
    @classmethod
    def password_strength(cls, value: str) -> str:
        return validate_password_strength(value)


class UserUpdate(BaseModel):
    first_name: str | None = Field(default=None, min_length=1, max_length=100)
    last_name: str | None = Field(default=None, min_length=1, max_length=100)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


# ─── Responses ───────────────────────────────────────────────────────────────

class UserResponse(UserBase):
    id: uuid.UUID
    is_active: bool
    is_verified: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class UserContactResponse(BaseModel):
    email: EmailStr
    first_name: str
    last_name: str

    model_config = {"from_attributes": True}


class UserPage(BaseModel):
    items: list[UserResponse]
    total: int
    offset: int
    limit: int


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    access_expires_in: int
    refresh_expires_in: int


class RefreshRequest(BaseModel):
    refresh_token: SecretStr = Field(min_length=1, max_length=4096)


class SessionResponse(BaseModel):
    id: uuid.UUID
    created_at: datetime
    last_used_at: datetime
    expires_at: datetime
    current: bool


class MessageResponse(BaseModel):
    message: str
