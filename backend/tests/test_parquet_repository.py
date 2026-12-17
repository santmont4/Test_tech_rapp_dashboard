"""Integración sobre el Parquet versionado en data/ (generado por scripts/build_dataset.py)."""

import json

import pandas as pd
import pytest

from app.config import DEFAULT_DATA_PATH
from app.repositories.parquet_repository import ParquetRepository
from tests.conftest import METRIC, TZ

MANIFEST = DEFAULT_DATA_PATH.with_name("availability.manifest.json")


@pytest.fixture(scope="module")
def repo() -> ParquetRepository:
    return ParquetRepository(DEFAULT_DATA_PATH, TZ)


def test_default_data_path_is_the_parquet() -> None:
    assert DEFAULT_DATA_PATH.name == "availability.parquet" and DEFAULT_DATA_PATH.exists()


def test_timestamps_unique_sorted_and_in_bogota(repo: ParquetRepository) -> None:
    s = repo.get_series(METRIC, None, None)
    assert s.index.is_unique and s.index.is_monotonic_increasing
    assert str(s.index.tz) == TZ


def test_matches_manifest(repo: ParquetRepository) -> None:
    manifest = json.loads(MANIFEST.read_text("utf-8"))
    info = manifest["metrics"][METRIC]
    s = repo.get_series(METRIC, None, None)
    assert len(s) == info["n_points"] == manifest["rows_final"]
    start, end = repo.bounds(METRIC)
    assert start.isoformat() == info["start"] and end.isoformat() == info["end"]


def test_contains_the_reference_window(repo: ParquetRepository, real_series: pd.Series) -> None:
    # La ventana original de 1 h debe estar intacta dentro del dataset completo.
    window = repo.get_series(METRIC, real_series.index[0], real_series.index[-1])
    assert window.tolist() == real_series.tolist()
