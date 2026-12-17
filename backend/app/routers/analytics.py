from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field

from app.errors import InvalidRangeError
from app.routers.deps import RepoDep, SettingsDep, load_series, to_local
from app.routers.series import From, To
from app.schemas.analytics import Change, Comparison, Period, Summary
from app.schemas.common import DataQuality
from app.services.analytics import Direction, compare_periods, compute_summary, top_changes
from app.services.series import Granularity, resample_series, split_deltas

router = APIRouter(tags=["analytics"])


class ChangesResponse(BaseModel):
    granularity: str
    items: list[Change]
    quality: DataQuality  # variaciones que cruzan huecos: no compiten por el top


class RangeIn(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    from_: datetime = Field(alias="from")
    to: datetime


class CompareRequest(BaseModel):
    metric: str | None = None
    a: RangeIn
    b: RangeIn


@router.get("/summary")
def summary(
    repo: RepoDep,
    settings: SettingsDep,
    metric: str | None = None,
    from_: From = None,
    to: To = None,
) -> Summary:
    return compute_summary(load_series(repo, settings.timezone, metric, from_, to))


@router.get("/changes")
def changes(
    repo: RepoDep,
    settings: SettingsDep,
    metric: str | None = None,
    from_: From = None,
    to: To = None,
    granularity: Granularity = "10s",
    top: Annotated[int, Query(ge=1, le=100)] = 10,
    direction: Direction = "abs",
) -> ChangesResponse:
    s = resample_series(load_series(repo, settings.timezone, metric, from_, to), granularity)
    _, quality = split_deltas(s)
    return ChangesResponse(
        granularity=granularity, items=top_changes(s, top, direction), quality=quality
    )


@router.post("/compare")
def compare(body: CompareRequest, repo: RepoDep, settings: SettingsDep) -> Comparison:
    tz = settings.timezone
    periods = []
    for label, r in (("A", body.a), ("B", body.b)):
        start, end = to_local(r.from_, tz), to_local(r.to, tz)
        assert start is not None and end is not None
        if start >= end:
            raise InvalidRangeError(
                f"En el periodo {label}, 'from' debe ser anterior a 'to'.", {"period": label}
            )
        periods.append(Period(start=start, end=end))
    s = load_series(repo, tz, body.metric, None, None)
    return compare_periods(s, periods[0], periods[1])
