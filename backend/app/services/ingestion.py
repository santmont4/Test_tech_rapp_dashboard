"""Ingestión del CSV exportado del monitor: formato ancho -> formato largo.

El CSV trae una fila por métrica y una columna por instante. Se convierte a filas
(timestamp, metric, value) porque es el formato que escala a N métricas, M instantes
y, más adelante, a nuevas dimensiones (tienda, ciudad) sin cambiar la API.
"""

import logging
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

logger = logging.getLogger(__name__)

METRIC_COLUMN = "metric (sf_metric)"
LONG_COLUMNS = ["timestamp", "metric", "value"]

# Se identifica la columna de tiempo por su forma, no por su posición en el archivo.
TIME_HEADER_RE = re.compile(
    r"^[A-Za-z]{3} ([A-Za-z]{3}) (\d{2}) (\d{4}) (\d{2}):(\d{2}):(\d{2}) GMT([+-])(\d{2})(\d{2})"
)
# Diccionario propio para no depender del idioma (locale) del sistema operativo.
MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}  # fmt: skip


class DataValidationError(Exception):
    """El archivo no se puede usar; el mensaje explica por qué."""


def parse_header_timestamp(header: str, tz: str) -> pd.Timestamp | None:
    """Convierte 'Fri Feb 06 2026 10:59:40 GMT-0500 (hora estándar de Colombia)'
    a un Timestamp con zona `tz`. Devuelve None si el encabezado no es una fecha."""
    match = TIME_HEADER_RE.match(header.strip())
    if match is None:
        return None
    month_name, day, year, hour, minute, second, sign, off_h, off_m = match.groups()
    month = MONTHS.get(month_name.lower())
    if month is None:
        return None
    offset = timedelta(hours=int(off_h), minutes=int(off_m)) * (1 if sign == "+" else -1)
    try:
        local = datetime(
            int(year), month, int(day), int(hour), int(minute), int(second),
            tzinfo=timezone(offset),
        )  # fmt: skip
    except ValueError:  # p. ej. 31 de febrero
        return None
    return pd.Timestamp(local).tz_convert(tz)


def load_wide_csv(path: Path, tz: str) -> pd.DataFrame:
    """CSV ancho -> DataFrame largo con columnas: timestamp (tz-aware), metric, value."""
    # Todo como texto: la conversión a número la hacemos nosotros para contar descartes.
    raw = pd.read_csv(path, dtype=str)
    if METRIC_COLUMN not in raw.columns:
        raise DataValidationError(
            f"Falta la columna '{METRIC_COLUMN}' con el nombre de la métrica."
        )

    time_columns: dict[str, pd.Timestamp] = {}
    ignored: list[str] = []
    for column in raw.columns:
        parsed = parse_header_timestamp(column, tz)
        if parsed is not None:
            time_columns[column] = parsed
        elif column not in (METRIC_COLUMN, "Plot name", "Value Prefix", "Value Suffix"):
            ignored.append(column)
    if ignored:
        logger.warning("Se ignoraron %d columnas que no son fechas: %s", len(ignored), ignored)
    if not time_columns:
        raise DataValidationError(
            "No se encontró ninguna columna de tiempo: ningún encabezado tiene el formato "
            "'Fri Feb 06 2026 10:59:40 GMT-0500'."
        )

    long = raw.melt(
        id_vars=[METRIC_COLUMN],
        value_vars=list(time_columns),
        var_name="header",
        value_name="value",
    )
    long["timestamp"] = long["header"].map(time_columns)
    long["value"] = pd.to_numeric(long["value"], errors="coerce")
    dropped = int(long["value"].isna().sum())
    if dropped:
        logger.warning("Se descartaron %d celdas vacías o no numéricas.", dropped)

    long = long.dropna(subset=["value"]).rename(columns={METRIC_COLUMN: "metric"})
    long = long.astype({"value": "float64", "metric": str})
    return (
        long[LONG_COLUMNS]
        .sort_values(["metric", "timestamp"], kind="stable")
        .reset_index(drop=True)
    )


def validate_long(df: pd.DataFrame) -> None:
    """Lanza DataValidationError si el DataFrame largo no es utilizable."""
    if df.empty:
        raise DataValidationError("El archivo quedó vacío: no hay ningún valor numérico válido.")
    duplicated = df[df.duplicated(["metric", "timestamp"], keep=False)]
    if not duplicated.empty:
        first = duplicated.iloc[0]
        raise DataValidationError(
            f"Hay {len(duplicated)} filas con fecha duplicada dentro de una métrica "
            f"(p. ej. '{first['metric']}' en {first['timestamp'].isoformat()})."
        )
    negative = df[df["value"] < 0]
    if not negative.empty:
        first = negative.iloc[0]
        raise DataValidationError(
            f"Hay {len(negative)} valores negativos, y un conteo de tiendas no puede serlo "
            f"(p. ej. {first['value']:g} en '{first['metric']}' a las {first['timestamp']})."
        )


def infer_step_seconds(series: pd.Series) -> int:
    """Paso típico (mediana de diferencias) en segundos. Usa el índice si es de fechas."""
    times = series.index if isinstance(series.index, pd.DatetimeIndex) else series
    diffs = pd.Series(times).diff().dropna()
    if diffs.empty:
        return 0
    return int(round(diffs.median().total_seconds()))
