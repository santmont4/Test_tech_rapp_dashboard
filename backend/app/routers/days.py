"""Endpoints multi-día: curva diaria, calidad de datos y día vs. día. Sin lógica propia:
solo cargan la serie y llaman a los servicios."""

from datetime import date

import pandas as pd
from fastapi import APIRouter
from pydantic import BaseModel

from app.routers.deps import RepoDep, SettingsDep, load_series, to_local
from app.routers.series import From, To
from app.schemas.multiday import DailyProfiles, DataQualityReport, DayComparison
from app.services.ingestion import infer_step_seconds
from app.services.multiday import compare_days, daily_profiles
from app.services.quality import quality_report
from app.services.series import Granularity

router = APIRouter(tags=["days"])


class DayCompareRequest(BaseModel):
    metric: str | None = None
    day_a: date
    day_b: date
    granularity: Granularity = "5min"  # tamaño de la franja horaria para alinear


def _step(repo: RepoDep, raw: pd.Series) -> int:
    # Paso típico de toda la métrica: un rango corto no alcanza para estimarlo.
    return infer_step_seconds(repo.get_series(str(raw.name), None, None))


@router.get("/daily-profile")
def daily_profile(
    repo: RepoDep,
    settings: SettingsDep,
    metric: str | None = None,
    from_: From = None,
    to: To = None,
    granularity: Granularity = "10s",
) -> DailyProfiles:
    """Cada día alineado por hora del día. `granularity` es la mínima: sube sola hasta que el
    total quepa en 1.000 puntos."""
    raw = load_series(repo, settings.timezone, metric, from_, to)
    return daily_profiles(raw, granularity, _step(repo, raw))


@router.get("/quality")
def quality(
    repo: RepoDep,
    settings: SettingsDep,
    metric: str | None = None,
    from_: From = None,
    to: To = None,
) -> DataQualityReport:
    """Huecos, variaciones excluidas y cobertura del rango y de cada día. Sin rango, el
    periodo va del primer al último punto."""
    raw = load_series(repo, settings.timezone, metric, from_, to)
    step = _step(repo, raw)
    start = to_local(from_, settings.timezone)
    end = to_local(to, settings.timezone)
    if start is None:
        start = raw.index[0]
    if end is None:
        end = raw.index[-1] + pd.Timedelta(seconds=step)
    return quality_report(raw, start, end, step)


@router.post("/compare/days")
def compare_two_days(
    body: DayCompareRequest, repo: RepoDep, settings: SettingsDep
) -> DayComparison:
    s = load_series(repo, settings.timezone, body.metric, None, None)
    return compare_days(s, body.day_a, body.day_b, body.granularity)
