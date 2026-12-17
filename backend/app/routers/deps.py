"""Dependencias compartidas por los routers: repositorio, métrica y rango de fechas."""

from datetime import datetime
from typing import Annotated

import pandas as pd
from fastapi import Depends, Request

from app.config import Settings, get_settings
from app.errors import InvalidParameterError, InvalidRangeError, NoDataError
from app.repositories.base import DataRepository


def get_repository(request: Request) -> DataRepository:
    # Se crea una vez en el lifespan; en tests se sustituye con dependency_overrides.
    return request.app.state.repository


RepoDep = Annotated[DataRepository, Depends(get_repository)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


def to_local(dt: datetime | None, tz: str) -> pd.Timestamp | None:
    """Sin offset se interpreta en la zona configurada; con offset se convierte a ella."""
    if dt is None:
        return None
    ts = pd.Timestamp(dt)
    return ts.tz_localize(tz) if ts.tzinfo is None else ts.tz_convert(tz)


def resolve_metric(repo: DataRepository, metric: str | None) -> str:
    if metric is not None:
        return metric
    metrics = repo.list_metrics()
    if len(metrics) != 1:
        raise InvalidParameterError(
            "Hay varias métricas: indica cuál con el parámetro 'metric'.", {"metrics": metrics}
        )
    return metrics[0]


def load_series(
    repo: DataRepository, tz: str, metric: str | None, start: datetime | None, end: datetime | None
) -> pd.Series:
    """Serie de la métrica en [start, end]. Un rango parcialmente fuera de los datos queda
    recortado de forma natural; uno totalmente fuera es un error 404."""
    name = resolve_metric(repo, metric)
    lo, hi = to_local(start, tz), to_local(end, tz)
    if lo is not None and hi is not None and lo >= hi:
        raise InvalidRangeError("La fecha 'from' debe ser anterior a 'to'.", {"from": lo, "to": hi})
    available_from, available_to = repo.bounds(name)
    s = repo.get_series(name, lo, hi)
    if s.empty:
        raise NoDataError(
            "No hay datos en el rango pedido.",
            {"available_from": available_from, "available_to": available_to},
        )
    return s
