"""Chatbot por reglas: entiende la pregunta (`chat_nlu`) y responde con los servicios existentes.

Regla de oro: ninguna cifra se calcula aquí. Cada número del texto sale de un servicio y queda
en `data`, con el nombre del servicio en `source`. Este módulo solo elige el rango, llama al
servicio, ordena o selecciona sus resultados y los redacta.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Any

import pandas as pd

from app.errors import AppError, NoDataError
from app.schemas.analytics import Period
from app.schemas.chat import ChatResponse, RangeUsed
from app.schemas.common import to_datetime
from app.schemas.multiday import SeasonalAnomaliesResult, SeasonalAnomaly
from app.services.algorithms import (
    detect_anomalies,
    detect_changepoints,
    linear_trend,
    seasonal_anomalies,
)
from app.services.analytics import compare_periods, compute_summary, top_changes
from app.services.chat_nlu import Detected, Entities, detect_intent, extract_entities, normalize
from app.services.ingestion import infer_step_seconds
from app.services.multiday import compare_days
from app.services.quality import quality_report
from app.services.series import coarsen, last_full_day

logger = logging.getLogger(__name__)

DAY = pd.Timedelta(days=1)
MONTHS_SHORT = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
WEEKDAY_NAMES = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
METRIC_MEANING = (
    "por su nombre, la cantidad total de tiendas visibles según un monitoreo sintético "
    "(su definición exacta no está confirmada)"
)
# Un día cuenta como completo para "mejor/peor día" si sus datos llegan al menos a esta hora.
COMPLETE_DAY_LAST_HOUR = 23

SUGGESTIONS: dict[str, list[str]] = {
    "greeting": ["¿Qué datos hay?", "Dame un resumen", "¿Cuál fue la mayor caída?"],
    "help": ["Dame un resumen", "¿Hubo algo inusual?", "¿Por qué faltan datos de madrugada?"],
    "summary": ["¿Cuál fue la mayor caída?", "¿Hubo algo inusual?", "¿Cuál fue el mejor día?"],
    "biggest_drop": ["¿Hubo algo inusual?", "¿Cuál fue la mayor subida?", "Dame un resumen"],
    "biggest_rise": [
        "¿Cuál fue la mayor caída?",
        "¿Hacia dónde va la tendencia?",
        "Dame un resumen",
    ],
    "compare": ["¿Cuál fue el mejor día?", "¿Hubo algo inusual?", "Dame un resumen"],
    "anomalies": [
        "¿Cuál fue la mayor caída?",
        "¿Hubo huecos en los datos?",
        "Compara con el día anterior",
    ],
    "trend": ["¿Hubo cambios de ritmo?", "Dame un resumen", "¿Hubo algo inusual?"],
    "changepoints": ["¿Hacia dónde va la tendencia?", "¿Hubo algo inusual?", "Dame un resumen"],
    "quality": ["¿Qué datos hay?", "Dame un resumen", "¿Hubo algo inusual?"],
    "dataset_info": [
        "Dame un resumen",
        "¿Por qué faltan datos de madrugada?",
        "¿Cuál fue el mejor día?",
    ],
    "best_worst": ["¿Cuál fue la mejor hora?", "Compara con el día anterior", "Dame un resumen"],
    "out_of_scope": ["¿Qué datos hay?", "Dame un resumen", "¿Cuál fue la mayor caída?"],
    "unknown": ["Dame un resumen", "¿Cuál fue la mayor caída?", "¿Qué puedes hacer?"],
}
# Pregunta de ejemplo por intención: botones para aclarar un empate.
SAMPLE_QUESTION: dict[str, str] = {
    "summary": "Dame un resumen",
    "biggest_drop": "¿Cuál fue la mayor caída?",
    "biggest_rise": "¿Cuál fue la mayor subida?",
    "compare": "Compara con el día anterior",
    "anomalies": "¿Hubo algo inusual?",
    "trend": "¿Hacia dónde va la tendencia?",
    "changepoints": "¿Hubo cambios de ritmo?",
    "quality": "¿Hubo huecos en los datos?",
    "dataset_info": "¿Qué datos hay?",
    "best_worst": "¿Cuál fue el mejor día?",
    "out_of_scope": "¿Qué datos hay?",
}
INTENT_LABEL: dict[str, str] = {
    "summary": "un resumen del rango",
    "biggest_drop": "la mayor caída",
    "biggest_rise": "la mayor subida",
    "compare": "comparar dos días o periodos",
    "anomalies": "momentos inusuales",
    "trend": "la tendencia",
    "changepoints": "cambios de ritmo",
    "quality": "huecos y calidad de datos",
    "dataset_info": "qué datos hay",
    "best_worst": "el mejor y el peor día u hora",
    "out_of_scope": "datos que no están en el dataset",
}


# ---------- formato (no calcula: solo presenta números que ya existen) ----------


def plural(n: int, word: str) -> str:
    """3 huecos, 1 hueco, 1 corto."""
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def fmt_int(x: float) -> str:
    """14647 -> '14.647' (separador de miles español)."""
    return f"{x:,.0f}".replace(",", ".")


def fmt_signed(x: float) -> str:
    return ("+" if x > 0 else "−" if x < 0 else "") + fmt_int(abs(x))


def fmt_pct(x: float | None) -> str:
    if x is None:
        return "sin variación porcentual definida"
    sign = "+" if x > 0 else "−" if x < 0 else ""
    return f"{sign}{abs(x):.1f}".replace(".", ",") + " %"


def fmt_date(d: date | datetime | pd.Timestamp) -> str:
    return f"{d.day} {MONTHS_SHORT[d.month - 1]} {d.year}"


def fmt_dt(t: datetime | pd.Timestamp, seconds: bool = False) -> str:
    return f"{fmt_date(t)}, {t.strftime('%H:%M:%S' if seconds else '%H:%M')}"


def fmt_time(t: datetime | pd.Timestamp, seconds: bool = False) -> str:
    return t.strftime("%H:%M:%S" if seconds else "%H:%M")


# ---------- rango ----------


@dataclass
class Window:
    start: pd.Timestamp
    end: pd.Timestamp  # exclusivo
    origin: str  # "mensaje", "visible", "por defecto" o "dataset"

    def text(self) -> str:
        how = {
            "mensaje": "el que mencionaste",
            "visible": "el visible en el dashboard",
            "por defecto": "el último día completo, porque no indicaste uno",
            "dataset": "todo el dataset",
        }[self.origin]
        return f"Rango usado ({how}): de {fmt_dt(self.start)} a {fmt_dt(self.end)}, hora de Bogotá."

    def slice(self, s: pd.Series) -> pd.Series:
        return s[(s.index >= self.start) & (s.index < self.end)]

    def data(self, s: pd.Series) -> pd.Series:
        """Como `slice`, pero un rango sin datos es un error (se responde con amabilidad)."""
        out = self.slice(s)
        if out.empty:
            raise NoDataError("no hay datos en el rango pedido.")
        return out


@dataclass
class Context:
    full: pd.Series
    step: int
    tz: str
    visible: Window | None
    entities: Entities
    text: str  # mensaje normalizado

    @property
    def last_day(self) -> date:
        return self.full.index[-1].date()

    def at(self, d: date, t: time | None = None) -> pd.Timestamp:
        return pd.Timestamp(datetime.combine(d, t or time(0))).tz_localize(self.tz)

    def default_window(self) -> Window:
        day = last_full_day(self.full.index[0], self.full.index[-1], self.step)
        if day is None:  # sin ningún día completo: todo lo disponible
            end = self.full.index[-1] + pd.Timedelta(seconds=self.step)
            return Window(self.full.index[0], end, "por defecto")
        return Window(day[0], day[0] + DAY, "por defecto")

    def base_window(self) -> Window:
        return self.visible or self.default_window()

    def window(self) -> Window:
        """El rango del mensaje tiene prioridad; si no, el visible; si no, el último día."""
        e = self.entities
        if e.dates:
            if e.date_span and len(e.dates) >= 2:
                return Window(self.at(e.dates[0]), self.at(e.dates[-1]) + DAY, "mensaje")
            day = e.dates[0]
        elif e.start_time is not None:
            base = self.base_window()
            day = (base.end - pd.Timedelta(microseconds=1)).date()
        else:
            return self.base_window()
        if e.start_time is not None and e.end_time is not None:
            return Window(self.at(day, e.start_time), self.at(day, e.end_time), "mensaje")
        return Window(self.at(day), self.at(day) + DAY, "mensaje")


@dataclass
class Reply:
    answer: str
    data: dict[str, Any]
    source: list[str]
    found: bool = True
    window: Window | None = None


def _gap_note(ctx: Context, w: Window) -> tuple[str, dict[str, Any]]:
    """Frase sobre los huecos del rango (si los hay) y sus números, de `quality_report`."""
    report = quality_report(w.slice(ctx.full), w.start, w.end, ctx.step)
    r = report.range
    data = {"n_gaps": r.n_gaps, "n_night_gaps": r.n_night_gaps, "n_short_gaps": r.n_short_gaps}
    if not r.n_gaps:
        return "", data
    return (
        f" En este rango hay {plural(r.n_gaps, 'hueco')} sin datos ({r.n_night_gaps} de "
        f"madrugada y {plural(r.n_short_gaps, 'corto')}): no se rellenan y las variaciones que "
        "los cruzan no se usan.",
        data,
    )


# ---------- intenciones ----------


def _summary(ctx: Context) -> Reply:
    w = ctx.window()
    sm = compute_summary(w.data(ctx.full))
    note, gaps = _gap_note(ctx, w)
    text = (
        f"Las tiendas visibles empezaron en {fmt_int(sm.first_value)} y terminaron en "
        f"{fmt_int(sm.last_value)} ({fmt_signed(sm.abs_change)}, {fmt_pct(sm.pct_change)}). "
        f"El mínimo fue {fmt_int(sm.min_value)} ({fmt_dt(sm.min_at)}) y el máximo "
        f"{fmt_int(sm.max_value)} ({fmt_dt(sm.max_at)}). El promedio fue {fmt_int(sm.mean)}." + note
    )
    data = sm.model_dump(
        include={
            "first_value",
            "last_value",
            "abs_change",
            "pct_change",
            "min_value",
            "min_at",
            "max_value",
            "max_at",
            "mean",
            "n_points",
        }
    )
    return Reply(text, {**data, "quality": gaps}, ["compute_summary", "quality_report"], window=w)


def _changes(ctx: Context, direction: str) -> Reply:
    w = ctx.window()
    items = top_changes(w.data(ctx.full), 3, direction)  # type: ignore[arg-type]
    word = "caída" if direction == "down" else "subida"
    note, gaps = _gap_note(ctx, w)
    data: dict[str, Any] = {
        "items": [c.model_dump() for c in items],
        "step_seconds": ctx.step,
        "quality": gaps,
    }
    if not items:
        return Reply(
            f"No hubo ninguna {word} entre lecturas seguidas en este rango." + note,
            data,
            ["top_changes", "quality_report"],
            window=w,
        )
    top, rest = items[0], items[1:]
    text = (
        f"La mayor {word} entre dos lecturas seguidas fue de {fmt_signed(top.delta)} tiendas "
        f"visibles ({fmt_pct(top.pct_delta)}), a las {fmt_time(top.timestamp, True)} del "
        f"{fmt_date(top.timestamp)}: quedó en {fmt_int(top.value)}."
    )
    if rest:
        others = " y ".join(f"{fmt_signed(c.delta)} ({fmt_dt(c.timestamp, True)})" for c in rest)
        text += f" Le siguen {others}."
    text += (
        f" Ojo: es el cambio en un solo paso de {ctx.step} s; una {word} sostenida durante "
        "varios minutos se ve mejor preguntando por momentos inusuales." + note
    )
    return Reply(text, data, ["top_changes", "quality_report"], window=w)


def _compare(ctx: Context) -> Reply:
    e = ctx.entities
    if len(e.dates) >= 2:
        day_a, day_b = e.dates[0], e.dates[1]
        origin = "las fechas que mencionaste"
    else:
        day_b = e.dates[0] if e.dates else ctx.window().start.date()
        day_a = (pd.Timestamp(day_b) - DAY).date()
        origin = "el día pedido contra el día anterior"
    if e.start_time is not None and e.end_time is not None:
        periods = [
            Period(start=ctx.at(d, e.start_time), end=ctx.at(d, e.end_time)) for d in (day_a, day_b)
        ]
        cmp = compare_periods(ctx.full, periods[0], periods[1])
        text = (
            f"Comparé {fmt_time(periods[0].start)}–{fmt_time(periods[0].end)} del "
            f"{fmt_date(day_a)} (A) con la misma franja del {fmt_date(day_b)} (B), según "
            f"{origin}. Promedio A: {fmt_int(cmp.a.mean)}; B: {fmt_int(cmp.b.mean)} "
            f"({fmt_pct(cmp.mean_pct_diff)} de B respecto de A)."
        )
        warnings = cmp.warnings
        data: dict[str, Any] = {
            "mean_a": cmp.a.mean,
            "mean_b": cmp.b.mean,
            "mean_pct_diff": cmp.mean_pct_diff,
            "warnings": warnings,
        }
        sources = ["compare_periods"]
    else:
        dc = compare_days(ctx.full, day_a, day_b)
        cmp, al = dc.comparison, dc.aligned
        text = (
            f"Comparé el {WEEKDAY_NAMES[day_a.weekday()]} {fmt_date(day_a)} (A) con el "
            f"{WEEKDAY_NAMES[day_b.weekday()]} {fmt_date(day_b)} (B), según {origin}. "
            f"Promedio del día: A {fmt_int(cmp.a.mean)}, B {fmt_int(cmp.b.mean)} "
            f"({fmt_pct(cmp.mean_pct_diff)})."
        )
        if al.mean_pct_diff is not None and al.biggest_diff is not None:
            slot = ctx.at(day_a) + pd.Timedelta(seconds=al.biggest_diff.second_of_day)
            text += (
                f" Mirando solo las horas que tienen ambos días ({al.n_common_slots} franjas), "
                f"B quedó {fmt_pct(al.mean_pct_diff)} respecto de A; la mayor diferencia fue a "
                f"las {fmt_time(slot)} ({fmt_signed(al.biggest_diff.diff)} tiendas visibles)."
            )
        warnings = cmp.warnings
        data = {
            "mean_a": cmp.a.mean,
            "mean_b": cmp.b.mean,
            "mean_pct_diff": cmp.mean_pct_diff,
            "aligned": al.model_dump(),
            "warnings": warnings,
        }
        sources = ["compare_days"]
        text += " Se usan los días completos."
    if warnings:
        text += " Atención: " + " ".join(warnings)
    return Reply(text + " Hora de Bogotá.", data, sources)


def _runs(result: SeasonalAnomaliesResult) -> list[dict[str, Any]]:
    """Agrupa las anomalías en episodios de tramos seguidos (sin saltar ningún punto), el más
    largo primero. Solo agrupa y selecciona: las cifras son las del servicio."""
    position = {p.t: i for i, p in enumerate(result.points)}
    runs: list[list[SeasonalAnomaly]] = []
    for a in result.anomalies:
        if runs and position[a.timestamp] == position[runs[-1][-1].timestamp] + 1:
            runs[-1].append(a)
        else:
            runs.append([a])
    out = [
        {
            "start": r[0].timestamp,
            "end": r[-1].timestamp,
            "n_points": len(r),
            "strongest": max(r, key=lambda a: abs(a.score)),
        }
        for r in runs
    ]
    return sorted(out, key=lambda r: -r["n_points"])


def _anomalies(ctx: Context) -> Reply:
    w = ctx.window()
    s, granularity = coarsen(w.data(ctx.full), "10s")
    seasonal = seasonal_anomalies(s, ctx.full, granularity)
    jumps = detect_anomalies(s)
    data: dict[str, Any] = {
        "granularity": granularity,
        "reference_days": seasonal.reference_days,
        "n_unusual_for_hour": len(seasonal.anomalies),
        "n_jump_events": len(jumps.events),
        "warning": seasonal.warning,
    }
    if seasonal.anomalies:
        runs = _runs(seasonal)
        data["runs"] = runs
        main = runs[0]
        strongest = main["strongest"]
        text = (
            f"Comparado con la misma hora en otros {seasonal.reference_days} días, encontré "
            f"{len(seasonal.anomalies)} momentos inusuales (en tramos de {granularity}). El "
            f"episodio más largo va de {fmt_dt(main['start'])} a {fmt_time(main['end'])} "
            f"({main['n_points']} tramos seguidos); en su punto más marcado, a las "
            f"{fmt_time(strongest.timestamp)}, había {fmt_int(strongest.value)} tiendas visibles "
            f"cuando lo habitual a esa hora es {fmt_int(strongest.expected)}."
        )
        if len(runs) > 1:
            others = ", ".join(f"{fmt_dt(r['start'])} ({r['n_points']})" for r in runs[1:4])
            text += f" Otros momentos: {others}."
        data["runs"] = [{**r, "strongest": r["strongest"].model_dump()} for r in runs]
    else:
        text = (
            f"Nada fuera de lo habitual para su horario, comparando con "
            f"{seasonal.reference_days} días."
        )
    text += (
        f" Además, mirando saltos bruscos entre tramos seguidos, hubo {len(jumps.events)} eventos."
    )
    if seasonal.warning:
        text += f" Atención: {seasonal.warning}"
    text += (
        " Ten en cuenta que inusual no significa necesariamente un problema, y que la "
        "referencia mezcla días de semana y fines de semana."
    )
    note, gaps = _gap_note(ctx, w)
    data["quality"] = gaps
    sources = ["seasonal_anomalies", "detect_anomalies", "quality_report"]
    return Reply(text + note, data, sources, window=w)


def _trend(ctx: Context) -> Reply:
    w = ctx.window()
    s, granularity = coarsen(w.data(ctx.full), "10s")
    tr = linear_trend(s)
    end = tr.forecast[-1]
    direction = (
        "al alza"
        if tr.slope_per_minute > 0
        else "a la baja"
        if tr.slope_per_minute < 0
        else "plana"
    )
    fit = (
        "la recta se ajusta poco a los datos"
        if tr.r2 is None or tr.r2 < 0.3
        else "la recta se ajusta bien a los datos"
        if tr.r2 >= 0.7
        else "la recta se ajusta a medias a los datos"
    )
    text = (
        f"La tendencia del rango es {direction}: {fmt_signed(tr.slope_per_minute)} tiendas "
        f"visibles por minuto ({fit}). Si siguiera al mismo ritmo, hacia {fmt_dt(end.t)} habría "
        f"unas {fmt_int(end.v)} (entre {fmt_int(end.lower)} y {fmt_int(end.upper)}). Es solo "
        "orientativo, no un pronóstico: supone un ritmo constante y esta serie cambia mucho "
        "según la hora del día."
    )
    note, gaps = _gap_note(ctx, w)
    data = {
        "slope_per_minute": tr.slope_per_minute,
        "r2": tr.r2,
        "granularity": granularity,
        "forecast_end": end.model_dump(),
        "indicative": tr.indicative,
        "quality": gaps,
    }
    return Reply(text + note, data, ["linear_trend", "quality_report"], window=w)


def _changepoints(ctx: Context) -> Reply:
    w = ctx.window()
    s, granularity = coarsen(w.data(ctx.full), "10s")
    cp = detect_changepoints(s)
    names = {"acceleration": "aceleración", "deceleration": "desaceleración"}
    text = cp.headline
    if cp.changepoints:
        listed = ", ".join(
            f"{fmt_time(c.timestamp)} ({names[c.direction]})" for c in cp.changepoints[:5]
        )
        text += f" Los primeros: {listed}."
    text += " Avisa unos minutos después del cambio real, porque necesita acumular evidencia."
    note, gaps = _gap_note(ctx, w)
    data = {
        "headline": cp.headline,
        "n_changepoints": len(cp.changepoints),
        "changepoints": [c.model_dump() for c in cp.changepoints],
        "granularity": granularity,
        "quality": gaps,
    }
    return Reply(text + note, data, ["detect_changepoints", "quality_report"], window=w)


def _quality(ctx: Context) -> Reply:
    w = ctx.window()
    report = quality_report(w.data(ctx.full), w.start, w.end, ctx.step)
    sources = ["quality_report"]
    prefix = ""
    if "madrugada" in ctx.text and not report.range.n_night_gaps:
        # El rango no cruza ninguna madrugada: se responde con todo el dataset y se dice.
        w = Window(
            ctx.full.index[0], ctx.full.index[-1] + pd.Timedelta(seconds=ctx.step), "dataset"
        )
        report = quality_report(ctx.full, w.start, w.end, ctx.step)
        prefix = "Tu rango no cruza ninguna madrugada, así que miré todo el dataset. "
    r = report.range
    text = (
        f"{prefix}En este rango hay {plural(r.n_gaps, 'hueco')} sin datos: {r.n_night_gaps} de "
        f"madrugada y {plural(r.n_short_gaps, 'corto')}. La cobertura es del "
        f"{r.coverage_pct:.0f} % del tiempo."
    )
    night = [g for g in report.gaps if g.kind == "night"]
    short = [g for g in report.gaps if g.kind == "short"]
    if night:
        g = night[0]
        text += (
            f" Los de madrugada van, por ejemplo, de {fmt_dt(g.start)} a {fmt_dt(g.end)}: el "
            "monitor deja de registrar por la noche."
        )
    if short:
        listed = ", ".join(f"{fmt_dt(g.start)} a {fmt_time(g.end)}" for g in short[:3])
        text += f" Cortos: {listed}."
    text += (
        " No se conoce la causa de los huecos: el dataset no la registra. No se rellenan, y las "
        f"variaciones que los cruzan ({r.excluded_changes}) no entran en los cálculos."
    )
    data = {"range": r.model_dump(), "gaps": [g.model_dump() for g in report.gaps[:20]]}
    return Reply(text, data, sources, window=w)


def _dataset_info(ctx: Context) -> Reply:
    full = ctx.full
    end = full.index[-1] + pd.Timedelta(seconds=ctx.step)
    report = quality_report(full, full.index[0], end, ctx.step)
    r = report.range
    text = (
        f"Hay una sola métrica, «{full.name}»: {METRIC_MEANING}. Los datos van de "
        f"{fmt_dt(full.index[0])} a {fmt_dt(full.index[-1])} (hora de Bogotá): "
        f"{len(report.days)} días y {fmt_int(r.n_points)} lecturas, una cada {ctx.step} s, con "
        f"{plural(r.n_gaps, 'hueco')} ({r.n_night_gaps} de madrugada). No hay detalle por "
        "tienda, ciudad, vertical, ventas ni pedidos."
    )
    data = {
        "metric": str(full.name),
        "start": full.index[0],
        "end": full.index[-1],
        "n_days": len(report.days),
        "n_points": r.n_points,
        "step_seconds": ctx.step,
        "n_gaps": r.n_gaps,
        "n_night_gaps": r.n_night_gaps,
    }
    return Reply(text, data, ["quality_report"])


def _best_worst(ctx: Context) -> Reply:
    by_hour = any(t in ctx.text.split() for t in ("hora", "horas", "momento", "horario"))
    w = ctx.window()
    if by_hour:
        rows = []
        for h in pd.date_range(w.start.floor("h"), w.end, freq="h", inclusive="left"):
            part = Window(max(h, w.start), min(h + pd.Timedelta(hours=1), w.end), w.origin)
            sl = part.slice(ctx.full)
            if not sl.empty:
                rows.append((h, compute_summary(sl).mean))
        if not rows:
            raise NoDataError("no hay datos en el rango pedido.")
        best, worst = max(rows, key=lambda r: r[1]), min(rows, key=lambda r: r[1])
        text = (
            f"La hora con más tiendas visibles en promedio fue la de las {fmt_time(best[0])} del "
            f"{fmt_date(best[0])} ({fmt_int(best[1])}); la de menos, la de las "
            f"{fmt_time(worst[0])} del {fmt_date(worst[0])} ({fmt_int(worst[1])})."
        )
        if worst[0].hour < 7:
            text += (
                " La hora más baja coincide con el arranque del monitor tras el hueco de "
                "madrugada, cuando la cifra sube desde valores bajos: es lo normal a esa hora."
            )
        data = {
            "best": {"hour": best[0], "mean": best[1]},
            "worst": {"hour": worst[0], "mean": worst[1]},
            "n_hours": len(rows),
        }
        return Reply(text, data, ["compute_summary"], window=w)

    prefix = ""
    if (w.end - w.start) < 2 * DAY:  # un solo día no tiene "mejor día": todo el dataset
        w = Window(ctx.full.index[0].normalize(), ctx.full.index[-1].normalize() + DAY, "dataset")
        prefix = "Tu rango tiene un solo día, así que comparé todos los días del dataset. "
    rows, skipped = [], []
    for d in pd.date_range(w.start.normalize(), w.end, freq="D", inclusive="left"):
        sl = Window(d, d + DAY, w.origin).slice(ctx.full)
        if sl.empty:
            continue
        sm = compute_summary(sl)
        if pd.Timestamp(sm.end).hour < COMPLETE_DAY_LAST_HOUR:
            skipped.append(d.date())
            continue
        rows.append((d.date(), sm.mean))
    if not rows:
        return Reply(
            "No hay días completos en ese rango para comparar.",
            {},
            ["compute_summary"],
            found=False,
            window=w,
        )
    best, worst = max(rows, key=lambda r: r[1]), min(rows, key=lambda r: r[1])
    text = (
        f"{prefix}El mejor día (promedio más alto de tiendas visibles) fue el "
        f"{WEEKDAY_NAMES[best[0].weekday()]} {fmt_date(best[0])}, con {fmt_int(best[1])}; el "
        f"peor, el {WEEKDAY_NAMES[worst[0].weekday()]} {fmt_date(worst[0])}, con "
        f"{fmt_int(worst[1])}. Comparé {len(rows)} días completos."
    )
    if skipped:
        text += " Dejé fuera, por incompletos: " + ", ".join(fmt_date(d) for d in skipped) + "."
    data = {
        "best": {"date": best[0], "mean": best[1]},
        "worst": {"date": worst[0], "mean": worst[1]},
        "n_days": len(rows),
        "skipped": skipped,
    }
    return Reply(text, data, ["compute_summary"], window=w)


def _greeting(_: Context) -> Reply:
    return Reply(
        "¡Hola! Respondo preguntas sobre las tiendas visibles del dashboard: resumen, caídas y "
        "subidas, momentos inusuales, tendencia, comparaciones entre días y huecos en los datos.",
        {},
        [],
    )


def _help(_: Context) -> Reply:
    return Reply(
        "Puedo darte un resumen del rango (inicio, final, mínimo, máximo y promedio), la mayor "
        "caída o subida, momentos inusuales, la tendencia (orientativa), cambios de ritmo, "
        "comparar dos días o franjas horarias, el mejor y el peor día u hora, y explicar los "
        "huecos y qué datos hay. Puedes nombrar fechas y horas, por ejemplo «el 10 de febrero "
        "entre 15:00 y 17:00». Si no las nombras, uso el rango visible en el dashboard.",
        {},
        [],
    )


def _out_of_scope(_: Context) -> Reply:
    return Reply(
        "Ese dato no existe en este dataset: solo tiene la cantidad total de tiendas visibles "
        "a lo largo del tiempo, sin detalle por tienda, ciudad o vertical, ni ventas o pedidos. "
        "Sí puedo decirte cómo se movió ese total: resumen, caídas, momentos inusuales o "
        "comparar días.",
        {},
        [],
        found=False,
    )


HANDLERS: dict[str, Callable[[Context], Reply]] = {
    "greeting": _greeting,
    "help": _help,
    "summary": _summary,
    "biggest_drop": lambda ctx: _changes(ctx, "down"),
    "biggest_rise": lambda ctx: _changes(ctx, "up"),
    "compare": _compare,
    "anomalies": _anomalies,
    "trend": _trend,
    "changepoints": _changepoints,
    "quality": _quality,
    "dataset_info": _dataset_info,
    "best_worst": _best_worst,
    "out_of_scope": _out_of_scope,
}


def _range_used(w: Window | None) -> RangeUsed | None:
    if w is None:
        return None
    return RangeUsed(from_=to_datetime(w.start), to=to_datetime(w.end), origin=w.origin)


def answer(
    message: str,
    full: pd.Series,
    tz: str,
    visible_from: pd.Timestamp | None = None,
    visible_to: pd.Timestamp | None = None,
) -> ChatResponse:
    """Responde `message` sobre la serie completa `full`, con [visible_from, visible_to] como
    rango visible del dashboard (cualquiera de los dos puede faltar)."""
    text = normalize(message)
    step = infer_step_seconds(full)
    visible = None
    if visible_from is not None or visible_to is not None:
        start = visible_from if visible_from is not None else full.index[0]
        end = (
            visible_to + pd.Timedelta(microseconds=1)  # `to` es inclusivo en la API
            if visible_to is not None
            else full.index[-1] + pd.Timedelta(seconds=step)
        )
        visible = Window(start, end, "visible")
    detected: Detected = detect_intent(text)
    entities = extract_entities(text, full.index[-1].date())
    ctx = Context(full, step, tz, visible, entities, text)
    logger.info("chat intent=%s scores=%s chars=%d", detected.intent, detected.scores, len(message))

    if detected.intent == "clarify":
        options = detected.candidates[:3]
        labels = " o ".join(INTENT_LABEL[i] for i in options)
        suggestions = [SAMPLE_QUESTION[i] for i in options]
        suggestions += [q for q in SUGGESTIONS["unknown"] if q not in suggestions]
        return ChatResponse(
            answer=f"No estoy seguro de qué buscas: ¿te refieres a {labels}? Elige una opción.",
            intent="clarify",
            data={"candidates": options},
            source=[],
            suggestions=suggestions[:3],
            found=False,
        )
    if detected.intent == "unknown":
        return ChatResponse(
            answer="No estoy seguro de haber entendido. Puedo darte un resumen, la mayor caída o "
            "subida, momentos inusuales, la tendencia, comparar días o explicar los huecos de "
            "datos. Prueba con una de estas preguntas.",
            intent="unknown",
            data={},
            source=[],
            suggestions=SUGGESTIONS["unknown"],
            found=False,
        )

    try:
        reply = HANDLERS[detected.intent](ctx)
    except AppError as exc:
        # Rango sin datos u otro error esperado: se explica con amabilidad y queda en el log.
        logger.warning("chat intent=%s sin respuesta: %s", detected.intent, exc.message)
        bounds = f"de {fmt_dt(full.index[0])} a {fmt_dt(full.index[-1])}"
        return ChatResponse(
            answer=f"No pude responder eso con los datos disponibles: {exc.message} Los datos "
            f"van {bounds}, hora de Bogotá.",
            intent=detected.intent,
            data={"error": exc.code},
            source=[],
            suggestions=SUGGESTIONS[detected.intent],
            found=False,
        )
    answer_text = reply.answer
    if reply.window is not None:
        answer_text += " " + reply.window.text()
    if entities.notes:
        answer_text += " Nota: " + "; ".join(entities.notes) + "."
    return ChatResponse(
        answer=answer_text,
        intent=detected.intent,
        data=reply.data,
        source=reply.source,
        suggestions=SUGGESTIONS[detected.intent],
        found=reply.found,
        range_used=_range_used(reply.window),
    )
