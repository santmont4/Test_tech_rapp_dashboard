"""CORS configurable por la variable de entorno CORS_ORIGINS (lista JSON)."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import create_app

ALLOWED = "https://panel.example.com"


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("CORS_ORIGINS", f'["{ALLOWED}"]')
    get_settings.cache_clear()
    with TestClient(create_app()) as c:
        yield c
    get_settings.cache_clear()  # los demás tests vuelven a la configuración por defecto


def preflight(client: TestClient, origin: str) -> dict[str, str]:
    r = client.options(
        "/api/v1/metrics",
        headers={"Origin": origin, "Access-Control-Request-Method": "GET"},
    )
    return dict(r.headers)


def test_allowed_origin_gets_cors_headers(client: TestClient) -> None:
    assert preflight(client, ALLOWED).get("access-control-allow-origin") == ALLOWED
    r = client.get("/health", headers={"Origin": ALLOWED})
    assert r.headers.get("access-control-allow-origin") == ALLOWED


def test_other_origins_are_rejected(client: TestClient) -> None:
    assert "access-control-allow-origin" not in preflight(client, "https://otro.example.com")
    assert "access-control-allow-origin" not in preflight(client, "http://localhost:5173")


def test_default_allows_the_vite_dev_server() -> None:
    get_settings.cache_clear()
    assert get_settings().cors_origins == ["http://localhost:5173"]
