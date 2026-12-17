"""Análisis multi-día: curva diaria, anomalías contra el mismo horario, calidad y comparativas."""

from datetime import date

import numpy as np
import pandas as pd
import pytest

from app.errors import InvalidParameterError, InvalidRangeError
from app.schemas.analytics import Period
from app.services.algorithms import seasonal_anomalies
from app.services.analytics import compare_periods
from app.services.multiday import compare_days, daily_profiles
from app.services.quality import quality_report
from tests.conftest import TZ

STEP = 300  # 5 min: días completos con pocos puntos (288 por día)


def days_series(n_days: int, noise: float = 0.0, seed: int = 0) -> pd.Series:
    """`n_days` días desde el 2026-02-02 con una forma diaria fija (sube hasta las 15 h y baja)."""
    index = pd.date_range("2026-02-02", periods=n_days * 288, freq=f"{STEP}s", tz=TZ)
    hours = (index - index.normalize()).total_seconds().to_numpy() / 3600
    shape = 1000 + 500 * np.sin(np.pi * hours / 24)
    rng = np.random.default_rng(seed)
    return pd.Series(shape + rng.normal(0, noise, len(index)), index=index, name="m")


def drop(s: pd.Series, start: str, end: str) -> pd.Series:
    """Quita los puntos de [start, end): simula un hueco."""
    lo, hi = pd.Timestamp(start, tz=TZ), pd.Timestamp(end, tz=TZ)
    return s[(s.index < lo) | (s.index >= hi)]


class TestDailyProfiles:
    def test_days_are_aligned_by_time_of_day(self) -> None:
        r = daily_profiles(days_series(3), "5min", STEP)
        assert [d.date for d in r.days] == [date(2026, 2, 2), date(2026, 2, 3), date(2026, 2, 4)]
        first, second = r.days[0].points, r.days[1].points
        assert first[0].second_of_day == 0 and first[-1].second_of_day == 86100
        assert [p.second_of_day for p in first] == [p.second_of_day for p in second]
        assert first[180].v == pytest.approx(second[180].v)  # misma forma, mismo horario

    def test_granularity_rises_to_respect_the_cap(self) -> None:
        r = daily_profiles(days_series(3), "5min", STEP, max_points=400)
        assert r.granularity == "15min"  # 864 a 5 min, 432 a 10 min, 288 a 15 min
        assert r.n_points == sum(len(d.points) for d in r.days) <= 400

    def test_gaps_are_marked_on_their_day_and_never_filled(self) -> None:
        s = drop(days_series(2), "2026-02-03 00:10", "2026-02-03 06:00")
        r = daily_profiles(s, "5min", STEP)
        assert r.days[0].gaps == []
        (gap,) = r.days[1].gaps
        assert gap.start == pd.Timestamp("2026-02-03 00:05", tz=TZ)
        assert gap.end == pd.Timestamp("2026-02-03 06:00", tz=TZ)
        assert len(r.days[1].points) == 288 - 70  # sin nulls ni puntos inventados


class TestSeasonalAnomalies:
    def test_flags_a_drop_that_is_unusual_for_its_hour(self) -> None:
        s = days_series(6, noise=5, seed=1)
        target = s.loc["2026-02-07"].copy()
        target.loc["2026-02-07 15:00":"2026-02-07 15:55"] -= 400  # caída de 1 h a las 15 h
        reference = pd.concat([s.loc[:"2026-02-06"], target])
        r = seasonal_anomalies(target, reference, "5min")
        flagged = {a.timestamp for a in r.anomalies}
        assert flagged == set(target.loc["2026-02-07 15:00":"2026-02-07 15:55"].index)
        assert all(a.direction == "down" for a in r.anomalies)
        assert r.reference_days == 5 and r.warning is None
        assert r.params["reference_days"] == 5
        point = r.points[180]  # 15:00
        assert point.lower is not None and point.v < point.lower
        assert point.expected == pytest.approx(1000 + 500 * np.sin(np.pi * 15 / 24), rel=0.01)

    def test_the_target_day_is_not_its_own_reference(self) -> None:
        s = days_series(4, noise=5, seed=2)
        r = seasonal_anomalies(s.loc["2026-02-05"], s, "5min")
        assert r.reference_days == 3
        assert {p.n_reference_days for p in r.points} == {3}

    def test_warns_when_there_are_few_reference_days(self) -> None:
        s = days_series(3, noise=5, seed=3)
        r = seasonal_anomalies(s.loc["2026-02-04"], s, "5min")
        assert r.reference_days == 2
        assert r.warning is not None and "2 días" in r.warning
        assert r.unscored_points == 288  # con menos de 3 días por franja no se puntúa
        assert r.anomalies == [] and all(p.score is None for p in r.points)

    def test_slots_without_references_are_not_scored(self) -> None:
        s = days_series(5, noise=5, seed=4)
        # Los días de referencia no tienen datos de madrugada: esas franjas quedan sin puntaje.
        reference = pd.concat(
            [drop(s.loc[d], f"{d} 00:00", f"{d} 06:00") for d in ["2026-02-02", "2026-02-03"]]
            + [drop(s.loc[d], f"{d} 00:00", f"{d} 06:00") for d in ["2026-02-04", "2026-02-05"]]
            + [s.loc["2026-02-06"]]
        )
        r = seasonal_anomalies(s.loc["2026-02-06"], reference, "5min")
        assert r.unscored_points == 72  # 6 h × 12 puntos por hora
        assert r.points[0].score is None and r.points[0].n_reference_days == 0
        assert r.points[100].score is not None

    def test_sensitivity_is_validated_against_the_catalog(self) -> None:
        s = days_series(4)
        with pytest.raises(InvalidParameterError):
            seasonal_anomalies(s.loc["2026-02-05"], s, "5min", sensitivity=0.5)


