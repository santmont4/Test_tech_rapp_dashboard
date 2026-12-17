"""Algoritmos de "un click". Funciones puras: reciben una pd.Series y devuelven un modelo
Pydantic con el parámetro usado, una frase-resumen en español y el resultado."""

import numpy as np
import pandas as pd

from app.errors import InvalidParameterError, NoDataError
from app.schemas.analysis import (
    AlgorithmInfo,
    AlgorithmParam,
    AnomaliesResult,
    Anomaly,
    AnomalyEvent,
    Changepoint,
    ChangepointsResult,
    ForecastPoint,
    MovingAverageResult,
    SmoothedPoint,
    TrendResult,
)
from app.schemas.common import finite_or_none, to_datetime
from app.services.ingestion import infer_step_seconds
from app.services.series import split_deltas

TREND_WARNING = (
    "La ventana es muy corta (cerca de 1 hora); úsalo como orientación, no como pronóstico."
)

ALGORITHM_CATALOG: list[AlgorithmInfo] = [
    AlgorithmInfo(
        id="moving-average",
        name="Media móvil",
        what_it_does="Promedia cada punto con los anteriores para suavizar el ruido y dejar ver la "
        "dirección general de la curva.",
        when_to_use="Cuando la línea sube y baja mucho y quieres ver la tendencia de fondo.",
        limitations="Reacciona con retraso a los cambios y los primeros puntos quedan sin valor.",
        params=[
            AlgorithmParam(
                name="window_points",
                type="int",
                default=6,
                min=2,
                max=360,
                description="Cuántos puntos se promedian (6 puntos de 10 s = 1 minuto).",
            ),
        ],
    ),
    AlgorithmInfo(
        id="anomalies",
        name="Momentos inusuales",
        what_it_does="Busca saltos o caídas entre un punto y el siguiente que son mucho más "
        "grandes de lo normal en este periodo.",
        when_to_use="Para encontrar caídas o subidas bruscas que valga la pena investigar.",
        limitations="Compara contra lo normal del mismo periodo: si todo el periodo es agitado, "
        "detecta menos. Un salto no es necesariamente un problema.",
        params=[
            AlgorithmParam(
                name="sensitivity",
                type="float",
                default=3.5,
                min=1.5,
                max=6,
                description="Qué tan raro debe ser un cambio para marcarlo. Más bajo marca más.",
            ),
        ],
    ),
    AlgorithmInfo(
        id="trend",
        name="Tendencia lineal",
        what_it_does="Ajusta una línea recta a los datos para decir cuántas tiendas se suman o "
        "restan por minuto, y la prolonga un poco hacia adelante.",
        when_to_use="Para resumir si el periodo va en subida o en bajada y a qué ritmo.",
        limitations="Supone que el ritmo es constante. Con cerca de una hora de datos es solo "
        "orientativo, no un pronóstico.",
        params=[
            AlgorithmParam(
                name="horizon_points",
                type="int",
                default=30,
                min=1,
                max=360,
                description="Cuántos puntos hacia adelante se proyectan.",
            ),
        ],
    ),
    AlgorithmInfo(
        id="changepoints",
        name="Cambios de ritmo",
        what_it_does="Detecta cuándo la serie empieza a subir más rápido (aceleración) o más "
        "lento (desaceleración) de lo habitual.",
        when_to_use="Para ubicar cuándo empezó o terminó una racha de subida o de bajada.",
        limitations="Avisa unos puntos después del cambio real y solo cuando cambia la "
        "dirección: dos rachas de subida seguidas cuentan como una. Cambios muy suaves pueden "
        "pasar desapercibidos.",
        params=[
            AlgorithmParam(
                name="threshold_sigma",
                type="float",
                default=4.0,
                min=1,
                max=10,
                description="Cuánta evidencia acumulada hace falta para avisar. "
                "Más alto avisa menos.",
            ),
            AlgorithmParam(
                name="drift_sigma",
                type="float",
                default=0.5,
                min=0,
                max=3,
                description="Tolerancia a variaciones pequeñas antes de empezar a acumular.",
            ),
            AlgorithmParam(
                name="min_gap_points",
                type="int",
                default=6,
                min=1,
                max=60,
                description="Puntos mínimos entre dos avisos, para no repetir el mismo cambio.",
            ),
        ],
    ),
]
_CATALOG_BY_ID = {a.id: a for a in ALGORITHM_CATALOG}


