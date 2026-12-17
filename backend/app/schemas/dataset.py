from datetime import datetime

from pydantic import BaseModel

from app.schemas.common import Gap


class SkippedFile(BaseModel):
    file: str
    reason: str


class Conflict(BaseModel):
    metric: str
    timestamp: datetime
    values: list[float]
    kept: float
    kept_from: str


class MetricManifest(BaseModel):
    start: datetime
    end: datetime
    n_points: int
    step_seconds: int
    gaps: list[Gap]


class Manifest(BaseModel):
    """Trazabilidad del ETL: qué se leyó, qué se descartó y por qué."""

    files_read: list[str]
    files_skipped: list[SkippedFile]
    rows_total: int  # filas leídas, antes de deduplicar
    rows_final: int
    exact_duplicates: int  # misma (métrica, fecha, valor) en varios archivos: se descartan
    conflicts: int  # misma (métrica, fecha) con valores distintos: gana el último archivo
    conflict_examples: list[Conflict]  # hasta 20, para revisar a mano
    metrics: dict[str, MetricManifest]
