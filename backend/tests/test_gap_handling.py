"""Variaciones que cruzan un hueco: se excluyen de los cálculos y se reportan en `quality`."""

import numpy as np
import pandas as pd
import pytest

from app.services.algorithms import detect_anomalies, detect_changepoints
from app.services.analytics import compute_summary, top_changes
from app.services.series import coarsen, last_full_day, split_deltas
from tests.conftest import TZ, make_series


def with_gap(values_before: list[float], values_after: list[float], gap_s: int = 3600) -> pd.Series:
    """Dos tramos con paso de 10 s separados por un hueco de `gap_s` segundos."""
    a = make_series(values_before)
    b = make_series(values_after)
    b.index = b.index + (a.index[-1] - b.index[0]) + pd.Timedelta(seconds=gap_s)
    return pd.concat([a, b]).rename("m")


class TestSplitDeltas:
    def test_excludes_and_reports_the_change_across_the_gap(self) -> None:
        s = with_gap([10, 11, 12], [500, 501])
        deltas, quality = split_deltas(s)
        assert deltas.tolist() == [1, 1, 1]  # 488 cruza el hueco
        assert quality.excluded_intervals == 1
        (excluded,) = quality.excluded
        assert excluded.delta == 488 and excluded.duration_seconds == 3600
        assert excluded.start == s.index[2] and excluded.end == s.index[3]

    def test_no_gaps(self) -> None:
        deltas, quality = split_deltas(make_series([1, 2, 4]))
        assert deltas.tolist() == [1, 2] and quality.excluded_intervals == 0


class TestAnalyticsIgnoreGaps:
    def test_summary_counts_only_valid_intervals(self) -> None:
        s = with_gap([10, 11, 12], [5, 6])  # la caída 12 -> 5 cruza el hueco
        summary = compute_summary(s)
        assert summary.down_intervals == 0 and summary.up_intervals == 3
        assert summary.quality.excluded_intervals == 1
        assert summary.abs_change == -4  # el cambio neto del periodo (10 -> 6) sí se mantiene

    def test_top_changes_skip_the_gap(self) -> None:
        s = with_gap([10, 11, 12], [500, 502])
        assert [c.delta for c in top_changes(s, n=5)] == [2, 1, 1]


class TestAlgorithmsIgnoreGaps:
    def test_jump_across_gap_is_not_an_anomaly(self) -> None:
        noise = np.random.default_rng(1).normal(0, 1, 100)
        s = with_gap(list(1000 + noise[:50]), list(5000 + noise[50:]))
        r = detect_anomalies(s)
        assert all(a.timestamp != s.index[50] for a in r.anomalies)
        assert r.quality is not None and r.quality.excluded_intervals == 1

    def test_anomaly_events_do_not_merge_across_gap(self) -> None:
        noise = np.random.default_rng(2).normal(0, 1, 60)
        before = [*noise[:30], noise[30] + 100]  # salto justo antes del hueco
        after = [noise[31] + 400, *(noise[32:] + 700)]  # y otro justo después del hueco
        s = with_gap(before, after)
        r = detect_anomalies(s)
        assert [a.timestamp for a in r.anomalies] == [s.index[30], s.index[32]]
        assert len(r.events) == 2  # sin el corte por hueco serían 1 evento de 3 puntos

    def test_cusum_restarts_after_a_gap(self) -> None:
        # Dos subidas de 1,2 a cada lado del hueco: cada tramo solo no alcanza el umbral.
        calm = [1.0, -1.0, 0.0, 0.5, -0.5] * 8
        bump = 1.2
        contiguous = np.cumsum([100.0, *calm, bump, bump, bump, bump, *calm])
        assert len(detect_changepoints(make_series(contiguous)).changepoints) == 1  # control
        before = np.cumsum([100.0, *calm, bump, bump])
        after = np.cumsum([500.0, bump, bump, *calm])
        r = detect_changepoints(with_gap(list(before), list(after)))
        assert r.changepoints == []  # sin reiniciar en el hueco, sumaría las cuatro y avisaría
        assert r.quality is not None and r.quality.excluded_intervals == 1


class TestDefaultRangeAndCoarsening:
    def test_last_full_day(self) -> None:
        s = make_series(range(3))
        s.index = pd.DatetimeIndex(
            [
                pd.Timestamp(t, tz=TZ)
                for t in ["2026-02-09 08:00", "2026-02-10 12:00", "2026-02-11 15:00"]
            ]
        )
        start, end = last_full_day(s.index[0], s.index[-1], step_seconds=10)  # type: ignore[misc]
        assert start == pd.Timestamp("2026-02-10 00:00", tz=TZ)
        assert end < pd.Timestamp("2026-02-11 00:00", tz=TZ) and end > pd.Timestamp(
            "2026-02-10 23:59:59", tz=TZ
        )

    def test_day_ending_exactly_at_midnight_counts_as_full(self) -> None:
        start = pd.Timestamp("2026-02-09 00:00", tz=TZ)
        end = pd.Timestamp("2026-02-10 23:59:50", tz=TZ)
        day = last_full_day(start, end, step_seconds=10)
        assert day is not None and day[0] == pd.Timestamp("2026-02-10 00:00", tz=TZ)

    def test_no_full_day_returns_none(self) -> None:
        start = pd.Timestamp("2026-02-06 10:59:40", tz=TZ)
        end = pd.Timestamp("2026-02-06 12:00:00", tz=TZ)
        assert last_full_day(start, end, step_seconds=10) is None

    @pytest.mark.parametrize(
        ("n_points", "requested", "expected"),
        [
            (500, "10s", "10s"),
            (5000, "10s", "1min"),
            (20000, "1min", "5min"),
            (70000, "10s", "15min"),
            (150000, "10s", "30min"),
            (300000, "10s", "1h"),
        ],
    )
    def test_coarsen_picks_first_granularity_under_limit(
        self, n_points: int, requested: str, expected: str
    ) -> None:
        out, used = coarsen(make_series(np.arange(n_points, dtype=float)), requested, 1000)  # type: ignore[arg-type]
        assert used == expected and len(out) <= 1000
