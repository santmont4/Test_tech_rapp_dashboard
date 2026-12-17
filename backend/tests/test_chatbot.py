"""Chatbot por reglas: intención, entidades, cifras trazables, honestidad, rate limit."""

import logging
import re
from collections.abc import Iterator
from datetime import date, datetime, time
from typing import Any

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.config import DEFAULT_DATA_PATH
from app.main import create_app
from app.rate_limit import RateLimiter
from app.repositories import build_repository
from app.services.analytics import compute_summary, top_changes
from app.services.chat_nlu import detect_intent, extract_entities, normalize
from app.services.chatbot import answer, fmt_int
from tests.conftest import TZ

API = "/api/v1"
LAST_DAY = date(2026, 2, 11)  # último día con datos del dataset completo

# (pregunta, intención esperada): con y sin tildes, errores leves, sinónimos y fuera de alcance.
INTENT_CASES = [
    ("hola", "greeting"),
    ("Buenas tardes!", "greeting"),
    ("¿Qué puedes hacer?", "help"),
    ("ayuda", "help"),
    ("menú", "help"),
    ("Dame un resumen", "summary"),
    ("resumen del 10 de febrero", "summary"),
    ("¿cómo estuvo ayer?", "summary"),
    ("cual fue el promedio", "summary"),
    ("¿Cuál fue el mínimo y el máximo?", "summary"),
    ("¿Qué pasó el 10 de febrero a las 3 pm?", "summary"),
    ("resumne del dia", "summary"),
    ("¿Cuál fue la mayor caída?", "biggest_drop"),
    ("cual fue la mayor caida", "biggest_drop"),
    ("¿cuándo se cayó más?", "biggest_drop"),
    ("¿Cuánto bajó?", "biggest_drop"),
    ("el mayor descenso de la tarde", "biggest_drop"),
    ("cual fue la mallor caida", "biggest_drop"),
    ("¿Cuál fue la mayor subida?", "biggest_rise"),
    ("¿cuándo subió más?", "biggest_rise"),
    ("mayor aumento del 9 de febrero", "biggest_rise"),
    ("Compara el 3 y el 10 de febrero", "compare"),
    ("compara el domingo con el lunes", "compare"),
    ("martes vs miércoles", "compare"),
    ("comparacion entre ayer y anteayer", "compare"),
    ("¿Hubo algo inusual?", "anomalies"),
    ("anomalías del 10 de febrero", "anomalies"),
    ("anomlias", "anomalies"),
    ("¿algo raro hoy?", "anomalies"),
    ("¿es normal para esa hora? ¿o fuera de lo normal?", "anomalies"),
    ("¿Hacia dónde va la tendencia?", "trend"),
    ("proyección de las próximas horas", "trend"),
    ("pronostico", "trend"),
    ("¿Hubo cambios de ritmo?", "changepoints"),
    ("¿cuándo aceleró?", "changepoints"),
    ("¿Por qué faltan datos de madrugada?", "quality"),
    ("¿hay huecos?", "quality"),
    ("calidad de los datos", "quality"),
    ("cobertura del rango", "quality"),
    ("¿Qué datos hay?", "dataset_info"),
    ("¿Qué significa la métrica?", "dataset_info"),
    ("¿desde cuándo hay datos?", "dataset_info"),
    ("¿Cuál fue el mejor día?", "best_worst"),
    ("¿cuál fue la peor hora?", "best_worst"),
    ("¿a qué hora hubo más tiendas? la hora pico", "best_worst"),
    ("¿Cuántas ventas hubo en Medellín?", "out_of_scope"),
    ("¿qué tiendas se cayeron?", "out_of_scope"),
    ("¿cuántos pedidos hubo?", "out_of_scope"),
    ("disponibilidad por ciudad", "out_of_scope"),
    ("restaurantes visibles por vertical", "out_of_scope"),
    ("qwerty asdf", "unknown"),
    ("el gato", "unknown"),
    ("la caida de la tendensia", "clarify"),
]


@pytest.mark.parametrize(("message", "expected"), INTENT_CASES)
def test_intent_table(message: str, expected: str) -> None:
    assert detect_intent(normalize(message)).intent == expected


def test_normalize_removes_accents_and_signs() -> None:
    assert normalize("¿Cuál fue la CAÍDA, a las 15:20?") == "cual fue la caida a las 15:20"