def _check_params(algorithm: str, **values: float) -> None:
    """Valida contra el catálogo: una sola fuente de verdad para la UI, la API y el chatbot."""
    for spec in _CATALOG_BY_ID[algorithm].params:
        value = values[spec.name]
        if not spec.min <= value <= spec.max:
            raise InvalidParameterError(
                f"El parámetro '{spec.name}' debe estar entre {spec.min:g} y {spec.max:g}.",
                {"param": spec.name, "value": value, "min": spec.min, "max": spec.max},
            )


def _fmt(x: float) -> str:
    """Número con separador de miles español: 14647 -> '14.647'."""
    return f"{x:,.0f}".replace(",", ".")


def _robust_z(deltas: pd.Series) -> tuple[pd.Series, str] | None:
    """z-score robusto (mediana y MAD) de las variaciones. Si MAD es 0 cae a la desviación
    estándar; si también es 0 (serie sin variación) devuelve None."""
    median = deltas.median()
    mad = (deltas - median).abs().median()
    if mad > 0:
        return 0.6745 * (deltas - median) / mad, "mad"
    std = deltas.std()
    if std > 0:
        return (deltas - deltas.mean()) / std, "std"
    return None


def moving_average(s: pd.Series, window_points: int = 6) -> MovingAverageResult:
    _check_params("moving-average", window_points=window_points)
    smoothed = s.rolling(window_points, min_periods=window_points).mean()
    points = [
        SmoothedPoint(t=to_datetime(t), v=float(v), smoothed=finite_or_none(float(m)))
        for t, v, m in zip(s.index, s, smoothed, strict=True)
    ]
    return MovingAverageResult(
        algorithm="moving-average",
        params={"window_points": window_points},
        headline=f"Serie suavizada con el promedio de cada {window_points} puntos.",
        points=points,
    )


def detect_anomalies(s: pd.Series, sensitivity: float = 3.5) -> AnomaliesResult:
    _check_params("anomalies", sensitivity=sensitivity)
    deltas, quality = split_deltas(s)  # sin las que cruzan huecos
    positions = s.index.get_indexer(deltas.index)
    scored = _robust_z(deltas) if len(deltas) > 1 else None
    scale = scored[1] if scored else "none"
    anomalies: list[Anomaly] = []
    events: list[AnomalyEvent] = []
    if scored:
        z = scored[0]
        flagged = np.flatnonzero(z.abs().to_numpy() > sensitivity)
        for i in flagged:
            t = deltas.index[i]
            anomalies.append(
                Anomaly(
                    timestamp=to_datetime(t),
                    value=float(s.loc[t]),
                    delta=float(deltas.iloc[i]),
                    score=float(z.iloc[i]),
                    direction="up" if deltas.iloc[i] > 0 else "down",
                )
            )
        # Anomalías en puntos consecutivos de la serie forman un solo evento; un hueco corta.
        breaks = np.flatnonzero(np.diff(positions[flagged]) > 1) + 1
        groups = np.split(flagged, breaks) if len(flagged) else []
        for g in groups:
            events.append(
                AnomalyEvent(
                    start=to_datetime(deltas.index[g[0]]),
                    end=to_datetime(deltas.index[g[-1]]),
                    n_points=len(g),
                    net_change=float(deltas.iloc[g].sum()),
                )
            )
    if anomalies:
        headline = (
            f"Se detectaron {len(anomalies)} momentos inusuales, "
            f"agrupados en {len(events)} eventos."
        )
    else:
        headline = "No se detectaron momentos inusuales con esta sensibilidad."
    return AnomaliesResult(
        algorithm="anomalies",
        params={"sensitivity": sensitivity, "scale": scale},
        headline=headline,
        anomalies=anomalies,
        events=events,
        quality=quality,
    )


