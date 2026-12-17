from datetime import datetime

import pandas as pd
from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from app.routers.deps import RepoDep, SettingsDep, load_series
from app.schemas.analysis import (
    AlgorithmInfo,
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
from app.services.series import Granularity, resample_series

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


def _series(body: AnalysisRequest, repo: RepoDep, settings: SettingsDep) -> pd.Series:
    s = load_series(repo, settings.timezone, body.metric, body.from_, body.to)
    return resample_series(s, body.granularity)


@router.get("/catalog")
def catalog() -> list[AlgorithmInfo]:
    return ALGORITHM_CATALOG


@router.post("/moving-average")
def run_moving_average(
    body: MovingAverageRequest, repo: RepoDep, settings: SettingsDep
) -> MovingAverageResult:
    return moving_average(_series(body, repo, settings), body.window_points)


@router.post("/anomalies")
def run_anomalies(body: AnomaliesRequest, repo: RepoDep, settings: SettingsDep) -> AnomaliesResult:
    return detect_anomalies(_series(body, repo, settings), body.sensitivity)


@router.post("/trend")
def run_trend(body: TrendRequest, repo: RepoDep, settings: SettingsDep) -> TrendResult:
    return linear_trend(_series(body, repo, settings), body.horizon_points)


@router.post("/changepoints")
def run_changepoints(
    body: ChangepointsRequest, repo: RepoDep, settings: SettingsDep
) -> ChangepointsResult:
    return detect_changepoints(
        _series(body, repo, settings), body.threshold_sigma, body.drift_sigma, body.min_gap_points
    )
