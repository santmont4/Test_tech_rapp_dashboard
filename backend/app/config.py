from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

# Raíz del repo: backend/app/config.py -> sube dos niveles.
REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATA_PATH = REPO_ROOT / "data" / "AVAILABILITY-data_-_2026-02-11T155953_683.csv"


class Settings(BaseSettings):
    """Configuración solo por variables de entorno (o backend/.env), nunca en código."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    env: Literal["dev", "prod"] = "dev"
    data_path: Path = DEFAULT_DATA_PATH
    timezone: str = "America/Bogota"
    cors_origins: list[str] = ["http://localhost:5173"]
    max_points_response: int = 500


@lru_cache
def get_settings() -> Settings:
    return Settings()
