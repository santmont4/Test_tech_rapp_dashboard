from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

from app.schemas.analysis import AlgorithmResult
from app.schemas.analytics import Comparison
from app.schemas.common import ExcludedChange, Gap, QualityStats


class ProfilePoint(BaseModel):
    t: datetime
    second_of_day: int  # segundos desde la medianoche local: eje X para superponer días
    v: float


class DayProfile(BaseModel):
    date: date
    points: list[ProfilePoint]
    gaps: list[Gap]  # huecos que tocan este día; los puntos no traen nulls


class DailyProfiles(BaseModel):
    metric: str
    granularity: str  # la realmente usada (sube sola si se pasaría del tope de puntos)
    n_points: int  # total entre todos los días, nunca más de MAX_RESPONSE_POINTS
    days: list[DayProfile]


class QualityGap(ExcludedChange):
    """Un hueco y la variación que se excluyó por cruzarlo (a 10 s son lo mismo)."""

    kind: Literal["night", "short"]


class DayQuality(QualityStats):
    date: date


class DataQualityReport(BaseModel):
    """Calidad de datos de un periodo. Mismo objeto para el dashboard y el chatbot."""

    step_seconds: int
    range: QualityStats
    days: list[DayQuality]
    gaps: list[QualityGap]


class SeasonalPoint(BaseModel):
    t: datetime
    v: float
    expected: float | None  # mediana del mismo horario en los otros días
    lower: float | None  # banda de lo habitual: fuera de ella hay anomalía
    upper: float | None
    score: float | None  # None: la franja no tiene suficientes días de referencia
    n_reference_days: int


class SeasonalAnomaly(BaseModel):
    timestamp: datetime
    value: float
    expected: float
    score: float
    direction: Literal["up", "down"]
    n_reference_days: int


class SeasonalAnomaliesResult(AlgorithmResult):
    reference_days: int  # días distintos usados como referencia
    unscored_points: int
    warning: str | None  # aviso si hay pocos días de referencia
    points: list[SeasonalPoint]
    anomalies: list[SeasonalAnomaly]


class SlotDiff(BaseModel):
    second_of_day: int
    value_a: float
    value_b: float
    diff: float  # b − a


class AlignedComparison(BaseModel):
    """Día A vs. día B solo en las franjas horarias que ambos tienen."""

    granularity: str
    n_slots_a: int
    n_slots_b: int
    n_common_slots: int
    mean_a: float | None
    mean_b: float | None
    mean_diff: float | None
    mean_pct_diff: float | None
    biggest_diff: SlotDiff | None


class DayComparison(BaseModel):
    comparison: Comparison  # días completos, mismos servicios que periodo A vs. B
    aligned: AlignedComparison
