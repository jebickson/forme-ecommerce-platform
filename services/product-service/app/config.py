from base64 import b64decode
from typing import Literal
from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_ENV_FILE = next(
    (
        parent / ".env"
        for parent in Path(__file__).resolve().parents
        if (parent / ".env").is_file()
    ),
    Path("/.env"),
)


class Settings(BaseSettings):
    app_name: str = "product-service"
    debug: bool = False
    user_service_url: str = "http://localhost:8001"
    order_service_url: str = "http://localhost:8004"
    redis_url: str = "redis://localhost:6379/2"
    rabbitmq_host: str = "localhost"
    rabbitmq_port: int = 5672
    rabbitmq_user: str = "forme"
    rabbitmq_password: SecretStr = SecretStr("guest")
    domain_event_exchange: str = "forme.events"
    outbox_publish_interval_seconds: float = 2
    database_url: str = (
        "postgresql+asyncpg://postgres:postgres@localhost:5433/products_db"
    )
    secret_key: str
    algorithm: Literal["HS256", "RS256"] = "HS256"
    jwt_public_key_b64: str = ""

    @property
    def jwt_verification_key(self) -> str | bytes:
        if self.algorithm == "HS256":
            return self.secret_key
        return b64decode(self.jwt_public_key_b64, validate=True)
    admin_user_ids: str = ""
    order_to_product_token: str = ""
    product_to_order_token: str = ""
    internal_service_token: str = Field(
        default="local-dev-internal-token",
        min_length=16,
    )
    max_inventory_reservation_seconds: int = Field(default=3600, ge=60, le=86400)

    model_config = SettingsConfigDict(
        hide_input_in_errors=True,
        env_file=ROOT_ENV_FILE,
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
