"""Re-muestreo y reducción de puntos para graficar."""

from typing import Literal

import numpy as np
import pandas as pd

from app.schemas.common import Gap, to_datetime
from app.services.ingestion import infer_step_seconds

Granularity = Literal["10s", "1min", "5min", "10min"]
Aggregation = Literal["last", "mean", "min", "max"]


def resample_series(s: pd.Series, granularity: Granularity, agg: Aggregation = "last") -> pd.Series:
    """Cambia la granularidad. Por defecto toma el último valor de cada intervalo porque
    la serie es un nivel (tiendas visibles en ese instante): sumar no tendría sentido.
    Cada intervalo se etiqueta con su inicio; los intervalos sin datos se omiten, no se rellenan."""
    return s.resample(granularity, label="left", closed="left").agg(agg).dropna()


def lttb(x: np.ndarray, y: np.ndarray, threshold: int) -> np.ndarray:
    """Largest-Triangle-Three-Buckets: devuelve los índices de los puntos que se conservan.

    Siempre conserva el primero y el último. Divide el resto en `threshold - 2` cubetas y en
    cada una elige el punto que forma el triángulo más grande con el punto elegido antes y el
    promedio de la cubeta siguiente: así se preservan picos y caídas visibles.
    """
    n = len(x)
    if threshold >= n:
        return np.arange(n)
    if threshold < 3:
        raise ValueError("threshold debe ser al menos 3")

    selected = np.empty(threshold, dtype=np.int64)
    selected[0], selected[-1] = 0, n - 1
    bucket_size = (n - 2) / (threshold - 2)
    previous = 0
    for i in range(threshold - 2):
        start = int(i * bucket_size) + 1
        end = int((i + 1) * bucket_size) + 1
        next_end = min(int((i + 2) * bucket_size) + 1, n)
        avg_x, avg_y = x[end:next_end].mean(), y[end:next_end].mean()
        area = np.abs(
            (x[previous] - avg_x) * (y[start:end] - y[previous])
            - (x[previous] - x[start:end]) * (avg_y - y[previous])
        )
        previous = start + int(np.argmax(area))
        selected[i + 1] = previous
    return selected


def downsample(s: pd.Series, max_points: int) -> pd.Series:
    """Si len(s) <= max_points devuelve s intacta; si no, aplica LTTB."""
    if len(s) <= max_points:
        return s
    x = s.index.asi8.astype("float64")  # el tiempo como número, para medir áreas
    return s.iloc[lttb(x, s.to_numpy(dtype="float64"), max_points)]


def detect_gaps(s: pd.Series, step_seconds: int | None = None) -> list[Gap]:
    """Huecos: saltos entre puntos consecutivos mayores que 1,5 × el paso típico.
    El margen de 0,5 pasos tolera pequeñas desviaciones del reloj del monitor."""
    if len(s) < 2:
        return []
    step = step_seconds or infer_step_seconds(s)
    diffs = s.index.to_series().diff().dt.total_seconds().to_numpy()
    return [
        Gap(
            start=to_datetime(s.index[i - 1]),
            end=to_datetime(s.index[i]),
            duration_seconds=float(diffs[i]),
        )
        for i in np.flatnonzero(diffs > 1.5 * step)
    ]
