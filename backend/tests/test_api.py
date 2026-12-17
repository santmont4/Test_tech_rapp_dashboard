from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.repositories.csv_repository import CsvRepository
from app.routers.deps import get_repository
from tests.conftest import FIXTURES, METRIC, REFERENCE_CSV, TZ

API = "/api/v1"
START, END = "2026-02-06T10:59:40-05:00", "2026-02-06T12:00:00-05:00"


def client_for(path: Path) -> Iterator[TestClient]:
    """App con el repositorio sustituido por un CSV concreto (inyección por Depends)."""
    app = create_app()
    repo = CsvRepository(path, TZ)
    app.dependency_overrides[get_repository] = lambda: repo
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    # Los valores de referencia salen de la ventana original de 1 h, no del dataset completo.
    yield from client_for(REFERENCE_CSV)


@pytest.fixture
def two_metrics_client() -> Iterator[TestClient]:
    yield from client_for(FIXTURES / "two_metrics.csv")


def assert_error(response: Any, status: int, code: str) -> dict[str, Any]:
    assert response.status_code == status, response.text
    error = response.json()["error"]
    assert error["code"] == code and error["message"]
    assert isinstance(error["details"], dict)
    return error


class TestMeta:
    def test_health(self, client: TestClient) -> None:
        body = client.get("/health").json()
        assert body == {
            "status": "ok",
            "data_loaded": True,
            "metrics": [METRIC],
            "n_points": 363,
            "version": "0.1.0",
        }

    def test_metrics(self, client: TestClient) -> None:
        (m,) = client.get(f"{API}/metrics").json()["metrics"]
        assert m == {
            "name": METRIC,
            "start": START,
            "end": END,
            "n_points": 363,
            "step_seconds": 10,
            "n_gaps": 0,
        }

    def test_docs_available(self, client: TestClient) -> None:
        assert client.get("/docs").status_code == 200


class TestSeries:
    def test_full_range_default(self, client: TestClient) -> None:
        body = client.get(f"{API}/series").json()
        assert body["metric"] == METRIC and body["granularity"] == "10s"
        assert body["from"] == START and body["to"] == END
        assert body["n_original"] == 363 and body["n_returned"] == 363
        assert body["downsampled"] is False
        assert body["points"][0] == {"t": START, "v": 2749152}

    def test_granularity_1min(self, client: TestClient) -> None:
        body = client.get(f"{API}/series", params={"granularity": "1min"}).json()
        assert body["n_original"] == 62
        assert body["points"][-1] == {"t": END, "v": 3487039}

    def test_downsampled(self, client: TestClient) -> None:
        body = client.get(f"{API}/series", params={"max_points": 50}).json()
        assert body["downsampled"] is True and body["n_returned"] == 50
        assert body["points"][0]["t"] == START and body["points"][-1]["t"] == END

    def test_naive_dates_use_bogota_and_offsets_are_converted(self, client: TestClient) -> None:
        naive = client.get(
            f"{API}/series", params={"from": "2026-02-06T11:00:00", "to": "2026-02-06T11:01:00"}
        )
        utc = client.get(
            f"{API}/series", params={"from": "2026-02-06T16:00:00Z", "to": "2026-02-06T16:01:00Z"}
        )
        assert naive.json()["points"] == utc.json()["points"]
        assert naive.json()["from"] == "2026-02-06T11:00:00-05:00"
        assert naive.json()["n_original"] == 7

    def test_partial_range_is_clipped(self, client: TestClient) -> None:
        body = client.get(
            f"{API}/series", params={"from": "2026-02-06T08:00:00", "to": "2026-02-06T11:00:00"}
        ).json()
        assert body["from"] == START and body["to"] == "2026-02-06T11:00:00-05:00"

    def test_deltas(self, client: TestClient) -> None:
        body = client.get(f"{API}/deltas").json()
        assert body["n_original"] == 362
        assert min(p["v"] for p in body["points"]) == -10604


class TestAnalytics:
    def test_summary(self, client: TestClient) -> None:
        body = client.get(f"{API}/summary").json()
        assert body["n_points"] == 363 and body["abs_change"] == 737887
        assert body["max_at"] == "2026-02-06T11:56:30-05:00"
        assert body["pct_change"] == pytest.approx(26.84, abs=0.01)

    def test_changes_down(self, client: TestClient) -> None:
        body = client.get(f"{API}/changes", params={"top": 1, "direction": "down"}).json()
        assert body["granularity"] == "10s"
        assert body["items"][0]["delta"] == -10604
        assert body["items"][0]["timestamp"] == "2026-02-06T11:56:40-05:00"

    def test_compare(self, client: TestClient) -> None:
        payload = {
            "a": {"from": "2026-02-06T11:00:00", "to": "2026-02-06T11:29:50"},
            "b": {"from": "2026-02-06T11:30:00", "to": "2026-02-06T12:00:00"},
        }
        body = client.post(f"{API}/compare", json=payload).json()
        assert body["a"]["n_points"] == 180 and body["b"]["n_points"] == 181
        assert body["mean_diff"] == pytest.approx(body["b"]["mean"] - body["a"]["mean"])
        assert body["data_quality_a"]["coverage_pct"] == 100 and body["warnings"] == []


