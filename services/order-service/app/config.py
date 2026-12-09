from base64 import b64decode
from typing import Literal
from functools import lru_cache
from pathlib import Path

from pydantic import Field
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
    app_name: str = "order-service"
    debug: bool = False
    user_service_url: str = "http://localhost:8001"
    database_url: str = (
        "postgresql+asyncpg://postgres:postgres@localhost:5434/orders_db"
    )
    secret_key: str = Field(min_length=16)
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
    order_refund_token: str = ""
    product_service_url: str = "http://localhost:8002"
    cart_service_url: str = "http://localhost:8003"
    payment_service_url: str = "http://localhost:8005"
    delivery_service_url: str = "http://localhost:8006"
    order_delivery_token: str = ""
    internal_service_token: str = Field(
        default="local-dev-internal-token",
        min_length=16,
    )
    payment_service_token: str = Field(
        default="local-dev-payment-token",
        min_length=16,
    )
    reservation_ttl_seconds: int = Field(default=900, ge=60, le=3600)
    return_window_days: int = Field(default=30, ge=1, le=365)
    reconcile_interval_seconds: int = Field(default=20, ge=5, le=300)
    request_connect_timeout: float = Field(default=1.5, gt=0, le=10)
    request_read_timeout: float = Field(default=5, gt=0, le=30)
    rabbitmq_host: str = "localhost"
    rabbitmq_port: int = Field(default=5672, ge=1, le=65535)
    rabbitmq_user: str = "forme"
    rabbitmq_password: str = "forme-local-dev-password"
    domain_event_exchange: str = "forme.events"
    outbox_publish_interval_seconds: float = Field(default=2, gt=0, le=60)
    invoice_storage_path: str = "/var/lib/jebicksonshop/invoices"
    invoice_business_name: str = "JebicksonShop"
    invoice_business_address: str = ""
    invoice_business_email: str = ""
    invoice_business_phone: str = ""
    invoice_gst_number: str = ""
    invoice_service_token: str = Field(default="local-dev-invoice-service-token", min_length=16)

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
