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
    app_name: str = "notification-service"
    database_url: str = (
        "postgresql+asyncpg://postgres:postgres@localhost:5437/notifications_db"
    )
    secret_key: str = Field(default="local-dev-secret-key", min_length=16)
    algorithm: str = "HS256"
    user_service_url: str = "http://localhost:8001"
    user_service_token: SecretStr = SecretStr("local-dev-user-service-token")
    request_connect_timeout: float = Field(default=1.5, gt=0, le=10)
    request_read_timeout: float = Field(default=5, gt=0, le=30)
    rabbitmq_host: str = "localhost"
    rabbitmq_port: int = Field(default=5672, ge=1, le=65535)
    rabbitmq_user: str = "forme"
    rabbitmq_password: SecretStr = SecretStr("forme-local-dev-password")
    domain_event_exchange: str = "forme.events"
    notification_queue: str = "forme.notification.events.v1"
    retry_queue: str = "forme.notification.retry.10s"
    dead_letter_queue: str = "forme.notification.dead-letter.v1"
    retry_delay_ms: int = Field(default=10000, ge=100, le=300000)
    max_retries: int = Field(default=5, ge=0, le=20)
    smtp_host: str | None = None
    smtp_port: int = Field(default=1025, ge=1, le=65535)
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_use_tls: bool = False
    smtp_starttls: bool = False
    email_from: str = "hello@forme.local"
    email_from_name: str = "Forme"
    storefront_url: str = "http://localhost:3000"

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