class TestAnalysis:
    def test_catalog(self, client: TestClient) -> None:
        ids = [a["id"] for a in client.get(f"{API}/analysis/catalog").json()]
        assert ids == [
            "moving-average",
            "anomalies",
            "trend",
            "changepoints",
            "seasonal-anomalies",
        ]

    def test_anomalies_include_real_drop(self, client: TestClient) -> None:
        body = client.post(f"{API}/analysis/anomalies", json={"sensitivity": 3.5}).json()
        assert body["algorithm"] == "anomalies" and body["headline"]
        times = [a["timestamp"] for a in body["anomalies"]]
        assert "2026-02-06T11:56:40-05:00" in times

    @pytest.mark.parametrize(
        ("path", "payload", "field"),
        [
            ("moving-average", {"window_points": 6, "granularity": "1min"}, "points"),
            ("trend", {"horizon_points": 5}, "forecast"),
            ("changepoints", {}, "changepoints"),
        ],
    )
    def test_other_algorithms(
        self, client: TestClient, path: str, payload: dict[str, Any], field: str
    ) -> None:
        r = client.post(f"{API}/analysis/{path}", json=payload)
        assert r.status_code == 200, r.text
        assert field in r.json() and r.json()["headline"]

    def test_trend_has_warning(self, client: TestClient) -> None:
        body = client.post(f"{API}/analysis/trend", json={}).json()
        assert body["indicative"] is True and "orientación" in body["warning"]


class TestErrors:
    def test_from_after_to(self, client: TestClient) -> None:
        r = client.get(
            f"{API}/summary", params={"from": "2026-02-06T11:30:00", "to": "2026-02-06T11:00:00"}
        )
        assert_error(r, 422, "INVALID_RANGE")

    def test_range_outside_data(self, client: TestClient) -> None:
        r = client.get(
            f"{API}/series", params={"from": "2026-03-01T00:00:00", "to": "2026-03-02T00:00:00"}
        )
        assert_error(r, 404, "NO_DATA_IN_RANGE")

    def test_unknown_metric(self, client: TestClient) -> None:
        assert_error(
            client.get(f"{API}/summary", params={"metric": "nope"}), 404, "METRIC_NOT_FOUND"
        )

    @pytest.mark.parametrize(
        ("path", "params"),
        [
            ("series", {"max_points": 5}),
            ("changes", {"top": 0}),
            ("series", {"granularity": "2min"}),
        ],
    )
    def test_query_parameter_out_of_range(
        self, client: TestClient, path: str, params: dict[str, Any]
    ) -> None:
        assert_error(client.get(f"{API}/{path}", params=params), 422, "INVALID_PARAMETER")

    def test_algorithm_parameter_out_of_range(self, client: TestClient) -> None:
        r = client.post(f"{API}/analysis/anomalies", json={"sensitivity": 10})
        error = assert_error(r, 422, "INVALID_PARAMETER")
        assert error["details"]["param"] == "sensitivity"

    def test_compare_empty_period(self, client: TestClient) -> None:
        payload = {
            "a": {"from": "2026-02-06T11:00:00", "to": "2026-02-06T11:10:00"},
            "b": {"from": "2026-02-07T11:00:00", "to": "2026-02-07T11:10:00"},
        }
        assert_error(client.post(f"{API}/compare", json=payload), 404, "NO_DATA_IN_RANGE")

    def test_metric_required_with_several(self, two_metrics_client: TestClient) -> None:
        error = assert_error(two_metrics_client.get(f"{API}/summary"), 422, "INVALID_PARAMETER")
        assert error["details"]["metrics"] == ["stores_a", "stores_b"]

    def test_metric_chosen_with_several(self, two_metrics_client: TestClient) -> None:
        body = two_metrics_client.get(f"{API}/summary", params={"metric": "stores_b"}).json()
        assert body["last_value"] == 7


