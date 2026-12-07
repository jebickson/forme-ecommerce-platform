from functools import lru_cache
from pathlib import Path
from urllib.parse import quote

from pydantic import Field, SecretStr, field_validator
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
    app_name: str = "payment-service"
    debug: bool = False
    user_service_url: str = "http://localhost:8001"
    database_url: str = (
        "postgresql+asyncpg://postgres:postgres@localhost:5435/payments_db"
    )
    secret_key: str = Field(default="local-dev-secret-key", min_length=16)
    algorithm: str = "HS256"
    admin_user_ids: str = ""
    order_refund_token: str = ""
    order_service_url: str = "http://localhost:8004"
    payment_service_token: str = Field(
        default="local-dev-payment-token",
        min_length=16,
    )
    razorpay_key_id: str = "rzp_test_not_configured"
    razorpay_key_secret: SecretStr = SecretStr("not-configured")
    razorpay_webhook_secret: SecretStr | None = None
    request_connect_timeout: float = Field(default=1.5, gt=0, le=10)
    request_read_timeout: float = Field(default=5, gt=0, le=30)
    rabbitmq_host: str = "localhost"
    rabbitmq_port: int = Field(default=5672, ge=1, le=65535)
    rabbitmq_user: str = "forme"
    rabbitmq_password: SecretStr = SecretStr("forme-local-dev-password")
    payment_event_queue: str = "forme.payment.completed.v1"
    payment_event_exchange: str = "forme.payment.events"
    domain_event_exchange: str = "forme.events"
    outbox_publish_interval_seconds: float = Field(default=2, gt=0, le=60)

    @field_validator("razorpay_key_id")
    @classmethod
    def require_test_mode_key(cls, value: str) -> str:
        if not value.startswith("rzp_test_"):
            raise ValueError("Only Razorpay Test Mode keys are supported.")
        return value

    @field_validator("razorpay_webhook_secret", mode="before")
    @classmethod
    def empty_webhook_secret_is_unset(cls, value: object) -> object:
        return None if value == "" else value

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
    return f"amqp://{username}:{password}@{settings.rabbitmq_host}:{settings.rabbitmq_port}/"
