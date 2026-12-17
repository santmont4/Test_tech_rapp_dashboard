"""Calidad de datos: huecos (nocturnos y cortos), variaciones excluidas y cobertura.

Un solo objeto (`DataQualityReport`) para el dashboard, las comparativas y el chatbot.
"""

import pandas as pd

from app.schemas.common import ExcludedChange, QualityStats
from app.schemas.multiday import DataQualityReport, DayQuality, QualityGap
from app.services.series import split_deltas

# Hueco nocturno: dura 1 h o más y toca la madrugada (00:00–06:00), cuando el monitor no corre.
NIGHT_END_HOUR = 6
NIGHT_MIN_SECONDS = 3600
DAY = pd.Timedelta(days=1)


def classify_gap(gap: ExcludedChange) -> QualityGap:
    start, end = pd.Timestamp(gap.start), pd.Timestamp(gap.end)
    touches_night = start.normalize() != end.normalize() or start.hour < NIGHT_END_HOUR
    night = gap.duration_seconds >= NIGHT_MIN_SECONDS and touches_night
    return QualityGap(**gap.model_dump(), kind="night" if night else "short")


def _stats(
    index: pd.DatetimeIndex,
    gaps: list[QualityGap],
    start: pd.Timestamp,
    end: pd.Timestamp,
    step: int,
) -> QualityStats:
    period = (end - start).total_seconds()
    # Cada punto representa un paso de tiempo; tope 100 % (un rango cerrado suma un punto extra).
    covered = min(len(index) * step, period)
    n_night = sum(g.kind == "night" for g in gaps)
    return QualityStats(
        start=start.to_pydatetime(),
        end=end.to_pydatetime(),
        n_points=len(index),
        coverage_pct=covered / period * 100 if period > 0 else 0.0,
        n_gaps=len(gaps),
        n_night_gaps=n_night,
        n_short_gaps=len(gaps) - n_night,
        gap_seconds=sum(g.duration_seconds - step for g in gaps),
        excluded_changes=len(gaps),  # en la serie cruda, una variación excluida por hueco
    )


def quality_report(
    s: pd.Series, start: pd.Timestamp, end: pd.Timestamp, step_seconds: int
) -> DataQualityReport:
    """Calidad de `s` en el periodo [start, end). La cobertura usa ese periodo como
    denominador, así que un tramo pedido sin datos cuenta como no cubierto. Cada hueco se
    asigna al día en que empieza. Los días del periodo sin ningún punto aparecen con 0 %."""
    _, excluded = split_deltas(s, step_seconds)
    gaps = [classify_gap(g) for g in excluded.excluded]
    days = []
    for day in pd.date_range(start.normalize(), end - pd.Timedelta(microseconds=1), freq="D"):
        lo, hi = max(day, start), min(day + DAY, end)
        day_gaps = [g for g in gaps if day <= g.start < day + DAY]
        stats = _stats(s.index[(s.index >= lo) & (s.index < hi)], day_gaps, lo, hi, step_seconds)
        days.append(DayQuality(**stats.model_dump(), date=day.date()))
    return DataQualityReport(
        step_seconds=step_seconds,
        range=_stats(s.index, gaps, start, end, step_seconds),
        days=days,
        gaps=gaps,
    )