class TestQualityReport:
    def test_classifies_night_and_short_gaps_and_measures_coverage(self) -> None:
        s = drop(days_series(2), "2026-02-03 00:10", "2026-02-03 06:00")  # nocturno: 70 puntos
        s = drop(s, "2026-02-03 12:00", "2026-02-03 12:20")  # corto: 4 puntos
        start, end = pd.Timestamp("2026-02-02", tz=TZ), pd.Timestamp("2026-02-04", tz=TZ)
        r = quality_report(s, start, end, STEP)
        assert [g.kind for g in r.gaps] == ["night", "short"]
        assert r.range.n_gaps == r.range.excluded_changes == 2
        assert (r.range.n_night_gaps, r.range.n_short_gaps) == (1, 1)
        assert r.range.gap_seconds == (70 + 4) * STEP
        day1, day2 = r.days
        assert day1.coverage_pct == 100 and day1.n_gaps == 0
        assert day2.coverage_pct == pytest.approx((288 - 74) / 288 * 100)
        assert r.range.coverage_pct == pytest.approx((576 - 74) / 576 * 100)

    def test_days_without_data_in_the_range_have_zero_coverage(self) -> None:
        s = drop(days_series(3), "2026-02-03 00:00", "2026-02-04 00:00")
        start, end = pd.Timestamp("2026-02-02", tz=TZ), pd.Timestamp("2026-02-05", tz=TZ)
        r = quality_report(s, start, end, STEP)
        assert [d.coverage_pct for d in r.days] == [100, 0, 100]
        assert r.days[1].n_points == 0
        (gap,) = r.gaps  # el día vacío es un solo hueco largo: más de 1 h y cruza la madrugada
        assert gap.kind == "night" and r.days[0].n_gaps == 1

    def test_partial_period_only_counts_its_own_time(self) -> None:
        s = days_series(1)
        start = pd.Timestamp("2026-02-02 12:00", tz=TZ)
        end = pd.Timestamp("2026-02-02 13:00", tz=TZ)
        r = quality_report(s.loc[start : end - pd.Timedelta(seconds=1)], start, end, STEP)
        assert r.range.n_points == 12 and r.range.coverage_pct == 100


class TestComparisons:
    def test_period_comparison_reports_data_quality(self) -> None:
        s = drop(days_series(2), "2026-02-03 00:10", "2026-02-03 06:00")
        day = pd.Timedelta(days=1) - pd.Timedelta(microseconds=1)
        a = Period(
            start=pd.Timestamp("2026-02-02", tz=TZ), end=pd.Timestamp("2026-02-02", tz=TZ) + day
        )
        b = Period(
            start=pd.Timestamp("2026-02-03", tz=TZ), end=pd.Timestamp("2026-02-03", tz=TZ) + day
        )
        r = compare_periods(s, a, b)
        assert r.data_quality_a.coverage_pct == 100
        assert r.data_quality_b.n_night_gaps == 1
        assert any("cobertura" in w for w in r.warnings)

    def test_day_comparison_aligns_common_hours_only(self) -> None:
        s = days_series(2)
        s.loc["2026-02-03"] = s.loc["2026-02-03"] * 1.1  # B es un 10 % mayor a toda hora
        s = drop(s, "2026-02-03 00:00", "2026-02-03 06:00")  # y no tiene madrugada
        r = compare_days(s, date(2026, 2, 2), date(2026, 2, 3), "5min")
        assert (r.aligned.n_slots_a, r.aligned.n_slots_b, r.aligned.n_common_slots) == (
            288,
            216,
            216,
        )
        assert r.aligned.mean_pct_diff == pytest.approx(10)
        # Sin alinear, la madrugada (baja) de A sesga la comparación de medias.
        assert r.comparison.mean_pct_diff is not None and r.comparison.mean_pct_diff > 12
        assert r.aligned.biggest_diff is not None and r.aligned.biggest_diff.second_of_day == 43200
        assert any("horas" in w for w in r.comparison.warnings)

    def test_same_day_is_rejected(self) -> None:
        with pytest.raises(InvalidRangeError):
            compare_days(days_series(1), date(2026, 2, 2), date(2026, 2, 2), "5min")