class TestGaps:
    @pytest.fixture
    def gap_client(self) -> Iterator[TestClient]:
        yield from client_for(FIXTURES / "with_gap.csv")  # hueco de 11:00:00 a 11:05:00

    def test_metrics_counts_gaps(self, gap_client: TestClient) -> None:
        (m,) = gap_client.get(f"{API}/metrics").json()["metrics"]
        assert m["n_gaps"] == 1

    def test_series_reports_gap_without_nulls(self, gap_client: TestClient) -> None:
        body = gap_client.get(f"{API}/series").json()
        assert body["gaps"] == [
            {
                "start": "2026-02-06T11:00:00-05:00",
                "end": "2026-02-06T11:05:00-05:00",
                "duration_seconds": 300.0,
            }
        ]
        assert body["n_returned"] == 5 and all(p["v"] is not None for p in body["points"])

    def test_gaps_outside_range_are_not_reported(self, gap_client: TestClient) -> None:
        body = gap_client.get(f"{API}/series", params={"to": "2026-02-06T11:00:00"}).json()
        assert body["gaps"] == []

    def test_reference_window_has_no_gaps(self, client: TestClient) -> None:
        assert client.get(f"{API}/series").json()["gaps"] == []
        assert client.get(f"{API}/metrics").json()["metrics"][0]["n_gaps"] == 0


def test_default_app_serves_the_parquet() -> None:
    """Sin sustituir el repositorio, la app carga el dataset consolidado."""
    with TestClient(create_app()) as c:
        health = c.get("/health").json()
        (m,) = c.get(f"{API}/metrics").json()["metrics"]
    assert health["n_points"] == m["n_points"] == 67141
    assert m["start"] == "2026-02-01T06:11:20-05:00" and m["n_gaps"] == 17


class TestGapAwareApi:
    @pytest.fixture
    def gap_client(self) -> Iterator[TestClient]:
        yield from client_for(FIXTURES / "with_gap.csv")  # 120 a las 11:00:00, 200 a las 11:05:00

    def test_deltas_exclude_and_report_change_across_gap(self, gap_client: TestClient) -> None:
        body = gap_client.get(f"{API}/deltas").json()
        assert [p["v"] for p in body["points"]] == [10, 10, 10]  # sin el +80 del hueco
        assert body["quality"]["excluded_intervals"] == 1
        assert body["quality"]["excluded"][0]["delta"] == 80
        assert gap_client.get(f"{API}/series").json()["quality"] is None

    def test_changes_and_summary_report_quality(self, gap_client: TestClient) -> None:
        changes = gap_client.get(f"{API}/changes").json()
        assert [c["delta"] for c in changes["items"]] == [10, 10, 10]
        assert changes["quality"]["excluded_intervals"] == 1
        summary = gap_client.get(f"{API}/summary").json()
        assert summary["up_intervals"] == 3 and summary["quality"]["excluded_intervals"] == 1

    def test_max_points_capped_at_1000(self, client: TestClient) -> None:
        assert_error(
            client.get(f"{API}/series", params={"max_points": 1001}), 422, "INVALID_PARAMETER"
        )


@pytest.fixture(scope="module")
def parquet_client() -> Iterator[TestClient]:
    with TestClient(create_app()) as c:  # dataset completo, sin sustituir el repositorio
        yield c


class TestFullDataset:
    def test_biggest_drop_is_real_not_a_gap(self, parquet_client: TestClient) -> None:
        body = parquet_client.get(f"{API}/changes", params={"top": 1, "direction": "down"}).json()
        # Antes ganaba −1.134.935 a las 06:11:20 del 5-feb: el salto sobre el hueco nocturno.
        # Ahora gana una caída real: la bajada tras el pico de 4,58 M del 9-feb a las 20:45.
        assert body["items"][0]["timestamp"] == "2026-02-09T20:45:50-05:00"
        assert body["items"][0]["delta"] == -186481
        assert body["quality"]["excluded_intervals"] == 17

    def test_algorithms_default_to_last_full_day(self, parquet_client: TestClient) -> None:
        body = parquet_client.post(f"{API}/analysis/anomalies", json={}).json()
        assert body["params"]["from"].startswith("2026-02-10T00:00")
        assert body["params"]["to"].startswith("2026-02-10T23:59:50")
        assert body["params"]["granularity"] == "5min"  # 10 s daría ~6.600 puntos

    @pytest.mark.parametrize("path", ["moving-average", "anomalies", "trend", "changepoints"])
    def test_full_range_never_exceeds_1000_points(
        self, parquet_client: TestClient, path: str
    ) -> None:
        payload = {"from": "2026-02-01T00:00:00", "to": "2026-02-12T00:00:00"}
        body = parquet_client.post(f"{API}/analysis/{path}", json=payload).json()
        assert body["params"]["granularity"] == "15min"
        if path == "moving-average":
            assert len(body["points"]) <= 1000

    def test_explicit_range_is_respected(self, parquet_client: TestClient) -> None:
        payload = {"from": "2026-02-06T11:00:00", "to": "2026-02-06T11:30:00"}
        body = parquet_client.post(f"{API}/analysis/trend", json=payload).json()
        assert body["params"]["granularity"] == "10s"
        assert body["params"]["from"] == "2026-02-06T11:00:00-05:00"


