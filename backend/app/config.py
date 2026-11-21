from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./osaa_dev.db"
    jwt_secret: str = ""
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = Field(default=15, ge=1)
    upload_dir: str = "./data/uploads"
    max_upload_mb: int = 10
    max_pdf_ocr_pages: int = 20
    max_image_pixels: int = 4000
    ocr_confidence_threshold: float = 60.0
    cors_origins: str = "http://localhost:5173"
    ai_provider: str = "mock"
    ai_base_url: str = ""
    ai_model: str = ""
    ai_api_key: str = ""
    ai_timeout_seconds: int = Field(default=120, ge=1)


settings = Settings()
