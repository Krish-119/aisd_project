"""
Application configuration management using Pydantic Settings.
Reads configuration from environment variables or .env file.
"""

from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    ENVIRONMENT: str = Field(default="development")
    DEBUG: bool = Field(default=True)
    HOST: str = Field(default="127.0.0.1")
    PORT: int = Field(default=8000)

    # Database Configuration (PostgreSQL default in lab, SQLite zero-config fallback)
    DATABASE_URL: str = Field(default="sqlite:///./energy_grid.db")

    # Grid Defaults
    DEFAULT_GRID_CAPACITY_KW: float = Field(default=600.0)
    DEFAULT_ZONE_ID: str = Field(default="ZONE_EAST_01")

    # Simulator Settings
    SIMULATOR_INTERVAL_SECONDS: float = Field(default=2.0)
    SIMULATOR_BATCH_SIZE: int = Field(default=1)
    SIMULATOR_API_URL: str = Field(default="http://127.0.0.1:8000/api/v1/energy/consumption")

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore"
    )


settings = Settings()
