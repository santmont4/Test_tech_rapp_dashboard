"""Re-muestreo y reducción de puntos para graficar."""

from typing import Literal, get_args

import numpy as np
import pandas as pd

from app.schemas.common import DataQuality, ExcludedChange, Gap, to_datetime
from app.services.ingestion import infer_step_seconds

Granularity = Literal["10s", "1min", "5min", "10min", "15min", "30min", "1h"]
GRANULARITIES: list[Granularity] = list(get_args(Granularity))  # de fina a gruesa
Aggregation = Literal["last", "mean", "min", "max"]
# Ningún endpoint devuelve más puntos que esto (gráficos fluidos y JSON livianos).
MAX_RESPONSE_POINTS = 1000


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


def _gap_mask(s: pd.Series, step_seconds: int | None) -> tuple[np.ndarray, np.ndarray]:
    """Para cada punto (desde el segundo): segundos desde el anterior y si ese salto es un
    hueco (> 1,5 × paso típico; el margen tolera pequeñas desviaciones del reloj)."""
    seconds = s.index.to_series().diff().dt.total_seconds().to_numpy()[1:]
    step = step_seconds or infer_step_seconds(s)
    return seconds, seconds > 1.5 * step


def detect_gaps(s: pd.Series, step_seconds: int | None = None) -> list[Gap]:
    """Huecos: saltos entre puntos consecutivos mayores que 1,5 × el paso típico. No se rellenan."""
    if len(s) < 2:
        return []
    seconds, is_gap = _gap_mask(s, step_seconds)
    return [
        Gap(
            start=to_datetime(s.index[i]),
            end=to_datetime(s.index[i + 1]),
            duration_seconds=float(seconds[i]),
        )
        for i in np.flatnonzero(is_gap)
    ]


def split_deltas(s: pd.Series, step_seconds: int | None = None) -> tuple[pd.Series, DataQuality]:
    """Variación entre puntos consecutivos, sin las que cruzan un hueco.

    Tras 6 h sin datos, "último antes − primero después" no es un cambio ocurrido en un paso:
    tratarlo como tal inventa caídas y subidas récord. Se excluye de todo cálculo de variación
    y se devuelve en `DataQuality` para que quede a la vista. El índice de cada variación es
    el instante del punto que la cierra.
    """
    deltas = s.diff().iloc[1:]
    if deltas.empty:
        return deltas, DataQuality(excluded_intervals=0, excluded=[])
    seconds, is_gap = _gap_mask(s, step_seconds)
    excluded = [
        ExcludedChange(
            start=to_datetime(s.index[i]),
            end=to_datetime(s.index[i + 1]),
            duration_seconds=float(seconds[i]),
            delta=float(deltas.iloc[i]),
        )
        for i in np.flatnonzero(is_gap)
    ]
    return deltas[~is_gap], DataQuality(excluded_intervals=len(excluded), excluded=excluded)


def coarsen(
    s: pd.Series, granularity: Granularity, max_points: int = MAX_RESPONSE_POINTS
) -> tuple[pd.Series, Granularity]:
    """Re-muestrea a `granularity`; si quedan más de `max_points`, sube a la siguiente
    granularidad más gruesa. Devuelve la serie y la granularidad realmente usada."""
    for g in GRANULARITIES[GRANULARITIES.index(granularity) :]:
        out = resample_series(s, g)
        if len(out) <= max_points:
            return out, g
    # shortcut: con 1 h el límite se supera a partir de ~41 días; agregar "1d" si hace falta.
    return out, g


def last_full_day(
    start: pd.Timestamp, end: pd.Timestamp, step_seconds: int
) -> tuple[pd.Timestamp, pd.Timestamp] | None:
    """Último día calendario completo dentro de [start, end], en la zona de los datos.
    Un día está completo si los datos llegan hasta su último paso (p. ej. 23:59:50).
    None si los datos no cubren ningún día entero desde su medianoche."""
    day_start = (end + pd.Timedelta(seconds=step_seconds)).normalize() - pd.Timedelta(days=1)
    if day_start < start:
        return None
    return day_start, day_start + pd.Timedelta(days=1) - pd.Timedelta(microseconds=1)
