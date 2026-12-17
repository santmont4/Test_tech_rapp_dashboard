"""ETL offline: carpeta de CSV crudos -> data/availability.parquet + manifiesto JSON.

Uso (desde la raíz del repo):
    python backend/scripts/build_dataset.py --input data/raw --output data/availability.parquet
"""

import argparse
import logging
import sys
from pathlib import Path

from app.services.dataset import build_dataset
from app.services.ingestion import DataValidationError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input", type=Path, required=True, help="carpeta con los CSV")
    parser.add_argument("--output", type=Path, required=True, help="ruta del .parquet")
    parser.add_argument("--tz", default="America/Bogota")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")

    try:
        df, manifest = build_dataset(args.input, args.tz)
    except DataValidationError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    args.output.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(args.output, index=False)
    manifest_path = args.output.with_name(f"{args.output.stem}.manifest.json")
    manifest_path.write_text(manifest.model_dump_json(indent=2) + "\n", encoding="utf-8")

    print(
        f"{len(manifest.files_read)} archivos leídos, {len(manifest.files_skipped)} omitidos; "
        f"{manifest.rows_total} filas -> {manifest.rows_final} "
        f"({manifest.exact_duplicates} duplicados exactos, {manifest.conflicts} conflictos)."
    )
    for metric, info in manifest.metrics.items():
        print(f"{metric}: {info.start} -> {info.end}, paso {info.step_seconds} s, "
              f"{len(info.gaps)} huecos")  # fmt: skip
    print(f"Escrito {args.output} y {manifest_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
