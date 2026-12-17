from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

# Raíz del repo: backend/app/config.py -> sube dos niveles.
REPO_ROOT = Path(__file__).resolve().parents[2]
# Dataset consolidado por scripts/build_dataset.py (los CSV crudos no se despliegan).
# En Vercel solo se empaqueta backend/: scripts/vercel_build.py copia ahí el dataset.
_BUNDLED_DATA = Path(__file__).resolve().parents[1] / "data" / "availability.parquet"
DEFAULT_DATA_PATH = (
    _BUNDLED_DATA if _BUNDLED_DATA.exists() else REPO_ROOT / "data" / "availability.parquet"
)


class Settings(BaseSettings):
    """Configuración solo por variables de entorno (o backend/.env), nunca en código."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    env: Literal["dev", "prod"] = "dev"
    data_path: Path = DEFAULT_DATA_PATH
    timezone: str = "America/Bogota"
    cors_origins: list[str] = ["http://localhost:5173"]
    max_points_response: int = 500
    # Chat: preguntas por IP por ventana y largo máximo del mensaje.
    chat_rate_limit: int = 20
    chat_rate_window_seconds: int = 60
    chat_max_message_chars: int = 500


@lru_cache
def get_settings() -> Settings:
    return Settings()
