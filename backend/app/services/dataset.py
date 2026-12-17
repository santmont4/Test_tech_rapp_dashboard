"""Consolidación offline de muchas ventanas CSV (≈1 h cada una, solapadas) en un solo
DataFrame largo. Lo usa scripts/build_dataset.py; la API nunca lee los CSV crudos."""

import logging
from pathlib import Path

import pandas as pd

from app.schemas.common import to_datetime
from app.schemas.dataset import Conflict, Manifest, MetricManifest, SkippedFile
from app.services.ingestion import (
    LONG_COLUMNS,
    DataValidationError,
    infer_step_seconds,
    load_wide_csv,
    validate_long,
)
from app.services.series import detect_gaps

logger = logging.getLogger(__name__)

MAX_CONFLICT_EXAMPLES = 20
KEY = ["metric", "timestamp"]


def find_csv_files(root: Path) -> list[Path]:
    """CSV bajo `root` (recursivo), ordenados por ruta relativa. Ignora la basura que deja
    macOS al comprimir (__MACOSX/, archivos ._*) y todo lo que no sea .csv."""
    files = [
        p
        for p in root.rglob("*")
        if p.is_file()
        and p.suffix.lower() == ".csv"
        and "__MACOSX" not in p.relative_to(root).parts
        and not p.name.startswith("._")
    ]
    return sorted(files, key=lambda p: p.relative_to(root).as_posix())


def build_dataset(root: Path, tz: str) -> tuple[pd.DataFrame, Manifest]:
    """Lee cada CSV, deduplica por (metric, timestamp) y valida el resultado consolidado.

    - Un archivo que no se puede leer o validar se omite y se registra; solo es error fatal
      que no quede ninguno.
    - Duplicado con el mismo valor: se descarta. Con valor distinto (conflicto): se conserva el
      del archivo que va último en orden de nombre y se cuenta.
    - Los huecos se detectan y se reportan; no se rellenan.
    """
    frames: list[pd.DataFrame] = []
    read: list[str] = []
    skipped: list[SkippedFile] = []
    for path in find_csv_files(root):
        name = path.relative_to(root).as_posix()
        try:
            df = load_wide_csv(path, tz)
            validate_long(df)  # cada archivo por separado: uno malo no contamina al resto
        except (DataValidationError, ValueError, OSError) as exc:
            logger.warning("Se omite %s: %s", name, exc)
            skipped.append(SkippedFile(file=name, reason=str(exc) or type(exc).__name__))
            continue
        frames.append(df.assign(file=name))
        read.append(name)
    if not frames:
        raise DataValidationError(f"Ningún archivo válido en {root} ({len(skipped)} omitidos).")

    # Orden estable por nombre de archivo: así "keep=last" significa "gana el último archivo".
    rows = pd.concat(frames, ignore_index=True)
    exact_duplicates = len(rows) - len(rows.drop_duplicates([*KEY, "value"]))
    distinct = rows.drop_duplicates([*KEY, "value"])
    conflicting_keys = distinct[distinct.duplicated(KEY, keep=False)]
    final = rows.drop_duplicates(KEY, keep="last")
    conflicts = _conflict_examples(conflicting_keys, final)

    final = final[LONG_COLUMNS].sort_values(KEY, kind="stable").reset_index(drop=True)
    validate_long(final)  # la regla "sin duplicados" se aplica al consolidado

    manifest = Manifest(
        files_read=read,
        files_skipped=skipped,
        rows_total=len(rows),
        rows_final=len(final),
        exact_duplicates=exact_duplicates,
        conflicts=conflicting_keys[KEY].drop_duplicates().shape[0],
        conflict_examples=conflicts[:MAX_CONFLICT_EXAMPLES],
        metrics={
            str(metric): _metric_manifest(group.set_index("timestamp")["value"])
            for metric, group in final.groupby("metric", sort=True)
        },
    )
    return final, manifest


def _conflict_examples(conflicting: pd.DataFrame, final: pd.DataFrame) -> list[Conflict]:
    kept = final.set_index(KEY)
    examples = []
    for (metric, ts), group in conflicting.groupby(KEY, sort=True):
        winner = kept.loc[(metric, ts)]
        examples.append(
            Conflict(
                metric=str(metric),
                timestamp=to_datetime(ts),
                values=group["value"].tolist(),
                kept=float(winner["value"]),
                kept_from=str(winner["file"]),
            )
        )
    return examples


def _metric_manifest(s: pd.Series) -> MetricManifest:
    step = infer_step_seconds(s)
    return MetricManifest(
        start=to_datetime(s.index[0]),
        end=to_datetime(s.index[-1]),
        n_points=len(s),
        step_seconds=step,
        gaps=detect_gaps(s, step),
    )
