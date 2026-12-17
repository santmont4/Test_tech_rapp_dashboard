from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.schemas.common import DataQuality


class AlgorithmParam(BaseModel):
    name: str
    type: Literal["int", "float"]
    default: float
    min: float
    max: float
    description: str


class AlgorithmInfo(BaseModel):
    """Ficha de un algoritmo, escrita para que la entienda alguien no técnico."""

    id: str
    name: str
    what_it_does: str
    when_to_use: str
    limitations: str
    params: list[AlgorithmParam]


class AlgorithmResult(BaseModel):
    algorithm: str
    params: dict[str, int | float | str]  # los realmente usados
    headline: str
    # Variaciones que cruzan huecos (excluidas). Solo en algoritmos que trabajan con variaciones.
    quality: DataQuality | None = None


class SmoothedPoint(BaseModel):
    t: datetime
    v: float
    smoothed: float | None  # null en los primeros puntos, sin ventana completa


class MovingAverageResult(AlgorithmResult):
    points: list[SmoothedPoint]


class Anomaly(BaseModel):
    timestamp: datetime
    value: float
    delta: float
    score: float
    direction: Literal["up", "down"]


class AnomalyEvent(BaseModel):
    start: datetime
    end: datetime
    n_points: int
    net_change: float


class AnomaliesResult(AlgorithmResult):
    anomalies: list[Anomaly]
    events: list[AnomalyEvent]


class ForecastPoint(BaseModel):
    t: datetime
    v: float
    lower: float
    upper: float


class TrendResult(AlgorithmResult):
    slope_per_minute: float
    r2: float | None
    forecast: list[ForecastPoint]
    indicative: bool
    warning: str


class Changepoint(BaseModel):
    timestamp: datetime
    direction: Literal["acceleration", "deceleration"]


class ChangepointsResult(AlgorithmResult):
    changepoints: list[Changepoint]