class TestEntities:
    @pytest.mark.parametrize(
        ("message", "dates"),
        [
            ("10 de febrero", [date(2026, 2, 10)]),
            ("el 10 feb 2026", [date(2026, 2, 10)]),
            ("10/02", [date(2026, 2, 10)]),
            ("2026-02-10", [date(2026, 2, 10)]),
            ("el dia 9", [date(2026, 2, 9)]),
            ("hoy", [date(2026, 2, 11)]),
            ("ayer", [date(2026, 2, 10)]),
            ("anteayer", [date(2026, 2, 9)]),
            ("el domingo", [date(2026, 2, 8)]),  # el más reciente con datos
            ("el miércoles", [date(2026, 2, 11)]),
            ("el 3 y el 10 de febrero", [date(2026, 2, 3), date(2026, 2, 10)]),
            ("el 32 de febrero", []),
        ],
    )
    def test_dates(self, message: str, dates: list[date]) -> None:
        assert extract_entities(normalize(message), LAST_DAY).dates == dates

    @pytest.mark.parametrize("message", ["del 3 al 5 de febrero", "entre el 3 y el 5 de febrero"])
    def test_date_span(self, message: str) -> None:
        e = extract_entities(normalize(message), LAST_DAY)
        assert e.dates == [date(2026, 2, 3), date(2026, 2, 5)] and e.date_span

    def test_two_dates_to_compare_are_not_a_span(self) -> None:
        assert not extract_entities(
            normalize("compara el 3 y el 10 de febrero"), LAST_DAY
        ).date_span

    @pytest.mark.parametrize(
        ("message", "start", "end"),
        [
            ("a las 3 pm", time(15), time(16)),
            ("a las 3 p.m.", time(15), time(16)),
            ("a las 15", time(15), time(16)),
            ("a las 15:30", time(15, 30), time(16, 30)),
            ("a las 10 de la noche", time(22), time(23)),
            ("a las 12 am", time(0), time(1)),
            ("entre 15:20 y 16:35", time(15, 20), time(16, 35)),
            ("de 3 a 5 pm", time(15), time(17)),
            ("desde las 8 hasta las 11", time(8), time(11)),
            ("a las 23:30", time(23, 30), time(23, 59)),
        ],
    )
    def test_hours(self, message: str, start: time, end: time) -> None:
        e = extract_entities(normalize(message), LAST_DAY)
        assert (e.start_time, e.end_time) == (start, end)

    def test_date_and_hours_together(self) -> None:
        e = extract_entities(normalize("el 10 de febrero entre 15:20 y 16:35"), LAST_DAY)
        assert e.dates == [date(2026, 2, 10)]
        assert (e.start_time, e.end_time) == (time(15, 20), time(16, 35))

    def test_plain_numbers_are_not_hours(self) -> None:
        e = extract_entities(normalize("dame las 3 mayores caidas"), LAST_DAY)
        assert e.start_time == time(3)  # "las 3" se lee como hora: limitación documentada
        e = extract_entities(normalize("entre 3 y 5 tiendas"), LAST_DAY)
        assert e.start_time is None and e.dates == []


@pytest.fixture(scope="module")
def full() -> pd.Series:
    repo = build_repository(DEFAULT_DATA_PATH, TZ)
    return repo.get_series(repo.list_metrics()[0], None, None)


def ask(full: pd.Series, message: str, start: str | None = None, end: str | None = None) -> Any:
    def ts(x: str | None) -> pd.Timestamp | None:
        return pd.Timestamp(x, tz=TZ) if x else None

    return answer(message, full, TZ, ts(start), ts(end))


# ---------- cada cifra del texto sale de `data` (que a su vez sale de un servicio) ----------

_DATE = r"\d{1,2} (?:ene|feb|mar|abr|may|jun|jul|ago|sep|oct|nov|dic) \d{4}"
_TIME = r"\d{1,2}:\d{2}(?::\d{2})?"


def numbers_in(text: str) -> list[str]:
    text = re.sub(f"{_DATE}|{_TIME}", " ", text)
    return [n.rstrip(".") for n in re.findall(r"\d[\d.]*(?:,\d+)?", text)]


def allowed_numbers(value: Any) -> set[str]:
    out: set[str] = set()
    if isinstance(value, dict):
        for v in value.values():
            out |= allowed_numbers(v)
    elif isinstance(value, list):
        for v in value:
            out |= allowed_numbers(v)
    elif isinstance(value, str):
        out |= set(numbers_in(value))
    elif isinstance(value, bool) or value is None or isinstance(value, datetime | date):
        pass
    elif isinstance(value, int | float):
        out |= {
            fmt_int(value),
            fmt_int(abs(value)),
            f"{abs(value):.1f}".replace(".", ","),
            f"{value:.0f}",
            str(value),
        }
    return out


