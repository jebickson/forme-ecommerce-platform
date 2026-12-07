from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Cart Service"
    secret_key: str = Field(min_length=16)
    algorithm: str = "HS256"
    redis_url: str = "redis://localhost:6379/1"
    product_service_url: str = "http://localhost:8002"
    user_service_url: str = "http://localhost:8001"
    cart_key_prefix: str = "forme:cart:v1"
    cart_ttl_seconds: int = Field(default=2_592_000, ge=60)
    max_cart_items: int = Field(default=100, ge=1, le=500)
    product_connect_timeout: float = Field(default=1.0, gt=0)
    product_read_timeout: float = Field(default=3.0, gt=0)


settings = Settings()
