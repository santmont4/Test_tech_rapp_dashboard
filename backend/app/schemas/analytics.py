from datetime import datetime

from pydantic import BaseModel

from app.schemas.common import DataQuality, QualityStats


class Summary(BaseModel):
    metric: str
    start: datetime
    end: datetime
    n_points: int
    first_value: float
    last_value: float
    min_value: float
    min_at: datetime
    max_value: float
    max_at: datetime
    mean: float
    median: float
    std: float | None  # None con un solo punto
    abs_change: float
    pct_change: float | None
    up_intervals: int
    down_intervals: int
    flat_intervals: int
    quality: DataQuality  # variaciones que cruzan huecos: excluidas de los conteos


class Change(BaseModel):
    timestamp: datetime
    value: float
    delta: float
    pct_delta: float | None


class Period(BaseModel):
    start: datetime
    end: datetime


class Comparison(BaseModel):
    a: Summary
    b: Summary
    mean_diff: float
    mean_pct_diff: float | None
    net_change_a: float
    net_change_b: float
    data_quality_a: QualityStats  # cobertura y huecos de cada periodo
    data_quality_b: QualityStats
    warnings: list[str]  # p. ej. coberturas muy distintas: la comparación puede estar sesgada
