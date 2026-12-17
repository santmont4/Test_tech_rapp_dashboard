import json

import pandas as pd
import pytest

from app.errors import NoDataError
from app.schemas.analytics import Period
from app.services.analytics import compare_periods, compute_summary, interval_changes, top_changes
from tests.conftest import TZ, make_series


def at(hms: str) -> pd.Timestamp:
    return pd.Timestamp(f"2026-02-06T{hms}", tz=TZ)


class TestSummaryOnRealData:
    def test_reference_values(self, real_series: pd.Series) -> None:
        s = compute_summary(real_series)
        assert s.n_points == 363
        assert s.start.isoformat() == "2026-02-06T10:59:40-05:00"
        assert s.end.isoformat() == "2026-02-06T12:00:00-05:00"
        assert s.first_value == 2749152 and s.last_value == 3487039
        assert s.abs_change == 737887
        assert s.pct_change == pytest.approx(26.84, abs=0.01)
        assert s.max_value == 3496699 and s.max_at == at("11:56:30")
        assert s.min_value == 2749152 and s.min_at == at("10:59:40")
        assert s.mean == pytest.approx(3271103.01, abs=0.5)
        assert s.down_intervals == 81
        assert s.up_intervals + s.down_intervals + s.flat_intervals == 362

    def test_is_json_serializable_with_offset(self, real_series: pd.Series) -> None:
        payload = json.loads(compute_summary(real_series).model_dump_json())
        assert payload["start"] == "2026-02-06T10:59:40-05:00"


class TestChangesOnRealData:
    def test_biggest_rise_and_drop(self, real_series: pd.Series) -> None:
        up = top_changes(real_series, n=1, direction="up")[0]
        assert up.delta == 14647 and up.timestamp == at("11:01:40")
        down = top_changes(real_series, n=1, direction="down")[0]
        assert down.delta == -10604 and down.timestamp == at("11:56:40")

    def test_abs_orders_by_magnitude(self, real_series: pd.Series) -> None:
        items = top_changes(real_series, n=5)
        assert len(items) == 5
        magnitudes = [abs(c.delta) for c in items]
        assert magnitudes == sorted(magnitudes, reverse=True)


class TestEdgeCases:
    def test_single_point(self) -> None:
        s = compute_summary(make_series([5]))
        assert s.std is None and s.abs_change == 0 and s.up_intervals == 0

    def test_zero_denominator_gives_none(self) -> None:
        s = make_series([0, 10, 10])
        assert compute_summary(s).pct_change is None
        assert top_changes(s, n=1)[0].pct_delta is None

    def test_empty_raises(self) -> None:
        with pytest.raises(NoDataError):
            compute_summary(make_series([]))

    def test_interval_changes_columns(self) -> None:
        df = interval_changes(make_series([10, 12, 9]))
        assert list(df.columns) == ["timestamp", "value", "delta", "pct_delta"]
        assert df["delta"].tolist() == [2, -3]
        assert df["pct_delta"].iloc[0] == pytest.approx(20)

    def test_up_and_down_filter_direction(self) -> None:
        s = make_series([10, 12, 9, 9])
        assert [c.delta for c in top_changes(s, direction="up")] == [2]
        assert [c.delta for c in top_changes(s, direction="down")] == [-3]


class TestCompare:
    def test_compare_two_halves(self) -> None:
        s = make_series([10, 10, 20, 30])
        a = Period(start=s.index[0], end=s.index[1])
        b = Period(start=s.index[2], end=s.index[3])
        c = compare_periods(s, a, b)
        assert c.a.mean == 10 and c.b.mean == 25
        assert c.mean_diff == 15 and c.mean_pct_diff == pytest.approx(150)
        assert c.net_change_a == 0 and c.net_change_b == 10

    def test_empty_period_raises(self) -> None:
        s = make_series([1, 2, 3])
        late = s.index[-1] + pd.Timedelta("1h")
        with pytest.raises(NoDataError):
            compare_periods(
                s, Period(start=s.index[0], end=s.index[1]), Period(start=late, end=late)
            )
