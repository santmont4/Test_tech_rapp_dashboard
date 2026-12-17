"""Build de Vercel: copia el dataset dentro de backend/ (solo esa carpeta se empaqueta)."""

import shutil
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
FILES = ("availability.parquet", "availability.manifest.json")

if __name__ == "__main__":
    (BACKEND / "data").mkdir(exist_ok=True)
    for name in FILES:
        shutil.copy2(BACKEND.parent / "data" / name, BACKEND / "data" / name)
    print(f"Dataset copiado en {BACKEND / 'data'}")
