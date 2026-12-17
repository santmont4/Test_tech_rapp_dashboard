from pathlib import Path

from app.repositories.base import DataRepository
from app.repositories.csv_repository import CsvRepository
from app.repositories.parquet_repository import ParquetRepository


def build_repository(path: Path, tz: str) -> DataRepository:
    """Elige la implementación por extensión: .parquet (consolidado) o .csv (una ventana)."""
    if path.suffix.lower() == ".parquet":
        return ParquetRepository(path, tz)
    return CsvRepository(path, tz)