NUMERIC_QUESTIONS = [
    "Dame un resumen",
    "¿Cuál fue la mayor caída?",
    "¿Cuál fue la mayor subida del 9 de febrero?",
    "Compara el 3 y el 10 de febrero",
    "compara el domingo con el lunes",
    "compara el 3 y el 10 de febrero entre 15:00 y 17:00",
    "¿Hubo algo inusual el 10 de febrero?",
    "¿Hacia dónde va la tendencia?",
    "¿Hubo cambios de ritmo?",
    "¿Por qué faltan datos de madrugada?",
    "¿Qué datos hay?",
    "¿Cuál fue el mejor día?",
    "¿Cuál fue la mejor hora el 10 de febrero?",
    "¿Qué pasó el 10 de febrero a las 3 pm?",
]


@pytest.mark.parametrize("message", NUMERIC_QUESTIONS)
def test_every_number_in_the_answer_comes_from_data(full: pd.Series, message: str) -> None:
    r = ask(full, message)
    assert r.found and r.source, r.answer
    allowed = allowed_numbers(r.data)
    missing = [n for n in numbers_in(r.answer) if n not in allowed]
    assert missing == [], f"{missing} no están en data: {r.answer}"


def test_summary_numbers_match_the_service(full: pd.Series) -> None:
    r = ask(full, "resumen", "2026-02-06 10:59:40", "2026-02-06 12:00:00")
    s = compute_summary(full.loc["2026-02-06 10:59:40":"2026-02-06 12:00:00"])
    assert r.source[0] == "compute_summary"
    assert r.data["mean"] == s.mean and r.data["max_value"] == s.max_value
    for value in (s.first_value, s.last_value, s.min_value, s.max_value, s.mean):
        assert fmt_int(value) in r.answer
    assert r.range_used.origin == "visible"


def test_biggest_drop_matches_top_changes(full: pd.Series) -> None:
    r = ask(full, "mayor caida", "2026-02-09", "2026-02-09 23:59:59")
    (top, *_) = top_changes(full.loc["2026-02-09"], 3, "down")
    assert r.data["items"][0]["delta"] == top.delta == -186481
    assert "−186.481" in r.answer and "20:45:50" in r.answer


# ---------- rango: mensaje > visible > último día completo ----------


class TestRange:
    def test_default_is_last_full_day(self, full: pd.Series) -> None:
        r = ask(full, "resumen")
        assert r.range_used.origin == "por defecto"
        assert r.range_used.from_ == pd.Timestamp("2026-02-10", tz=TZ)
        assert "último día completo" in r.answer

    def test_visible_range_is_used(self, full: pd.Series) -> None:
        r = ask(full, "resumen", "2026-02-06 11:00", "2026-02-06 12:00")
        assert r.range_used.origin == "visible" and "visible en el dashboard" in r.answer

    def test_message_range_wins_over_visible(self, full: pd.Series) -> None:
        r = ask(full, "resumen del 3 de febrero", "2026-02-06 11:00", "2026-02-06 12:00")
        assert r.range_used.origin == "mensaje"
        assert r.range_used.from_ == pd.Timestamp("2026-02-03", tz=TZ)
        assert "3 feb 2026, 00:00" in r.answer

    def test_hours_apply_to_the_visible_day(self, full: pd.Series) -> None:
        r = ask(full, "resumen entre 15:20 y 16:35", "2026-02-10", "2026-02-10 23:59:59")
        assert r.range_used.from_ == pd.Timestamp("2026-02-10 15:20", tz=TZ)
        assert r.range_used.to == pd.Timestamp("2026-02-10 16:35", tz=TZ)

    def test_date_span(self, full: pd.Series) -> None:
        r = ask(full, "resumen del 3 al 5 de febrero")
        assert r.range_used.to == pd.Timestamp("2026-02-06", tz=TZ)


# ---------- honestidad ----------


