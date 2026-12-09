from base64 import b64decode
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
    algorithm: Literal["HS256", "RS256"] = "HS256"
    jwt_public_key_b64: str = ""
    jwt_private_key_b64: SecretStr = SecretStr("")

    @property
    def jwt_signing_key(self) -> str | bytes:
        if self.algorithm == "HS256":
            return self.secret_key
        return b64decode(self.jwt_private_key_b64.get_secret_value(), validate=True)

    @property
    def jwt_verification_key(self) -> str | bytes:
        if self.algorithm == "HS256":
            return self.secret_key
        return b64decode(self.jwt_public_key_b64, validate=True)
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
        hide_input_in_errors=True,
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
