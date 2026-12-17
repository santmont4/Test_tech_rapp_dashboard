"""Comprensión del mensaje del chatbot por reglas: normalización, intención y entidades.

Todo es determinista: la misma pregunta siempre da la misma intención y el mismo rango.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, time, timedelta
from difflib import SequenceMatcher

# Palabras clave por intención (ya normalizadas), separadas por comas. Una frase de varias
# palabras suma 2 y cada palabra del mensaje que coincide suma 1. Fuera de alcance se multiplica
# por 3: "ventas de la caída" debe ser fuera de alcance, no "mayor caída".
_KEYWORDS = {
    "greeting": "hola, buenas, buenos dias, buenas tardes, buenas noches, saludos, hey, que tal",
    "help": "ayuda, ayudame, menu, opciones, que puedes hacer, que sabes hacer, como te uso, "
    "que te puedo preguntar, que preguntas, como funciona",
    "summary": "resumen, resume, resumir, kpi, kpis, indicadores, promedio, media, minimo, "
    "maximo, panorama, general, cifras, como va, como estuvo, como fue, como le fue, que paso, "
    "que sucedio, que ocurrio, variacion total, valor inicial, valor final",
    "biggest_drop": "caida, caidas, cayo, bajo, bajada, descenso, desplome, disminucion, "
    "disminuyo, perdida, bajon, se cayo, se desplomo, mayor caida, peor caida",
    "biggest_rise": "subida, subidas, subio, aumento, aumentos, alza, crecio, incremento, "
    "mayor subida, mayor aumento, se disparo",
    "compare": "compara, comparar, comparacion, comparame, versus, vs, contra, diferencia entre, "
    "frente a, comparado con",
    "anomalies": "anomalia, anomalias, anomalo, inusual, inusuales, raro, rara, extrano, atipico, "
    "outlier, sospechoso, habitual, algo raro, fuera de lo normal, momentos inusuales",
    "trend": "tendencia, proyeccion, proyectar, pronostico, prediccion, predecir, futuro, "
    "hacia donde va, va a subir, va a bajar, que pasara",
    "changepoints": "ritmo, acelero, aceleracion, desacelero, desaceleracion, quiebre, "
    "cambio de ritmo, cambios de ritmo, punto de quiebre, cambio de tendencia",
    "quality": "hueco, huecos, faltan, cobertura, calidad, madrugada, vacios, cortes, "
    "interrupciones, incompleto, incompletos, faltan datos, datos faltantes, sin datos, "
    "no hay datos, calidad de datos",
    "dataset_info": "dataset, metrica, definicion, frecuencia, que datos, que datos hay, "
    "rango disponible, desde cuando, hasta cuando, cuantos dias, que significa, que mide, "
    "de donde salen, cada cuanto, que es esto, tiendas visibles",
    "best_worst": "mejor dia, peor dia, mejor hora, peor hora, hora pico, dia con mas, "
    "dia con menos, hora con mas, hora con menos, mas alto, mas bajo, mejor momento, "
    "peor momento, que dia, que hora",
    "out_of_scope": "ciudad, ciudades, vertical, verticales, venta, ventas, orden, ordenes, "
    "pedido, pedidos, restaurante, restaurantes, farmacia, supermercado, usuario, usuarios, "
    "cliente, clientes, ingreso, ingresos, dinero, facturacion, repartidor, repartidores, "
    "medellin, cali, barranquilla, mexico, lima, pais, paises, por tienda, cada tienda, "
    "que tienda, cual tienda, que tiendas, cuales tiendas, tienda especifica",
}
INTENT_KEYWORDS: dict[str, list[str]] = {
    intent: [kw.strip() for kw in words.split(",")] for intent, words in _KEYWORDS.items()
}
OUT_OF_SCOPE_WEIGHT = 3
MIN_SCORE = 1
FUZZY_MIN_LEN = 5  # solo palabras largas: "cada" no debe confundirse con "caida"
FUZZY_RATIO = 0.85

MONTHS = {
    "enero": 1,
    "ene": 1,
    "febrero": 2,
    "feb": 2,
    "marzo": 3,
    "mar": 3,
    "abril": 4,
    "abr": 4,
    "mayo": 5,
    "may": 5,
    "junio": 6,
    "jun": 6,
    "julio": 7,
    "jul": 7,
    "agosto": 8,
    "ago": 8,
    "septiembre": 9,
    "setiembre": 9,
    "sep": 9,
    "octubre": 10,
    "oct": 10,
    "noviembre": 11,
    "nov": 11,
    "diciembre": 12,
    "dic": 12,
}
WEEKDAYS = {
    "lunes": 0,
    "martes": 1,
    "miercoles": 2,
    "jueves": 3,
    "viernes": 4,
    "sabado": 5,
    "domingo": 6,
}
_MONTH = "|".join(sorted(MONTHS, key=len, reverse=True))
_WEEKDAY = "|".join(WEEKDAYS)


def normalize(text: str) -> str:
    """Minúsculas, sin tildes y sin signos (se conservan ':' y '/' para horas y fechas)."""
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"[^a-z0-9:/\s-]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


_ALL_WORDS = {kw for kws in INTENT_KEYWORDS.values() for kw in kws if " " not in kw}


def _similar(token: str, word: str) -> bool:
    """Igual, o con un error leve si ambas palabras son largas."""
    if token == word:
        return True
    if len(token) < FUZZY_MIN_LEN or len(word) < FUZZY_MIN_LEN:
        return False
    return SequenceMatcher(None, token, word).ratio() >= FUZZY_RATIO


def score_intents(text: str) -> dict[str, int]:
    """Puntaje por intención: 2 por cada frase clave presente y 1 por cada palabra del mensaje
    que coincide (exacta o con un error leve) con alguna palabra clave. Cada palabra del mensaje
    cuenta una sola vez: "caida" no suma doble por parecerse a "caida" y a "caidas"."""
    padded, tokens = f" {text} ", list(dict.fromkeys(text.split()))
    scores: dict[str, int] = {}
    for intent, keywords in INTENT_KEYWORDS.items():
        words = [kw for kw in keywords if " " not in kw]
        total = 2 * sum(f" {kw} " in padded for kw in keywords if " " in kw)
        # Una palabra que ya es clave exacta de alguna intención no se compara "a ojo" con otras.
        total += sum(
            t in words or (t not in _ALL_WORDS and any(_similar(t, kw) for kw in words))
            for t in tokens
        )
        if total:
            scores[intent] = total * (OUT_OF_SCOPE_WEIGHT if intent == "out_of_scope" else 1)
    return scores


@dataclass
class Detected:
    intent: str  # una intención, "clarify" (empate) o "unknown"
    scores: dict[str, int]
    candidates: list[str] = field(default_factory=list)  # las empatadas, si hay empate


def detect_intent(text: str) -> Detected:
    scores = score_intents(text)
    if not scores or max(scores.values()) < MIN_SCORE:
        return Detected("unknown", scores)
    best = max(scores.values())
    top = sorted(i for i, s in scores.items() if s == best)
    if len(top) == 1:
        return Detected(top[0], scores)
    if set(top) <= {"greeting", "help"}:
        return Detected("help", scores)
    top = [i for i in top if i not in ("greeting", "help")]  # un saludo no compite
    if len(top) == 1:
        return Detected(top[0], scores)
    return Detected("clarify", scores, top)


@dataclass
class Entities:
    dates: list[date] = field(default_factory=list)
    date_span: bool = False  # "del 3 al 10", "entre el 3 y el 10": un rango, no dos días
    start_time: time | None = None
    end_time: time | None = None  # exclusiva; una sola hora da una ventana de 1 h
    notes: list[str] = field(default_factory=list)  # cómo se interpretó algo ambiguo


_HOUR = r"(\d{1,2})(?::(\d{2}))?\s*(am\b|pm\b|a m\b|p m\b|h\b|hrs\b|horas\b)?"
_SUFFIX = r"(?:\s*de\s+la\s+(manana|tarde|noche|madrugada))?"


def _to_time(h: str, m: str | None, marker: str | None, part: str | None) -> time | None:
    hour, minute = int(h), int(m or 0)
    pm = (marker or "").replace(" ", "") == "pm" or part in ("tarde", "noche")
    am = (marker or "").replace(" ", "") == "am" or part in ("manana", "madrugada")
    if pm and hour < 12:
        hour += 12
    if am and hour == 12:
        hour = 0
    if hour == 24 and minute == 0:
        hour = 23
        minute = 59
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return time(hour, minute)


def _is_hour(colon: str | None, marker: str | None, part: str | None, las: bool) -> bool:
    return bool(colon or marker or part or las)


def _extract_hours(text: str, e: Entities) -> str:
    span = re.search(
        rf"(?:entre|de|desde)\s+(las\s+)?{_HOUR}{_SUFFIX}\s+(?:y|a|hasta)\s+(?:las\s+)?"
        rf"{_HOUR}{_SUFFIX}",
        text,
    )
    if span:
        las, h1, m1, k1, p1, h2, m2, k2, p2 = span.groups()
        if _is_hour(m1, k1, p1, bool(las)) or _is_hour(m2, k2, p2, False):
            # "de 3 a 5 pm": el pm del final vale para las dos si la primera no dice otra cosa.
            if not (k1 or p1) and (k2 or p2) and int(h1) <= int(h2):
                k1, p1 = k2, p2
            t1, t2 = _to_time(h1, m1, k1, p1), _to_time(h2, m2, k2, p2)
            if t1 and t2 and t1 < t2:
                e.start_time, e.end_time = t1, t2
                return text.replace(span.group(0), " ")
    single = re.search(rf"(?:a\s+las|las|a\s+la)\s+{_HOUR}{_SUFFIX}", text) or re.search(
        r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm|a m|p m)()\b", text
    )
    if single:
        h, m, k, p = single.groups()
        t = _to_time(h, m, k, p)
        if t:
            e.start_time = t
            end_minutes = min(t.hour * 60 + t.minute + 60, 24 * 60 - 1)
            e.end_time = time(end_minutes // 60, end_minutes % 60)
            return text.replace(single.group(0), " ")
    return text


def _safe_date(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def _last_weekday(weekday: int, last: date) -> date:
    return last - timedelta(days=(last.weekday() - weekday) % 7)


def extract_entities(text: str, last_day: date) -> Entities:
    """Fechas, horas y días de la semana del mensaje normalizado.

    `last_day` es el último día con datos: los datos son históricos, así que "hoy" es ese día,
    "ayer" el anterior y "el domingo" el domingo más reciente con datos hasta ese día. Una
    fecha sin año usa el año de `last_day`.
    """
    e = Entities()
    text = _extract_hours(text, e)
    found: list[tuple[int, date]] = []  # (posición en el texto, fecha) para respetar el orden
    year = last_day.year

    # "el 3 y el 10 de febrero", "del 3 al 10 de febrero"
    for m in re.finditer(
        rf"(?:del?\s+|entre\s+)?(?:el\s+)?(\d{{1,2}})\s+(y|al|a|hasta)\s+(?:el\s+)?(\d{{1,2}})"
        rf"\s+de\s+({_MONTH})\b",
        text,
    ):
        month = MONTHS[m.group(4)]
        for pos, d in ((m.start(1), m.group(1)), (m.start(3), m.group(3))):
            day = _safe_date(year, month, int(d))
            if day:
                found.append((pos, day))
        if m.group(2) in ("al", "a", "hasta") or m.group(0).startswith("entre"):
            e.date_span = True
        text = text[: m.start()] + " " * len(m.group(0)) + text[m.end() :]
    for m in re.finditer(
        rf"\b(\d{{1,2}})\s+(?:de\s+)?({_MONTH})\b(?:\s+(?:de\s+)?(\d{{4}}))?", text
    ):
        day = _safe_date(int(m.group(3) or year), MONTHS[m.group(2)], int(m.group(1)))
        if day:
            found.append((m.start(), day))
        text = text[: m.start()] + " " * len(m.group(0)) + text[m.end() :]
    for m in re.finditer(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", text):
        day = _safe_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if day:
            found.append((m.start(), day))
    for m in re.finditer(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b", text):
        y = int(m.group(3)) if m.group(3) else year
        day = _safe_date(y + 2000 if y < 100 else y, int(m.group(2)), int(m.group(1)))
        if day:
            found.append((m.start(), day))
    for m in re.finditer(r"\bdia\s+(\d{1,2})\b", text):
        day = _safe_date(year, last_day.month, int(m.group(1)))
        if day:
            found.append((m.start(), day))
    for m in re.finditer(rf"\b({_WEEKDAY})\b", text):
        day = _last_weekday(WEEKDAYS[m.group(1)], last_day)
        found.append((m.start(), day))
        e.notes.append(f"«{m.group(1)}» se tomó como el {m.group(1)} más reciente con datos")
    relative = {"anteayer": 2, "antier": 2, "ayer": 1, "hoy": 0}
    for word, back in relative.items():
        for m in re.finditer(rf"\b{word}\b", text):
            found.append((m.start(), last_day - timedelta(days=back)))
            e.notes.append(f"«{word}» se tomó respecto del último día con datos")
        text = re.sub(rf"\b{word}\b", " ", text)
    if re.search(r"\b(?:del?|desde)\b.*\b(?:al|hasta)\b", text) and len(found) == 2:
        e.date_span = True
    e.dates = [d for _, d in sorted(found)]
    return e
