import numpy as np
import pandas as pd
import pytest

from app.services.series import detect_gaps, downsample, lttb, resample_series
from tests.conftest import make_series


class TestLttb:
    @pytest.fixture
    def xy(self) -> tuple[np.ndarray, np.ndarray]:
        rng = np.random.default_rng(0)
        x = np.arange(1000, dtype=float)
        return x, np.cumsum(rng.normal(size=1000))

    @pytest.mark.parametrize("threshold", [3, 10, 100, 999])
    def test_keeps_ends_exact_count_and_subset(
        self, xy: tuple[np.ndarray, np.ndarray], threshold: int
    ) -> None:
        x, y = xy
        idx = lttb(x, y, threshold)
        assert len(idx) == threshold
        assert idx[0] == 0 and idx[-1] == len(x) - 1
        assert np.all(np.diff(idx) > 0)  # ordenados y sin repetir => subconjunto
        assert set(idx) <= set(range(len(x)))

    def test_keeps_the_spike(self) -> None:
        y = np.zeros(500)
        y[250] = 100
        assert 250 in lttb(np.arange(500, dtype=float), y, 20)

    def test_threshold_not_smaller_returns_all(self, xy: tuple[np.ndarray, np.ndarray]) -> None:
        x, y = xy
        assert len(lttb(x, y, 5000)) == 1000

    def test_threshold_too_small(self, xy: tuple[np.ndarray, np.ndarray]) -> None:
        with pytest.raises(ValueError):
            lttb(*xy, 2)


class TestDownsample:
    def test_short_series_untouched(self) -> None:
        s = make_series(range(50))
        assert downsample(s, 100) is s

    def test_long_series_reduced_with_real_points(self) -> None:
        s = make_series(np.sin(np.arange(1000) / 20))
        out = downsample(s, 100)
        assert len(out) == 100
        assert out.index[0] == s.index[0] and out.index[-1] == s.index[-1]
        assert (s.loc[out.index] == out).all()


class TestResample:
    def test_last_matches_last_real_value_of_each_bin(self, real_series: pd.Series) -> None:
        out = resample_series(real_series, "1min")
        for label, value in out.items():
            in_bin = real_series[
                (real_series.index >= label) & (real_series.index < label + pd.Timedelta("1min"))
            ]
            assert value == in_bin.iloc[-1]
        # 10:59:00 .. 12:00:00 => 62 intervalos de un minuto.
        assert len(out) == 62
        assert out.iloc[-1] == 3487039

    def test_10s_is_identity_on_real_data(self, real_series: pd.Series) -> None:
        pd.testing.assert_series_equal(
            resample_series(real_series, "10s"), real_series, check_freq=False
        )

    @pytest.mark.parametrize(("agg", "expected"), [("mean", 2.5), ("min", 1), ("max", 4)])
    def test_other_aggregations(self, agg: str, expected: float) -> None:
        s = make_series([1, 2, 3, 4])  # 4 puntos de 10 s, todos en el mismo minuto
        assert resample_series(s, "1min", agg).iloc[0] == expected  # type: ignore[arg-type]

    def test_empty_bins_are_dropped_not_filled(self) -> None:
        s = make_series([1, 2])
        s.index = s.index[:1].append(s.index[:1] + pd.Timedelta("10min"))
        out = resample_series(s, "1min")
        assert out.tolist() == [1, 2]


class TestDetectGaps:
    def test_reports_jumps_bigger_than_1_5_steps(self) -> None:
        s = make_series(range(6))
        s = s.drop(s.index[[2, 3]])  # faltan 2 puntos => salto de 30 s
        (gap,) = detect_gaps(s)
        assert gap.start == s.index[1] and gap.end == s.index[2]
        assert gap.duration_seconds == 30

    def test_small_jitter_is_not_a_gap(self) -> None:
        s = make_series(range(3))
        s.index = s.index[:2].append(s.index[2:] + pd.Timedelta("4s"))  # 14 s < 15 s
        assert detect_gaps(s, step_seconds=10) == []

    def test_short_series(self) -> None:
        assert detect_gaps(make_series([1])) == []
