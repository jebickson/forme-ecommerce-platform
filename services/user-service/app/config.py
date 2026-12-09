from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Application
    app_name: str = "user-service"
    debug: bool = False
    allowed_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Database
    database_url: str

    # Redis
    redis_url: str = "redis://localhost:6379"

    # JWT
    secret_key: str
    algorithm: Literal["HS256"] = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7
    admin_user_ids: str = ""
    support_agent_user_ids: str = ""
    admin_mfa_key: SecretStr = SecretStr("")
    password_reset_signing_key: SecretStr = SecretStr("")
    password_reset_mail_token: SecretStr = SecretStr("")
    user_service_token: SecretStr = SecretStr("local-dev-user-service-token")
    rabbitmq_host: str = "localhost"
    rabbitmq_port: int = Field(default=5672, ge=1, le=65535)
    rabbitmq_user: str = "forme"
    rabbitmq_password: SecretStr = SecretStr("forme-local-dev-password")
    domain_event_exchange: str = "forme.events"
    outbox_publish_interval_seconds: float = Field(default=2, gt=0, le=60)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
