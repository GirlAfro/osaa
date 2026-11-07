from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./osaa_dev.db"
    jwt_secret: str = ""
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 120
    upload_dir: str = "./data/uploads"
    max_upload_mb: int = 10
    cors_origins: str = "http://localhost:5173"


settings = Settings()
