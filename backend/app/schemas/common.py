import math
from datetime import datetime

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field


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


class TimeRange(BaseModel):
    """Rango tal como lo recibe/expone la API: campos 'from' y 'to'."""

    model_config = ConfigDict(populate_by_name=True)

    from_: datetime | None = Field(default=None, alias="from")
    to: datetime | None = None
