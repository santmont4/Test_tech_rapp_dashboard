from pathlib import Path

import pandas as pd

from app.errors import MetricNotFoundError
from app.services.ingestion import load_wide_csv, validate_long


class CsvRepository:
    """Carga y valida el CSV una sola vez al construirse y lo sirve desde memoria."""

    def __init__(self, path: Path, tz: str) -> None:
        df = load_wide_csv(path, tz)
        validate_long(df)
        self._series: dict[str, pd.Series] = {
            str(metric): group.set_index("timestamp")["value"].rename(str(metric))
            for metric, group in df.groupby("metric", sort=True)
        }

    def list_metrics(self) -> list[str]:
        return list(self._series)

    def bounds(self, metric: str) -> tuple[pd.Timestamp, pd.Timestamp]:
        s = self._get(metric)
        return s.index[0], s.index[-1]

    def get_series(
        self, metric: str, start: pd.Timestamp | None, end: pd.Timestamp | None
    ) -> pd.Series:
        # .loc con fechas sobre un índice ordenado es inclusivo en ambos extremos.
        return self._get(metric).loc[start:end].copy()

    def _get(self, metric: str) -> pd.Series:
        try:
            return self._series[metric]
        except KeyError:
            raise MetricNotFoundError(
                f"La métrica '{metric}' no existe.", {"available": self.list_metrics()}
            ) from None
