# CLAUDE.md

Prueba técnica para Rappi: app web con (1) dashboard de la disponibilidad histórica de tiendas y
(2) chatbot semántico que responde preguntas sobre esos datos. Tago debe poder explicar cada
decisión en una presentación: preferir soluciones simples y explícitas.

## Estado por fases

- [x] Fase 0: repo y andamiaje
- [x] Fase 1: capa de datos y servicios
- [x] Fase 2: API REST `/api/v1`
- [ ] Fase 3: chat (LLM con tool calling)
- [ ] Fase 4: frontend
- [ ] Fase 5: despliegue (Vercel + Railway)

## Arquitectura

- Frontend (Fase 4): React 18 + Vite + TS, Tailwind + shadcn/ui, TanStack Query, Recharts → Vercel.
- Backend: Python 3.12 + FastAPI + pandas + numpy → Railway. Sin BD: el CSV se carga en memoria
  al arrancar detrás de `DataRepository` (`app/repositories/base.py`).
- Capas, dependencias solo hacia abajo: `routers → services → repositories → datos`.
- `services/` son **funciones puras**: reciben `pd.Series`/DataFrames y devuelven modelos
  Pydantic (nunca DataFrames). Se reutilizarán tal cual como tools del chatbot.
- El repositorio se crea en el `lifespan` (`app/main.py`) y se inyecta con
  `Depends(get_repository)` (`app/routers/deps.py`); en tests se sustituye con `dependency_overrides`.
- Parámetros de algoritmos: fuente única `ALGORITHM_CATALOG` (`app/services/algorithms.py`).
- Errores: `{"error": {"code", "message", "details"}}`; códigos `INVALID_RANGE`,
  `METRIC_NOT_FOUND`, `NO_DATA_IN_RANGE`, `INVALID_PARAMETER`, `INTERNAL_ERROR` (`app/errors.py`).

## Comandos (desde `backend/`)

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
ruff check . && ruff format --check .
pytest -q --cov=app
uvicorn app.main:app --reload      # docs en http://localhost:8000/docs
```

Configuración solo por variables de entorno (ver `backend/.env.example`): `ENV`, `DATA_PATH`,
`TIMEZONE`, `CORS_ORIGINS` (JSON), `MAX_POINTS_RESPONSE`.

## Convenciones

- Código en inglés; docstrings y comentarios cortos en español explicando el *por qué*.
- Textos al usuario final (errores de la API, catálogo de algoritmos) en español claro.
- Decisión no definida → la opción más simple, anotada en `docs/decisions.md`. No inventar requisitos.
- Rama de trabajo, commits pequeños Conventional Commits (`feat:`, `test:`, `chore:`, `docs:`).
  Nada de `push --force` ni push a `main`.
- Tests primero en ingestión, series, analítica y algoritmos.
- Type hints en todo; `ruff check` y `ruff format --check` en verde (line-length 100, E,F,I,B,UP).
- Sin dependencias nuevas sin consultar. Sin secretos en el repo (`.env` ignorado).
- **Nunca modificar el CSV original.** Nunca generar datos falsos.

## Hechos sobre los datos

`data/AVAILABILITY-data_-_2026-02-11T155953_683.csv`:

- Una sola fila (métrica `synthetic_monitoring_visible_stores`, plot `NOW`) en formato **ancho**:
  columnas 5+ son instantes; la celda es el conteo agregado de tiendas visibles.
- Meta: `Plot name`, `metric (sf_metric)`, `Value Prefix`, `Value Suffix` (las dos últimas vacías).
- Encabezado de tiempo: `Fri Feb 06 2026 10:59:40 GMT-0500 (hora estándar de Colombia)`.
- 363 puntos cada 10 s, de 2026-02-06 10:59:40 a 12:00:00 (UTC−5).
- Primero 2.749.152; último 3.487.039; máx 3.496.699 (11:56:30); media ≈ 3.271.103,01.
- Mayor subida +14.647 (11:01:40); mayor caída −10.604 (11:56:40); 81 de 362 intervalos caen.
- Es un **nivel (gauge)**: re-muestrear con el último valor, nunca sumar.
- No hay dimensiones (tienda, ciudad, vertical). El esquema puede ganarlas sin romper la API.
- La carpeta local de la prueba tiene ~200 CSV similares; hoy solo se usa este.

## Próximas fases (no bloquear)

- **Fase 3**: `app/llm/` con `tools.py` (envoltorios de `compute_summary`, `resample_series`,
  `compare_periods`, `detect_anomalies`, `top_changes`), `orchestrator.py` (tool calling con el
  SDK de Anthropic, modelo por `LLM_MODEL`), `prompts.py` (citar solo números de los tools; ante
  preguntas por tienda, "ese dato no existe"). `POST /api/v1/chat` con SSE y rate limit
  (agregar `anthropic` y `slowapi`). El cliente envía rango y granularidad activos.
- **Fase 4**: KPIs, línea de tiempo con zoom, barras de variación, tabla de mayores cambios,
  comparativa A vs B, panel de algoritmos de un click (usa `/analysis/catalog`) y chat.
- **Fase 5**: Vercel (front) + Railway (API), CORS con lista blanca, `/health` como health check.
