# Disponibilidad de tiendas: dashboard y chatbot

Prueba técnica para Rappi: visualización de la disponibilidad histórica de tiendas y un chatbot
que responde preguntas sobre esos datos. Hoy está listo el **backend** (FastAPI): ingestión
del CSV, analítica, algoritmos y API REST. El frontend y el chat vienen en fases siguientes.

## Correr el backend

Requiere Python 3.12 o superior (el despliegue usa 3.12).

```bash
cd backend
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
uvicorn app.main:app --reload
```

- Documentación interactiva: http://localhost:8000/docs
- Configuración opcional: copia `backend/.env.example` a `backend/.env`.

```bash
curl "http://localhost:8000/health"
curl "http://localhost:8000/api/v1/summary"
curl "http://localhost:8000/api/v1/series?granularity=1min"
curl -X POST "http://localhost:8000/api/v1/analysis/anomalies" \
  -H "Content-Type: application/json" -d '{"sensitivity":3.5}'
curl "http://localhost:8000/api/v1/quality"          # huecos y cobertura por día
curl "http://localhost:8000/api/v1/daily-profile"    # días superpuestos por hora
curl -X POST "http://localhost:8000/api/v1/compare/days" \
  -H "Content-Type: application/json" -d '{"day_a":"2026-02-03","day_b":"2026-02-10"}'
```

## Datos

La API sirve `data/availability.parquet`: la consolidación de ~200 CSV exportados del monitor
(11 días, 67.141 puntos cada 10 s). Para regenerarlo, pon los CSV en `data/raw/` (no se
versionan) y corre desde la raíz del repo:

```bash
python backend/scripts/build_dataset.py --input data/raw --output data/availability.parquet
```

El resumen del proceso (archivos, duplicados, conflictos y huecos) queda en
`data/availability.manifest.json`.

## Tests y lint

```bash
cd backend
ruff check . && ruff format --check .
pytest -q --cov=app
```

## Estructura

```
backend/app/
  routers/       endpoints HTTP (/health, /api/v1/...)
  services/      lógica pura: ingestión, series, analítica, algoritmos
  repositories/  acceso a datos (hoy Parquet en memoria)
  schemas/       modelos Pydantic de entrada/salida
data/            dataset consolidado (Parquet) y su manifiesto
backend/scripts/ ETL offline de los CSV crudos
docs/            decisiones de diseño
frontend/        (Fase 4)
```

Contexto completo para desarrollo en `CLAUDE.md`; decisiones en `docs/decisions.md`.
