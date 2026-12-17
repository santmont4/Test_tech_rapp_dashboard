from datetime import datetime
from typing import Annotated

import pandas as pd
from fastapi import APIRouter, Query

from app.routers.deps import RepoDep, SettingsDep, load_series
from app.schemas.common import Point, to_datetime
from app.schemas.series import MetricInfo, MetricsResponse, SeriesResponse
from app.services.ingestion import infer_step_seconds
from app.services.series import Granularity, downsample, resample_series

router = APIRouter(tags=["series"])

From = Annotated[datetime | None, Query(alias="from", description="ISO 8601; sin offset = Bogotá")]
To = Annotated[datetime | None, Query(description="ISO 8601; sin offset = Bogotá")]
MaxPoints = Annotated[int | None, Query(ge=10, le=2000)]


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
            )
        )
    return MetricsResponse(metrics=infos)


def _response(
    metric: str, granularity: str, s: pd.Series, values: pd.Series, max_points: int
) -> SeriesResponse:
    out = downsample(values, max_points)
    return SeriesResponse(
        metric=metric,
        granularity=granularity,
        from_=to_datetime(s.index[0]),
        to=to_datetime(s.index[-1]),
        n_original=len(values),
        n_returned=len(out),
        downsampled=len(out) < len(values),
        points=[Point(t=to_datetime(t), v=float(v)) for t, v in out.items()],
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
    s = resample_series(load_series(repo, settings.timezone, metric, from_, to), granularity)
    limit = max_points or settings.max_points_response
    return _response(str(s.name), granularity, s, s, limit)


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
    """Igual que /series, pero cada valor es la variación respecto al punto anterior."""
    s = resample_series(load_series(repo, settings.timezone, metric, from_, to), granularity)
    limit = max_points or settings.max_points_response
    return _response(str(s.name), granularity, s, s.diff().dropna(), limit)
