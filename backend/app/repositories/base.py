from typing import Protocol

import pandas as pd


class DataRepository(Protocol):
    """Fuente de datos. Hoy es un CSV en memoria; mañana puede ser Postgres/Timescale
    sin tocar servicios ni API, porque todos dependen solo de esta interfaz."""

    def list_metrics(self) -> list[str]: ...

    def bounds(self, metric: str) -> tuple[pd.Timestamp, pd.Timestamp]: ...

    def get_series(
        self, metric: str, start: pd.Timestamp | None, end: pd.Timestamp | None
    ) -> pd.Series:
        """Series con DatetimeIndex tz-aware, name=metric, orden ascendente.
        Rango cerrado [start, end]; None significa sin límite."""
        ...
