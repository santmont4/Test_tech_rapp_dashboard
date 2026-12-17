import math
from datetime import datetime

import pandas as pd
from pydantic import BaseModel


def to_datetime(ts: pd.Timestamp | datetime) -> datetime:
    """pd.Timestamp -> datetime estándar, para que Pydantic lo serialice como ISO con offset."""
    return ts.to_pydatetime() if isinstance(ts, pd.Timestamp) else ts


def finite_or_none(x: float | None) -> float | None:
    """inf y NaN no son JSON válido: se devuelven como null."""
    if x is None or not math.isfinite(x):
        return None
    return float(x)


def pct(numerator: float, denominator: float) -> float | None:
    """Variación porcentual; None si el denominador es 0."""
    if denominator == 0:
        return None
    return finite_or_none(numerator / denominator * 100)


class Point(BaseModel):
    t: datetime
    v: float


class Gap(BaseModel):
    """Hueco: tramo sin datos entre dos puntos consecutivos. No se rellena ni se interpola."""

    start: datetime  # último punto antes del hueco
    end: datetime  # primer punto después del hueco
    duration_seconds: float


class ExcludedChange(Gap):
    """Variación que cruza un hueco: no es un cambio real en 10 s, así que no entra en los
    cálculos de variación, pero se reporta para que no desaparezca en silencio."""

    delta: float


class DataQuality(BaseModel):
    excluded_intervals: int
    excluded: list[ExcludedChange]


class QualityStats(BaseModel):
    start: datetime  # periodo evaluado (denominador de la cobertura)
    end: datetime
    n_points: int
    coverage_pct: float  # % del periodo con datos: puntos × paso / duración
    n_gaps: int
    n_night_gaps: int
    n_short_gaps: int
    gap_seconds: float  # tiempo sin datos dentro de los huecos
    excluded_changes: int  # variaciones que cruzan un hueco (excluidas de todo cálculo)