class TestMultiDay:
    """Endpoints multi-día sobre el dataset completo (11 días, 17 huecos)."""

    def test_quality_classifies_the_real_gaps(self, parquet_client: TestClient) -> None:
        body = parquet_client.get(f"{API}/quality").json()
        r = body["range"]
        assert (r["n_gaps"], r["n_night_gaps"], r["n_short_gaps"]) == (17, 10, 7)
        assert r["excluded_changes"] == 17 and body["step_seconds"] == 10
        days = {d["date"]: d for d in body["days"]}
        assert len(days) == 11
        # El 8-feb pierde además casi 1 h a las 19:00: es corto (< 1 h) y baja su cobertura.
        assert (days["2026-02-08"]["n_night_gaps"], days["2026-02-08"]["n_short_gaps"]) == (1, 1)
        assert days["2026-02-08"]["coverage_pct"] < days["2026-02-07"]["coverage_pct"] < 75

    def test_quality_with_range(self, parquet_client: TestClient) -> None:
        params = {"from": "2026-02-08T00:00:00", "to": "2026-02-09T00:00:00"}
        body = parquet_client.get(f"{API}/quality", params=params).json()
        assert [d["date"] for d in body["days"]] == ["2026-02-08"]
        assert body["range"]["n_gaps"] == 2

    def test_daily_profile_overlays_every_day_under_the_cap(
        self, parquet_client: TestClient
    ) -> None:
        body = parquet_client.get(f"{API}/daily-profile").json()
        assert body["granularity"] == "15min" and body["n_points"] <= 1000
        assert len(body["days"]) == 11
        day = body["days"][1]  # 2-feb: hueco nocturno y otro corto a las 23:00
        assert day["date"] == "2026-02-02" and len(day["gaps"]) == 2
        assert day["points"][0]["second_of_day"] == 0

    def test_daily_profile_short_range_keeps_fine_granularity(
        self, parquet_client: TestClient
    ) -> None:
        params = {"from": "2026-02-09T12:00:00", "to": "2026-02-10T12:00:00"}
        body = parquet_client.get(f"{API}/daily-profile", params=params).json()
        assert body["granularity"] == "5min" and len(body["days"]) == 2

    def test_seasonal_anomalies_find_the_feb_10_outage(self, parquet_client: TestClient) -> None:
        body = parquet_client.post(f"{API}/analysis/seasonal-anomalies", json={}).json()
        assert body["params"]["from"].startswith("2026-02-10T00:00")
        assert body["reference_days"] == 10 and body["warning"] is None
        afternoon = [
            a for a in body["anomalies"] if "T15:" in a["timestamp"] or "T16:" in a["timestamp"]
        ]
        # 15:20–16:35: las tiendas visibles caen de ~5,6 M a ~1,8 M (−68 %) durante ~75 min.
        assert len(afternoon) >= 10 and all(a["direction"] == "down" for a in afternoon)
        assert len(body["points"]) <= 1000

    def test_seasonal_anomalies_warn_without_other_days(self, client: TestClient) -> None:
        body = client.post(f"{API}/analysis/seasonal-anomalies", json={}).json()
        assert body["reference_days"] == 0 and body["warning"] is not None
        assert body["anomalies"] == [] and body["unscored_points"] == len(body["points"])

    def test_compare_days_aligns_hours(self, parquet_client: TestClient) -> None:
        payload = {"day_a": "2026-02-03", "day_b": "2026-02-10"}
        body = parquet_client.post(f"{API}/compare/days", json=payload).json()
        assert body["aligned"]["n_common_slots"] == 216
        assert body["aligned"]["biggest_diff"]["second_of_day"] == 16 * 3600 + 15 * 60
        assert body["comparison"]["data_quality_b"]["n_night_gaps"] == 1

    def test_compare_days_errors(self, parquet_client: TestClient) -> None:
        same = {"day_a": "2026-02-03", "day_b": "2026-02-03"}
        assert_error(parquet_client.post(f"{API}/compare/days", json=same), 422, "INVALID_RANGE")
        empty = {"day_a": "2026-02-03", "day_b": "2026-03-01"}
        assert_error(
            parquet_client.post(f"{API}/compare/days", json=empty), 404, "NO_DATA_IN_RANGE"
        )
