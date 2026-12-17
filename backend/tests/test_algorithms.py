import numpy as np
import pandas as pd
import pytest

from app.errors import InvalidParameterError
from app.services.algorithms import (
    ALGORITHM_CATALOG,
    detect_anomalies,
    detect_changepoints,
    linear_trend,
    moving_average,
)
from tests.conftest import TZ, make_series


def noise(n: int, scale: float = 1.0) -> np.ndarray:
    return np.random.default_rng(7).normal(0, scale, n)


class TestCatalog:
    def test_every_algorithm_documented(self) -> None:
        ids = {a.id for a in ALGORITHM_CATALOG}
        assert ids == {"moving-average", "anomalies", "trend", "changepoints", "seasonal-anomalies"}
        for algo in ALGORITHM_CATALOG:
            assert algo.what_it_does and algo.when_to_use and algo.limitations
            for p in algo.params:
                assert p.min <= p.default <= p.max

    def test_out_of_range_parameter_rejected(self) -> None:
        with pytest.raises(InvalidParameterError):
            detect_anomalies(make_series(range(10)), sensitivity=10)


class TestMovingAverage:
    def test_window_and_leading_nulls(self) -> None:
        r = moving_average(make_series([1, 2, 3, 4, 5, 6]), window_points=3)
        assert [p.smoothed for p in r.points] == [None, None, 2, 3, 4, 5]
        assert r.params == {"window_points": 3} and r.headline


class TestAnomalies:
    def test_constant_plus_jump(self) -> None:
        values = np.full(60, 100.0)
        values[30:] = 200.0  # un solo salto
        r = detect_anomalies(make_series(values))
        assert len(r.anomalies) == 1
        a = r.anomalies[0]
        assert a.delta == 100 and a.direction == "up"
        assert r.params["scale"] == "std"  # MAD = 0 => cae a desviación estándar
        assert len(r.events) == 1 and r.events[0].net_change == 100

    def test_flat_series_returns_empty(self) -> None:
        r = detect_anomalies(make_series(np.full(20, 5.0)))
        assert r.anomalies == [] and r.events == []
        assert "No se detectaron" in r.headline

    def test_pure_noise_has_few_alarms(self) -> None:
        r = detect_anomalies(make_series(1000 + noise(300)))
        assert len(r.anomalies) <= 3

    def test_consecutive_anomalies_grouped_into_one_event(self) -> None:
        values = 1000 + np.cumsum(noise(100))
        values[50:] += 50  # dos saltos seguidos
        values[51:] += 50
        r = detect_anomalies(make_series(values))
        big = [e for e in r.events if e.n_points == 2]
        assert len(big) == 1 and big[0].net_change == pytest.approx(100, abs=10)

    def test_real_drop_at_1156_is_detected(self, real_series: pd.Series) -> None:
        r = detect_anomalies(real_series, sensitivity=3.5)
        drop = pd.Timestamp("2026-02-06T11:56:40", tz=TZ)
        hits = [a for a in r.anomalies if a.timestamp == drop]
        assert hits, "la caída de las 11:56:40 no se marcó como anomalía"
        assert hits[0].direction == "down" and hits[0].score < -3.5


class TestTrend:
    def test_perfect_ramp(self) -> None:
        r = linear_trend(make_series(np.arange(100) * 5.0), horizon_points=10)  # +5 cada 10 s
        assert r.slope_per_minute == pytest.approx(30)
        assert r.r2 == pytest.approx(1)
        assert len(r.forecast) == 10
        assert r.forecast[0].v == pytest.approx(500)
        assert r.indicative is True and "orientación" in r.warning

    def test_band_contains_prediction(self) -> None:
        r = linear_trend(make_series(np.arange(100) + noise(100)), horizon_points=5)
        assert all(p.lower < p.v < p.upper for p in r.forecast)


class TestChangepoints:
    # Lo "habitual" es la mediana del periodo, así que el régimen mayoritario es la referencia.
    def test_ramp_then_plateau_detects_deceleration(self) -> None:
        values = np.concatenate([np.arange(150) * 100.0, np.full(50, 14900.0)]) + noise(200)
        s = make_series(values)
        (only,) = detect_changepoints(s).changepoints  # un solo aviso por episodio
        assert only.direction == "deceleration"
        lag = (only.timestamp - s.index[150]) / pd.Timedelta("10s")
        assert 0 <= lag <= 5  # se detecta pocos puntos después del inicio de la meseta

    def test_plateau_then_ramp_detects_acceleration(self) -> None:
        values = np.concatenate([np.full(150, 0.0), np.arange(50) * 100.0]) + noise(200)
        s = make_series(values)
        (only,) = detect_changepoints(s).changepoints
        assert only.direction == "acceleration"
        assert 0 <= (only.timestamp - s.index[150]) / pd.Timedelta("10s") <= 5

    def test_directions_alternate_on_real_window(self, real_series: pd.Series) -> None:
        directions = [c.direction for c in detect_changepoints(real_series).changepoints]
        assert directions[0] == "acceleration" and len(directions) == 8
        assert all(a != b for a, b in zip(directions, directions[1:], strict=False))

    def test_pure_noise_has_few_alarms(self) -> None:
        r = detect_changepoints(make_series(1000 + noise(300)))
        assert len(r.changepoints) <= 2

    def test_min_gap_is_respected(self) -> None:
        values = 1000 + np.cumsum(noise(300, 5)) + np.cumsum(np.repeat([0, 40, 0, 40, 0, 40], 50))
        r = detect_changepoints(make_series(values), min_gap_points=20)
        times = [c.timestamp for c in r.changepoints]
        gaps = [(b - a) / pd.Timedelta("10s") for a, b in zip(times, times[1:], strict=False)]
        assert all(g >= 20 for g in gaps)
