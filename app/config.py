from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parent.parent / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "content-api"
    environment: Literal["local", "development", "production"] = "local"
    debug: bool = False
    database_url: str
    api_v1_prefix: str = "/api/v1"
    secret_key: str = "change-me-in-production"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7
    admin_email: str | None = None
    admin_password: str | None = None
    cors_origins: list[str] = ["*"]
    redis_url: str = "redis://localhost:6379/0"
    upload_dir: str = "uploads"

    @model_validator(mode="after")
    def _validate_production_secret(self) -> "Settings":
        if self.environment == "production" and self.secret_key == "change-me-in-production":
            raise ValueError("SECRET_KEY must be changed in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]


settings = get_settings()
