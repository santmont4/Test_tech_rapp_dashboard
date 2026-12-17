from datetime import datetime

import pandas as pd
from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from app.routers.deps import RepoDep, SettingsDep, load_series, resolve_metric
from app.schemas.analysis import (
    AlgorithmInfo,
    AlgorithmResult,
    AnomaliesResult,
    ChangepointsResult,
    MovingAverageResult,
    TrendResult,
)
from app.services.algorithms import (
    ALGORITHM_CATALOG,
    detect_anomalies,
    detect_changepoints,
    linear_trend,
    moving_average,
)
from app.services.ingestion import infer_step_seconds
from app.services.series import Granularity, coarsen, last_full_day

router = APIRouter(prefix="/analysis", tags=["analysis"])


class AnalysisRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    metric: str | None = None
    from_: datetime | None = Field(default=None, alias="from")
    to: datetime | None = None
    granularity: Granularity = "10s"


# Los rangos válidos de cada parámetro se validan en el servicio contra ALGORITHM_CATALOG.
class MovingAverageRequest(AnalysisRequest):
    window_points: int = 6


class AnomaliesRequest(AnalysisRequest):
    sensitivity: float = 3.5


class TrendRequest(AnalysisRequest):
    horizon_points: int = 30


class ChangepointsRequest(AnalysisRequest):
    threshold_sigma: float = 4.0
    drift_sigma: float = 0.5
    min_gap_points: int = 6


def _prepare(
    body: AnalysisRequest, repo: RepoDep, settings: SettingsDep
) -> tuple[pd.Series, dict[str, int | float | str]]:
    """Serie lista para un algoritmo y el contexto realmente usado (rango y granularidad).

    Sin rango, se analiza el último día completo (o todo, si no hay ninguno). Si la serie
    supera MAX_RESPONSE_POINTS se sube la granularidad, para que la respuesta no pase de
    ~1.000 puntos.
    """
    start, end = body.from_, body.to
    if start is None and end is None:
        name = resolve_metric(repo, body.metric)
        full = repo.get_series(name, None, None)
        day = last_full_day(full.index[0], full.index[-1], infer_step_seconds(full))
        if day is not None:
            start, end = day
    raw = load_series(repo, settings.timezone, body.metric, start, end)
    s, granularity = coarsen(raw, body.granularity)
    context: dict[str, int | float | str] = {
        "from": raw.index[0].isoformat(),
        "to": raw.index[-1].isoformat(),
        "granularity": granularity,
    }
    return s, context


def _with_context[R: AlgorithmResult](result: R, context: dict[str, int | float | str]) -> R:
    result.params.update(context)
    return result


@router.get("/catalog")
def catalog() -> list[AlgorithmInfo]:
    return ALGORITHM_CATALOG


@router.post("/moving-average")
def run_moving_average(
    body: MovingAverageRequest, repo: RepoDep, settings: SettingsDep
) -> MovingAverageResult:
    s, context = _prepare(body, repo, settings)
    return _with_context(moving_average(s, body.window_points), context)


@router.post("/anomalies")
def run_anomalies(body: AnomaliesRequest, repo: RepoDep, settings: SettingsDep) -> AnomaliesResult:
    s, context = _prepare(body, repo, settings)
    return _with_context(detect_anomalies(s, body.sensitivity), context)


@router.post("/trend")
def run_trend(body: TrendRequest, repo: RepoDep, settings: SettingsDep) -> TrendResult:
    s, context = _prepare(body, repo, settings)
    return _with_context(linear_trend(s, body.horizon_points), context)


@router.post("/changepoints")
def run_changepoints(
    body: ChangepointsRequest, repo: RepoDep, settings: SettingsDep
) -> ChangepointsResult:
    s, context = _prepare(body, repo, settings)
    result = detect_changepoints(s, body.threshold_sigma, body.drift_sigma, body.min_gap_points)
    return _with_context(result, context)
