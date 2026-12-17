from pathlib import Path

from app.repositories.memory import InMemoryRepository
from app.services.ingestion import load_wide_csv


class CsvRepository(InMemoryRepository):
    """Un solo CSV ancho del monitor, cargado y validado una vez al construirse."""

    def __init__(self, path: Path, tz: str) -> None:
        super().__init__(load_wide_csv(path, tz))
