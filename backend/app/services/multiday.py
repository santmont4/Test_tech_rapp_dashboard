"""Análisis entre días: curva diaria superpuesta y comparativa día vs. día.

Funciones puras sobre los servicios existentes (re-muestreo, huecos, comparación de periodos).
"""

from datetime import date

import numpy as np
import pandas as pd

from app.errors import InvalidRangeError
from app.schemas.analytics import Period
from app.schemas.common import pct, to_datetime
from app.schemas.multiday import (
    AlignedComparison,
    DailyProfiles,
    DayComparison,
    DayProfile,
    ProfilePoint,
    SlotDiff,
)
from app.services.analytics import compare_periods
from app.services.series import (
    MAX_RESPONSE_POINTS,
    Granularity,
    coarsen,
    detect_gaps,
    resample_series,
)

DAY = pd.Timedelta(days=1)


def second_of_day(index: pd.DatetimeIndex) -> np.ndarray:
    """Segundos desde la medianoche local de cada instante: la franja horaria."""
    # shortcut: supone días de 24 h (Bogotá no tiene horario de verano); revisar si cambia la zona.
    return (index - index.normalize()).total_seconds().to_numpy().astype(int)


def daily_profiles(
    s: pd.Series,
    granularity: Granularity,
    step_seconds: int,
    max_points: int = MAX_RESPONSE_POINTS,
) -> DailyProfiles:
    """Cada día de `s` como una curva sobre la hora del día, para superponerlos.

    La granularidad sube sola (`coarsen`) hasta que el total de puntos entre todos los días
    quepa en `max_points`. Los huecos se calculan sobre los datos crudos y se informan en
    cada día que tocan; los puntos nunca se rellenan."""
    resampled, used = coarsen(s, granularity, max_points)
    gaps = detect_gaps(s, step_seconds)
    days = []
    for day, part in resampled.groupby(resampled.index.date):
        lo = pd.Timestamp(day, tz=s.index.tz)
        points = [
            ProfilePoint(t=to_datetime(t), second_of_day=int(sec), v=float(v))
            for t, sec, v in zip(part.index, second_of_day(part.index), part, strict=True)
        ]
        day_gaps = [g for g in gaps if g.start < lo + DAY and g.end > lo]
        days.append(DayProfile(date=day, points=points, gaps=day_gaps))
    return DailyProfiles(metric=str(s.name), granularity=used, n_points=len(resampled), days=days)


def _by_slot(s: pd.Series, granularity: Granularity) -> pd.Series:
    r = resample_series(s, granularity)
    return pd.Series(r.to_numpy(), index=second_of_day(r.index))


def compare_days(
    s: pd.Series, day_a: date, day_b: date, granularity: Granularity = "5min"
) -> DayComparison:
    """Día A vs. día B. `comparison` usa los días completos con `compare_periods` (lo mismo
    que periodo A vs. B); `aligned` compara solo las franjas horarias que ambos tienen, porque
    la serie depende mucho de la hora: una madrugada sin datos sesgaría las medias."""
    if day_a == day_b:
        raise InvalidRangeError("Elige dos días distintos.", {"day_a": day_a, "day_b": day_b})
    periods = []
    for d in (day_a, day_b):
        lo = pd.Timestamp(d, tz=s.index.tz)
        periods.append(Period(start=lo, end=lo + DAY - pd.Timedelta(microseconds=1)))
    comparison = compare_periods(s, periods[0], periods[1])

    a, b = (_by_slot(s.loc[p.start : p.end], granularity) for p in periods)
    common = a.index.intersection(b.index)
    mean_a = mean_b = diff_mean = None
    biggest = None
    if len(common):
        ca, cb = a.loc[common], b.loc[common]
        mean_a, mean_b = float(ca.mean()), float(cb.mean())
        diff_mean = mean_b - mean_a
        diff = cb - ca
        slot = int(diff.abs().idxmax())
        biggest = SlotDiff(
            second_of_day=slot,
            value_a=float(ca.loc[slot]),
            value_b=float(cb.loc[slot]),
            diff=float(diff.loc[slot]),
        )
    if len(common) < max(len(a), len(b)):
        comparison.warnings.append(
            f"Los días no cubren las mismas horas: la comparación alineada usa solo las "
            f"{len(common)} franjas de {granularity} que tienen ambos."
        )
    aligned = AlignedComparison(
        granularity=granularity,
        n_slots_a=len(a),
        n_slots_b=len(b),
        n_common_slots=len(common),
        mean_a=mean_a,
        mean_b=mean_b,
        mean_diff=diff_mean,
        mean_pct_diff=pct(diff_mean, mean_a)
        if diff_mean is not None and mean_a is not None
        else None,
        biggest_diff=biggest,
    )
    return DayComparison(comparison=comparison, aligned=aligned)
