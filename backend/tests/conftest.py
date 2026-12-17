from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from app.config import DEFAULT_DATA_PATH

TZ = "America/Bogota"
FIXTURES = Path(__file__).parent / "fixtures"
METRIC = "synthetic_monitoring_visible_stores"


def make_series(values: list[float] | np.ndarray, step_s: int = 10, name: str = "m") -> pd.Series:
    """Serie sintética tz-aware con paso fijo, para tests de servicios."""
    index = pd.date_range("2026-02-06 10:00:00", periods=len(values), freq=f"{step_s}s", tz=TZ)
    return pd.Series(np.asarray(values, dtype="float64"), index=index, name=name)


@pytest.fixture(scope="session")
def real_series() -> pd.Series:
    from app.repositories.csv_repository import CsvRepository

    return CsvRepository(DEFAULT_DATA_PATH, TZ).get_series(METRIC, None, None)
