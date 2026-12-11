"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for PRAVAAH 360 FastAPI backend."""

    app_name: str = "PRAVAAH 360 API"
    app_version: str = "0.1.0-milestone1"
    database_url: str = "sqlite:///./pravaah360_dev.db"
    jwt_secret: str = "pravaah360_hackathon_dev_secret_change_in_prod"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 480
    demo_simulation_mode: bool = True
    default_reserve_pct: float = 0.15
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    cors_origin_regex: str | None = r"https://.*\.vercel\.app"

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    """Return cached settings singleton."""
    return Settings()
