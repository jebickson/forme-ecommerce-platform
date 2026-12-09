from base64 import b64decode
from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import quote

from pydantic import AliasChoices, Field, SecretStr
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
    algorithm: Literal["HS256", "RS256"] = "HS256"
    jwt_public_key_b64: str = ""

    @property
    def jwt_verification_key(self) -> str | bytes:
        if self.algorithm == "HS256":
            return self.secret_key
        return b64decode(self.jwt_public_key_b64, validate=True)
    admin_user_ids: str = ""
    user_service_url: str = "http://localhost:8001"
    order_service_url: str = "http://localhost:8004"
    invoice_service_token: SecretStr = SecretStr("local-dev-invoice-service-token")
    password_reset_mail_token: SecretStr = SecretStr("")
    user_service_token: SecretStr = SecretStr("local-dev-user-service-token")
    request_connect_timeout: float = Field(default=1.5, gt=0, le=10)
    request_read_timeout: float = Field(default=5, gt=0, le=30)
    rabbitmq_host: str = "localhost"
    rabbitmq_port: int = Field(default=5672, ge=1, le=65535)
    rabbitmq_user: str = "forme"
    rabbitmq_password: SecretStr = SecretStr("forme-local-dev-password")
    domain_event_exchange: str = "forme.events"
    notification_queue: str = "forme.notification.events.v1"
    notification_prefetch: int = Field(default=1, ge=1, le=8)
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
    email_from_name: str = "JebicksonShop"
    public_frontend_url: str = Field(
        default="http://localhost:3000",
        validation_alias=AliasChoices("PUBLIC_FRONTEND_URL", "STOREFRONT_URL"),
    )
    email_delivery_poll_seconds: float = Field(default=2, gt=0, le=60)
    email_request_timeout_seconds: float = Field(default=8, gt=0, le=30)
    email_max_retries: int = Field(default=5, ge=0, le=20)
    email_retry_base_seconds: int = Field(default=5, ge=1, le=300)
    email_retry_max_seconds: int = Field(default=900, ge=1, le=86400)
    email_provider: Literal["smtp", "resend", "brevo"] = "resend"
    resend_enabled: bool = False
    resend_api_key: SecretStr | None = None
    resend_from_email: str = "onboarding@resend.dev"
    resend_from_name: str = "JebicksonShop"
    resend_test_recipient: str | None = None
    brevo_enabled: bool = False
    brevo_api_key: SecretStr | None = None
    brevo_sender_email: str | None = None
    brevo_sender_name: str = "JebicksonShop"
    brevo_test_recipient: str | None = None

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


def rabbitmq_url() -> str:
    username = quote(settings.rabbitmq_user, safe="")
    password = quote(settings.rabbitmq_password.get_secret_value(), safe="")
    return (
        f"amqp://{username}:{password}@"
        f"{settings.rabbitmq_host}:{settings.rabbitmq_port}/"
    )
