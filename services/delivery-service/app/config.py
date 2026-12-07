from functools import lru_cache
from pathlib import Path
from urllib.parse import quote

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
    app_name: str = "delivery-service"
    debug: bool = False
    user_service_url: str = "http://localhost:8001"
    database_url: str = (
        "postgresql+asyncpg://postgres:postgres@localhost:5436/delivery_db"
    )
    secret_key: str = Field(default="local-dev-secret-key", min_length=16)
    algorithm: str = "HS256"
    admin_user_ids: str = ""
    order_delivery_token: str = ""
    rabbitmq_host: str = "localhost"
    rabbitmq_port: int = Field(default=5672, ge=1, le=65535)
    rabbitmq_user: str = "forme"
    rabbitmq_password: SecretStr = SecretStr("forme-local-dev-password")
    payment_event_queue: str = "forme.payment.completed.v1"
    payment_event_exchange: str = "forme.payment.events"
    domain_event_exchange: str = "forme.events"
    outbox_publish_interval_seconds: float = Field(default=2, gt=0, le=60)
    estimated_delivery_days: int = Field(default=5, ge=1, le=30)
    request_connect_timeout: float = Field(default=1.5, gt=0, le=10)
    request_read_timeout: float = Field(default=5, gt=0, le=30)

    model_config = SettingsConfigDict(
        env_file=ROOT_ENV_FILE,
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()


def rabbitmq_url() -> str:
    username = quote(settings.rabbitmq_user, safe="")
    password = quote(settings.rabbitmq_password.get_secret_value(), safe="")
    return (
        f"amqp://{username}:{password}@"
        f"{settings.rabbitmq_host}:{settings.rabbitmq_port}/"
    )
