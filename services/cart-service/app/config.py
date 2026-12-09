from base64 import b64decode
from typing import Literal
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        hide_input_in_errors=True,
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Cart Service"
    secret_key: str = Field(min_length=16)
    algorithm: Literal["HS256", "RS256"] = "HS256"
    jwt_public_key_b64: str = ""

    @property
    def jwt_verification_key(self) -> str | bytes:
        if self.algorithm == "HS256":
            return self.secret_key
        return b64decode(self.jwt_public_key_b64, validate=True)
    redis_url: str = "redis://localhost:6379/1"
    product_service_url: str = "http://localhost:8002"
    user_service_url: str = "http://localhost:8001"
    cart_key_prefix: str = "forme:cart:v1"
    cart_ttl_seconds: int = Field(default=2_592_000, ge=60)
    max_cart_items: int = Field(default=100, ge=1, le=500)
    product_connect_timeout: float = Field(default=1.0, gt=0)
    product_read_timeout: float = Field(default=3.0, gt=0)


settings = Settings()