def linear_trend(s: pd.Series, horizon_points: int = 30) -> TrendResult:
    _check_params("trend", horizon_points=horizon_points)
    if len(s) < 3:
        raise NoDataError("Se necesitan al menos 3 puntos para calcular una tendencia.")
    seconds = (s.index - s.index[0]).total_seconds().to_numpy()
    y = s.to_numpy(dtype="float64")
    slope, intercept = np.polyfit(seconds, y, 1)
    residuals = y - (slope * seconds + intercept)
    total = ((y - y.mean()) ** 2).sum()
    r2 = finite_or_none(1 - (residuals**2).sum() / total) if total > 0 else None
    band = 1.96 * residuals.std(ddof=2)  # aproximada: no incluye la incertidumbre de la recta

    step = infer_step_seconds(s)
    forecast = []
    for k in range(1, horizon_points + 1):
        x = seconds[-1] + k * step
        v = slope * x + intercept
        t = s.index[-1] + pd.Timedelta(seconds=k * step)
        forecast.append(ForecastPoint(t=to_datetime(t), v=v, lower=v - band, upper=v + band))

    per_minute = float(slope * 60)
    direction = "al alza" if per_minute > 0 else "a la baja" if per_minute < 0 else "plana"
    sign = "+" if per_minute > 0 else ""
    return TrendResult(
        algorithm="trend",
        params={"horizon_points": horizon_points},
        headline=f"La tendencia es {direction}: {sign}{_fmt(per_minute)} tiendas por minuto.",
        slope_per_minute=per_minute,
        r2=r2,
        forecast=forecast,
        indicative=True,
        warning=TREND_WARNING,
    )


def detect_changepoints(
    s: pd.Series,
    threshold_sigma: float = 4.0,
    drift_sigma: float = 0.5,
    min_gap_points: int = 6,
) -> ChangepointsResult:
    """CUSUM bilateral sobre la variación entre puntos.

    Qué detecta: cambios en el *ritmo* de variación, es decir, cuándo la serie empieza a
    subir más rápido o más lento que su ritmo típico (p. ej. inicio o fin de una racha de
    subida). Acumula cuánto se aleja cada variación de la típica (z robusto); si la suma pasa
    `threshold_sigma`, reinicia el acumulador y, si la dirección cambió respecto al último
    aviso, emite uno (un aviso por episodio: mientras siga la misma dirección no repite).
    "acceleration" = sube más rápido (o cae más lento) de lo habitual;
    "deceleration" = sube más lento o empieza a caer.

    Limitaciones: avisa unos puntos *después* del cambio real (necesita acumular evidencia);
    lo "habitual" es la mediana del mismo periodo, así que manda el régimen mayoritario; y
    dos episodios de la misma dirección separados por un tramo normal cuentan como uno.
    """
    _check_params(
        "changepoints",
        threshold_sigma=threshold_sigma,
        drift_sigma=drift_sigma,
        min_gap_points=min_gap_points,
    )
    deltas, quality = split_deltas(s)  # sin las que cruzan huecos
    positions = s.index.get_indexer(deltas.index)
    scored = _robust_z(deltas) if len(deltas) > 1 else None
    changepoints: list[Changepoint] = []
    if scored:
        z = scored[0].to_numpy()
        s_pos = s_neg = 0.0
        last = -min_gap_points
        for i, zi in enumerate(z):
            if i > 0 and positions[i] - positions[i - 1] > 1:
                s_pos = s_neg = 0.0  # tras un hueco se empieza a acumular de cero
            s_pos = max(0.0, s_pos + zi - drift_sigma)
            s_neg = max(0.0, s_neg - zi - drift_sigma)
            if s_pos > threshold_sigma or s_neg > threshold_sigma:
                direction = "acceleration" if s_pos > threshold_sigma else "deceleration"
                is_new_episode = not changepoints or changepoints[-1].direction != direction
                if is_new_episode and i - last >= min_gap_points:
                    changepoints.append(
                        Changepoint(timestamp=to_datetime(deltas.index[i]), direction=direction)
                    )
                    last = i
                s_pos = s_neg = 0.0
    n_acc = sum(c.direction == "acceleration" for c in changepoints)
    n_dec = len(changepoints) - n_acc
    headline = (
        f"Se detectaron {len(changepoints)} cambios de ritmo: {n_acc} aceleraciones y "
        f"{n_dec} desaceleraciones."
        if changepoints
        else "No se detectaron cambios de ritmo con estos parámetros."
    )
    return ChangepointsResult(
        algorithm="changepoints",
        params={
            "threshold_sigma": threshold_sigma,
            "drift_sigma": drift_sigma,
            "min_gap_points": min_gap_points,
        },
        headline=headline,
        changepoints=changepoints,
        quality=quality,
    )
