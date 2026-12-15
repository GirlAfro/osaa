import sys

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


_TESTING = "pytest" in sys.modules


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=None if _TESTING else ".env",
        extra="ignore",
    )

    database_url: str = "sqlite:///./osaa_dev.db"
    jwt_secret: str = ""
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = Field(default=15, ge=1)
    session_idle_minutes: int = Field(default=15, ge=1)
    password_min_length: int = Field(default=12, ge=12)
    password_max_age_days: int = Field(default=90, ge=1)
    max_failed_logins: int = Field(default=10, ge=1)
    lockout_minutes: int = Field(default=30, ge=1)
    inactive_disable_days: int = Field(default=90, ge=1)
    password_history_count: int = Field(default=4, ge=1)
    upload_dir: str = "./data/uploads"
    max_upload_mb: int = 25
    max_image_pixels: int = 4000
    ocr_confidence_threshold: float = 60.0
    cors_origins: str = "http://localhost:5173"
    ai_provider: str = "mock"
    ai_base_url: str = ""
    ai_model: str = ""
    ai_api_key: str = ""
    ai_timeout_seconds: int = Field(default=120, ge=1)


if _TESTING:
    settings = Settings(
        _env_file=None,
        database_url="sqlite://",
        jwt_secret="test-only-signing-key-not-for-production",
        ai_provider="mock",
        ai_base_url="",
        ai_model="",
        ai_api_key="",
    )
else:
    settings = Settings()
