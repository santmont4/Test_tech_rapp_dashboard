"""Estadística descriptiva de la serie. Funciones puras: reciben pd.Series y devuelven
modelos Pydantic, para que la API y el futuro chatbot usen exactamente el mismo cálculo."""

from typing import Literal

import numpy as np
import pandas as pd

from app.errors import NoDataError
from app.schemas.analytics import Change, Comparison, Period, Summary
from app.schemas.common import finite_or_none, pct, to_datetime
from app.services.ingestion import infer_step_seconds
from app.services.quality import quality_report
from app.services.series import split_deltas

Direction = Literal["abs", "up", "down"]


def compute_summary(s: pd.Series) -> Summary:
    if s.empty:
        raise NoDataError("No hay datos en el periodo pedido.")
    deltas, quality = split_deltas(s)  # sin las variaciones que cruzan huecos
    first, last = float(s.iloc[0]), float(s.iloc[-1])
    return Summary(
        metric=str(s.name),
        start=to_datetime(s.index[0]),
        end=to_datetime(s.index[-1]),
        n_points=len(s),
        first_value=first,
        last_value=last,
        min_value=float(s.min()),
        min_at=to_datetime(s.idxmin()),  # primera vez que se alcanza
        max_value=float(s.max()),
        max_at=to_datetime(s.idxmax()),
        mean=float(s.mean()),
        median=float(s.median()),
        std=finite_or_none(float(s.std())),  # NaN con un solo punto -> None
        abs_change=last - first,
        pct_change=pct(last - first, first),
        up_intervals=int((deltas > 0).sum()),
        down_intervals=int((deltas < 0).sum()),
        flat_intervals=int((deltas == 0).sum()),
        quality=quality,
    )


def interval_changes(s: pd.Series) -> pd.DataFrame:
    """Variación entre puntos consecutivos: timestamp, value, delta, pct_delta.
    El primer punto no tiene anterior y se omite; las que cruzan un hueco, también."""
    deltas, _ = split_deltas(s)
    previous = s.shift(1).loc[deltas.index]
    return pd.DataFrame(
        {
            "timestamp": deltas.index,
            "value": s.loc[deltas.index].to_numpy(),
            "delta": deltas.to_numpy(),
            # Previo 0 -> NaN (luego null), nunca inf.
            "pct_delta": (deltas / previous.replace(0, np.nan) * 100).to_numpy(),
        }
    )


def top_changes(s: pd.Series, n: int = 10, direction: Direction = "abs") -> list[Change]:
    df = interval_changes(s)
    if direction == "up":
        df = df[df["delta"] > 0].sort_values("delta", ascending=False, kind="stable")
    elif direction == "down":
        df = df[df["delta"] < 0].sort_values("delta", ascending=True, kind="stable")
    else:
        df = df.loc[df["delta"].abs().sort_values(ascending=False, kind="stable").index]
    return [
        Change(
            timestamp=to_datetime(row.timestamp),
            value=float(row.value),
            delta=float(row.delta),
            pct_delta=finite_or_none(float(row.pct_delta)),
        )
        for row in df.head(n).itertuples()
    ]


def _period_summary(s: pd.Series, period: Period, label: str) -> Summary:
    try:
        return compute_summary(s.loc[period.start : period.end])
    except NoDataError:
        raise NoDataError(f"El periodo {label} no tiene datos.", {"period": label}) from None


# Coberturas que difieren más que esto (en puntos porcentuales) generan un aviso.
COVERAGE_WARNING_PP = 10


def compare_periods(s: pd.Series, a: Period, b: Period) -> Comparison:
    summary_a = _period_summary(s, a, "A")
    summary_b = _period_summary(s, b, "B")
    mean_diff = summary_b.mean - summary_a.mean
    step = infer_step_seconds(s)
    qa, qb = (
        quality_report(
            s.loc[p.start : p.end], pd.Timestamp(p.start), pd.Timestamp(p.end), step
        ).range
        for p in (a, b)
    )
    warnings = []
    if abs(qa.coverage_pct - qb.coverage_pct) > COVERAGE_WARNING_PP:
        warnings.append(
            f"La cobertura de datos difiere (A: {qa.coverage_pct:.0f} %, B: "
            f"{qb.coverage_pct:.0f} %): las horas sin datos pueden sesgar la comparación."
        )
    return Comparison(
        a=summary_a,
        b=summary_b,
        mean_diff=mean_diff,
        mean_pct_diff=pct(mean_diff, summary_a.mean),
        net_change_a=summary_a.abs_change,
        net_change_b=summary_b.abs_change,
        data_quality_a=qa,
        data_quality_b=qb,
        warnings=warnings,
    )
