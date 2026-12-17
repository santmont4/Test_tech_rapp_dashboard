from datetime import datetime
from typing import Annotated

import pandas as pd
from fastapi import APIRouter, Query

from app.repositories.base import DataRepository
from app.routers.deps import RepoDep, SettingsDep, load_series
from app.schemas.common import Point, to_datetime
from app.schemas.series import MetricInfo, MetricsResponse, SeriesResponse
from app.services.ingestion import infer_step_seconds
from app.services.series import (
    MAX_RESPONSE_POINTS,
    Granularity,
    detect_gaps,
    downsample,
    resample_series,
    split_deltas,
)

router = APIRouter(tags=["series"])

From = Annotated[datetime | None, Query(alias="from", description="ISO 8601; sin offset = Bogotá")]
To = Annotated[datetime | None, Query(description="ISO 8601; sin offset = Bogotá")]
MaxPoints = Annotated[int | None, Query(ge=10, le=MAX_RESPONSE_POINTS)]


@router.get("/metrics")
def list_metrics(repo: RepoDep) -> MetricsResponse:
    infos = []
    for name in repo.list_metrics():
        s = repo.get_series(name, None, None)
        start, end = repo.bounds(name)
        infos.append(
            MetricInfo(
                name=name,
                start=to_datetime(start),
                end=to_datetime(end),
                n_points=len(s),
                step_seconds=infer_step_seconds(s),
                n_gaps=len(detect_gaps(s)),
            )
        )
    return MetricsResponse(metrics=infos)


def _response(
    repo: DataRepository, raw: pd.Series, granularity: Granularity, max_points: int, deltas: bool
) -> SeriesResponse:
    s = resample_series(raw, granularity)
    quality = None
    values = s
    if deltas:
        values, quality = split_deltas(s)  # las que cruzan huecos van a `quality`
    out = downsample(values, max_points)
    # Huecos sobre los datos crudos del rango, con el paso típico de toda la métrica:
    # un rango corto no alcanza para estimar el paso. No se insertan nulls en `points`.
    step = infer_step_seconds(repo.get_series(str(raw.name), None, None))
    return SeriesResponse(
        metric=str(raw.name),
        granularity=granularity,
        from_=to_datetime(s.index[0]),
        to=to_datetime(s.index[-1]),
        n_original=len(values),
        n_returned=len(out),
        downsampled=len(out) < len(values),
        points=[Point(t=to_datetime(t), v=float(v)) for t, v in out.items()],
        gaps=detect_gaps(raw, step),
        quality=quality,
    )


@router.get("/series")
def get_series(
    repo: RepoDep,
    settings: SettingsDep,
    metric: str | None = None,
    from_: From = None,
    to: To = None,
    granularity: Granularity = "10s",
    max_points: MaxPoints = None,
) -> SeriesResponse:
    raw = load_series(repo, settings.timezone, metric, from_, to)
    limit = max_points or settings.max_points_response
    return _response(repo, raw, granularity, limit, deltas=False)


@router.get("/deltas")
def get_deltas(
    repo: RepoDep,
    settings: SettingsDep,
    metric: str | None = None,
    from_: From = None,
    to: To = None,
    granularity: Granularity = "10s",
    max_points: MaxPoints = None,
) -> SeriesResponse:
    """Igual que /series, pero cada valor es la variación respecto al punto anterior.
    Las variaciones que cruzan un hueco no se devuelven como puntos: van en `quality`."""
    raw = load_series(repo, settings.timezone, metric, from_, to)
    limit = max_points or settings.max_points_response
    return _response(repo, raw, granularity, limit, deltas=True)
