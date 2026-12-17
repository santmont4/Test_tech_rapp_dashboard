import logging

import pandas as pd
import pytest

from app.config import DEFAULT_DATA_PATH
from app.services.ingestion import (
    DataValidationError,
    infer_step_seconds,
    load_wide_csv,
    parse_header_timestamp,
    validate_long,
)
from tests.conftest import FIXTURES, METRIC, TZ


def ts(text: str) -> pd.Timestamp:
    return pd.Timestamp(text).tz_convert(TZ)


class TestParseHeaderTimestamp:
    def test_parses_real_header(self) -> None:
        header = "Fri Feb 06 2026 10:59:40 GMT-0500 (hora estándar de Colombia)"
        assert parse_header_timestamp(header, TZ) == ts("2026-02-06T10:59:40-05:00")

    def test_applies_header_offset_then_converts(self) -> None:
        # 15:59:40 en UTC son las 10:59:40 en Bogotá.
        result = parse_header_timestamp("Fri Feb 06 2026 15:59:40 GMT+0000", TZ)
        assert result == ts("2026-02-06T10:59:40-05:00")
        assert str(result.tz) == TZ

    @pytest.mark.parametrize(
        "header",
        [
            "Plot name",
            "metric (sf_metric)",
            "Fri Xyz 06 2026 10:59:50 GMT-0500",  # mes inexistente
            "Fri Feb 31 2026 10:59:50 GMT-0500",  # fecha imposible
            "Fri Feb 06 2026 10:59 GMT-0500",  # sin segundos
        ],
    )
    def test_returns_none_for_non_dates(self, header: str) -> None:
        assert parse_header_timestamp(header, TZ) is None


class TestLoadWideCsv:
    def test_real_file_to_long_format(self) -> None:
        df = load_wide_csv(DEFAULT_DATA_PATH, TZ)
        assert list(df.columns) == ["timestamp", "metric", "value"]
        assert len(df) == 363
        assert df["metric"].unique().tolist() == [METRIC]
        assert df["value"].dtype == "float64"
        assert df["timestamp"].iloc[0] == ts("2026-02-06T10:59:40-05:00")
        assert df["timestamp"].iloc[-1] == ts("2026-02-06T12:00:00-05:00")
        assert df["value"].iloc[0] == 2749152
        assert df["value"].iloc[-1] == 3487039

    def test_two_metrics(self) -> None:
        df = load_wide_csv(FIXTURES / "two_metrics.csv", TZ)
        assert df["metric"].tolist() == ["stores_a"] * 3 + ["stores_b"] * 3
        assert df["value"].tolist() == [100, 110, 105, 5, 6, 7]

    def test_unordered_columns_are_sorted(self) -> None:
        df = load_wide_csv(FIXTURES / "unordered_columns.csv", TZ)
        assert df["timestamp"].is_monotonic_increasing
        assert df["value"].tolist() == [100, 200, 300]

    def test_malformed_header_column_is_ignored(self, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.WARNING):
            df = load_wide_csv(FIXTURES / "malformed_header.csv", TZ)
        assert df["value"].tolist() == [100, 105]
        assert "Fri Xyz 06 2026" in caplog.text

    def test_empty_and_non_numeric_cells_are_dropped(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING):
            df = load_wide_csv(FIXTURES / "bad_values.csv", TZ)
        assert df["value"].tolist() == [100]
        assert "2" in caplog.text and "descart" in caplog.text

    def test_no_time_columns_raises(self) -> None:
        with pytest.raises(DataValidationError, match="columna de tiempo"):
            load_wide_csv(FIXTURES / "no_time_columns.csv", TZ)


class TestValidateLong:
    def test_real_file_is_valid(self) -> None:
        validate_long(load_wide_csv(DEFAULT_DATA_PATH, TZ))

    def test_duplicate_timestamps(self) -> None:
        df = load_wide_csv(FIXTURES / "duplicate_timestamps.csv", TZ)
        with pytest.raises(DataValidationError, match="duplicad"):
            validate_long(df)

    def test_negative_value(self) -> None:
        df = load_wide_csv(FIXTURES / "negative_value.csv", TZ)
        with pytest.raises(DataValidationError, match="negativ"):
            validate_long(df)

    def test_empty_after_cleaning(self) -> None:
        df = load_wide_csv(FIXTURES / "all_empty.csv", TZ)
        with pytest.raises(DataValidationError, match="vacío"):
            validate_long(df)


def test_infer_step_seconds() -> None:
    df = load_wide_csv(DEFAULT_DATA_PATH, TZ)
    assert infer_step_seconds(df.set_index("timestamp")["value"]) == 10
