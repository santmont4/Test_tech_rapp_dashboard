from pathlib import Path

import pandas as pd

from app.repositories.memory import InMemoryRepository


class ParquetRepository(InMemoryRepository):
    """Dataset consolidado por scripts/build_dataset.py. Es lo único que se carga al arrancar:
    el despliegue no depende de los ~200 CSV crudos."""

    def __init__(self, path: Path, tz: str) -> None:
        df = pd.read_parquet(path, columns=["timestamp", "metric", "value"])
        df["timestamp"] = df["timestamp"].dt.tz_convert(tz)
        super().__init__(df)
