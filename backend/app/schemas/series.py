from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import DataQuality, Gap, Point


class HealthResponse(BaseModel):
    status: str
    data_loaded: bool
    metrics: list[str]
    n_points: int
    version: str


class MetricInfo(BaseModel):
    name: str
    start: datetime
    end: datetime
    n_points: int
    step_seconds: int
    n_gaps: int


class MetricsResponse(BaseModel):
    metrics: list[MetricInfo]


class SeriesResponse(BaseModel):
    """`from` y `to` son el rango real devuelto (ya recortado a los datos existentes)."""

    model_config = ConfigDict(populate_by_name=True)

    metric: str
    granularity: str
    from_: datetime = Field(alias="from")
    to: datetime
    n_original: int
    n_returned: int
    downsampled: bool
    points: list[Point]
    gaps: list[Gap]  # huecos dentro del rango pedido; los puntos no traen nulls
    quality: DataQuality | None = None  # solo en /deltas: variaciones excluidas por huecos
