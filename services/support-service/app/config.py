from base64 import b64decode
from typing import Literal
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_ENV_FILE = next((p / ".env" for p in Path(__file__).resolve().parents if (p / ".env").is_file()), None)

class Settings(BaseSettings):
    app_name: str = "support-service"
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5438/support_db"
    secret_key: str = Field(default="local-dev-secret-key", min_length=16)
    algorithm: Literal["HS256", "RS256"] = "HS256"
    jwt_public_key_b64: str = ""

    @property
    def jwt_verification_key(self) -> str | bytes:
        if self.algorithm == "HS256":
            return self.secret_key
        return b64decode(self.jwt_public_key_b64, validate=True)
    admin_user_ids: str = ""
    support_agent_user_ids: str = ""
    user_service_url: str = "http://localhost:8001"
    order_service_url: str = "http://localhost:8004"
    internal_service_token: SecretStr = SecretStr("local-dev-internal-token")
    redis_url: str = "redis://localhost:6379/6"
    rabbitmq_host: str = "localhost"
    rabbitmq_port: int = 5672
    rabbitmq_user: str = "forme"
    rabbitmq_password: SecretStr = SecretStr("forme-local-dev-password")
    domain_event_exchange: str = "forme.events"
    attachment_path: str = "/var/lib/jebicksonshop/support"
    allowed_origins: str = "http://localhost:3000"
    model_config = SettingsConfigDict(
        env_file=ROOT_ENV_FILE, extra="ignore", case_sensitive=False, hide_input_in_errors=True
    )

@lru_cache
def get_settings(): return Settings()

settings = get_settings()

def rabbitmq_url():
    return f"amqp://{quote(settings.rabbitmq_user, safe='')}:{quote(settings.rabbitmq_password.get_secret_value(), safe='')}@{settings.rabbitmq_host}:{settings.rabbitmq_port}/"
