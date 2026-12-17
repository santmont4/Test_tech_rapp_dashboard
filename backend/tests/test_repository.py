import pandas as pd
import pytest

from app.config import DEFAULT_DATA_PATH
from app.errors import MetricNotFoundError
from app.repositories.csv_repository import CsvRepository
from app.services.ingestion import DataValidationError
from tests.conftest import FIXTURES, METRIC, TZ


@pytest.fixture(scope="module")
def repo() -> CsvRepository:
    return CsvRepository(DEFAULT_DATA_PATH, TZ)


def test_list_metrics_and_bounds(repo: CsvRepository) -> None:
    assert repo.list_metrics() == [METRIC]
    start, end = repo.bounds(METRIC)
    assert start.isoformat() == "2026-02-06T10:59:40-05:00"
    assert end.isoformat() == "2026-02-06T12:00:00-05:00"


def test_get_series_full_and_closed_range(repo: CsvRepository) -> None:
    full = repo.get_series(METRIC, None, None)
    assert len(full) == 363 and full.name == METRIC
    assert isinstance(full.index, pd.DatetimeIndex) and str(full.index.tz) == TZ
    assert full.index.is_monotonic_increasing

    start = pd.Timestamp("2026-02-06T11:00:00", tz=TZ)
    end = pd.Timestamp("2026-02-06T11:01:00", tz=TZ)
    part = repo.get_series(METRIC, start, end)
    assert part.index[0] == start and part.index[-1] == end  # rango cerrado
    assert len(part) == 7


def test_unknown_metric(repo: CsvRepository) -> None:
    with pytest.raises(MetricNotFoundError):
        repo.get_series("nope", None, None)


def test_two_metrics_fixture() -> None:
    repo = CsvRepository(FIXTURES / "two_metrics.csv", TZ)
    assert repo.list_metrics() == ["stores_a", "stores_b"]
    assert repo.get_series("stores_b", None, None).tolist() == [5, 6, 7]


def test_invalid_file_fails_on_construction() -> None:
    with pytest.raises(DataValidationError):
        CsvRepository(FIXTURES / "negative_value.csv", TZ)