class TestHonesty:
    def test_gaps_are_mentioned(self, full: pd.Series) -> None:
        r = ask(full, "resumen del 8 de febrero")
        assert "2 huecos" in r.answer and "1 de madrugada y 1 corto" in r.answer

    def test_no_gap_note_without_gaps(self, full: pd.Series) -> None:
        r = ask(full, "resumen", "2026-02-06 11:00", "2026-02-06 12:00")
        assert "hueco" not in r.answer

    def test_trend_is_marked_as_indicative(self, full: pd.Series) -> None:
        r = ask(full, "tendencia")
        assert "orientativo" in r.answer and r.data["indicative"] is True

    def test_anomalies_state_their_limits(self, full: pd.Series) -> None:
        r = ask(full, "algo inusual el 10 de febrero")
        assert "no significa necesariamente un problema" in r.answer
        assert r.data["reference_days"] == 10
        # El episodio más largo es la caída de la tarde del 10-feb, no el borde de medianoche.
        assert r.data["runs"][0]["start"].hour == 15

    def test_few_reference_days_are_warned(self, full: pd.Series) -> None:
        short = full.loc["2026-02-09":"2026-02-10"]
        r = ask(short, "algo inusual")
        assert r.data["reference_days"] == 1 and "Atención" in r.answer

    def test_night_gaps_cause_is_unknown(self, full: pd.Series) -> None:
        r = ask(full, "por que faltan datos de madrugada")
        assert "No se conoce la causa" in r.answer and "00:06" in r.answer

    def test_madrugada_question_on_a_daytime_range_uses_the_dataset(self, full: pd.Series) -> None:
        r = ask(full, "huecos de madrugada", "2026-02-06 11:00", "2026-02-06 12:00")
        assert "todo el dataset" in r.answer and r.data["range"]["n_night_gaps"] == 10

    def test_metric_definition_is_not_confirmed(self, full: pd.Series) -> None:
        r = ask(full, "que significa la metrica")
        assert "no está confirmada" in r.answer and r.data["n_days"] == 11

    def test_best_day_skips_incomplete_days(self, full: pd.Series) -> None:
        r = ask(full, "mejor dia")
        assert r.data["best"]["date"] == date(2026, 2, 6)
        assert r.data["worst"]["date"] == date(2026, 2, 2)
        assert r.data["skipped"] == [date(2026, 2, 11)]

    def test_out_of_scope(self, full: pd.Series) -> None:
        r = ask(full, "cuantas ventas hubo por ciudad")
        assert not r.found and "solo tiene la cantidad total de tiendas visibles" in r.answer
        assert len(r.suggestions) == 3

    def test_unknown_admits_it(self, full: pd.Series) -> None:
        r = ask(full, "qwerty asdf")
        assert not r.found and r.intent == "unknown"
        assert "No estoy seguro de haber entendido" in r.answer and len(r.suggestions) == 3

    def test_tie_asks_to_clarify_with_buttons(self, full: pd.Series) -> None:
        r = ask(full, "la caida de la tendensia")
        assert r.intent == "clarify" and not r.found
        assert r.suggestions[:2] == ["¿Cuál fue la mayor caída?", "¿Hacia dónde va la tendencia?"]

    def test_range_without_data_is_explained_and_logged(
        self, full: pd.Series, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING, logger="app.services.chatbot"):
            r = ask(full, "resumen del 20 de marzo")
        assert not r.found and "Los datos van de 1 feb 2026" in r.answer
        assert "sin respuesta" in caplog.text

    @pytest.mark.parametrize("intent", ["greeting", "help"])
    def test_greeting_and_help(self, full: pd.Series, intent: str) -> None:
        r = ask(full, "hola" if intent == "greeting" else "ayuda")
        assert r.intent == intent and r.found and len(r.suggestions) == 3


# ---------- endpoint: validación y rate limit ----------


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as c:
        yield c


class TestEndpoint:
    def test_chat(self, client: TestClient) -> None:
        payload = {"message": "resumen", "from": "2026-02-06T11:00:00", "to": "2026-02-06T12:00:00"}
        body = client.post(f"{API}/chat", json=payload).json()
        assert body["intent"] == "summary" and body["found"] is True
        assert body["range_used"]["from"] == "2026-02-06T11:00:00-05:00"
        assert body["source"] == ["compute_summary", "quality_report"]

    def test_message_too_long(self, client: TestClient) -> None:
        r = client.post(f"{API}/chat", json={"message": "a" * 501})
        assert r.status_code == 422 and r.json()["error"]["code"] == "INVALID_PARAMETER"
        assert "500" in r.json()["error"]["message"]

    def test_empty_message(self, client: TestClient) -> None:
        r = client.post(f"{API}/chat", json={"message": ""})
        assert r.status_code == 422

    def test_rate_limit(self, client: TestClient) -> None:
        client.app.state.chat_limiter = RateLimiter(2, 60)  # type: ignore[attr-defined]
        for _ in range(2):
            assert client.post(f"{API}/chat", json={"message": "hola"}).status_code == 200
        r = client.post(f"{API}/chat", json={"message": "hola"})
        assert r.status_code == 429
        assert (
            r.json()["error"]["code"] == "RATE_LIMITED" and "Espera" in r.json()["error"]["message"]
        )
        assert int(r.headers["Retry-After"]) > 0


def test_rate_limiter_window_slides() -> None:
    now = [0.0]
    limiter = RateLimiter(2, 60, clock=lambda: now[0])
    assert limiter.hit("a") is None and limiter.hit("a") is None
    assert limiter.hit("a") == 60
    assert limiter.hit("b") is None  # otra IP no se ve afectada
    now[0] = 60.0
    assert limiter.hit("a") is None
