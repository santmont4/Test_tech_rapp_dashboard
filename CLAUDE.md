# CLAUDE.md

Prueba técnica para Rappi: app web con (1) dashboard de la disponibilidad histórica de tiendas y
(2) chatbot semántico que responde preguntas sobre esos datos. Tago debe poder explicar cada
decisión en una presentación: preferir soluciones simples y explícitas.

## Estado por fases

- [x] Fase 0: repo y andamiaje
- [x] Fase 1: capa de datos y servicios
- [x] Fase 2: API REST `/api/v1`
- [x] Dataset completo: ETL offline de ~200 CSV a Parquet (rama `feat/dataset-etl`)
- [x] Análisis multi-día: curva diaria, anomalías por horario, calidad y día vs. día
  (rama `feat/multi-day-analysis`)
- [x] Fase 3: chatbot por reglas (sin LLM), `POST /api/v1/chat` (rama `feat/rule-chatbot`)
- [x] Fase 4: frontend React + Vite + TS + ECharts en `frontend/` (rama `feat/frontend`)
- [ ] Fase 5: despliegue (Vercel + Railway)

## Arquitectura

- Frontend: React 19 + Vite + TS + ECharts (módulos sueltos), CSS propio con los tokens de
  `docs/design.md`, sin router ni librería de datos (`src/lib/useApi.ts`). Todo dato sale de
  `src/api/client.ts`; el frontend no calcula estadísticas (decisiones 41–45). → Vercel.
- Backend: Python 3.12 + FastAPI + pandas + numpy + pyarrow → Railway. Sin BD: el Parquet
  consolidado se carga en memoria al arrancar detrás de `DataRepository`
  (`app/repositories/base.py`). `ParquetRepository` y `CsvRepository` heredan de
  `InMemoryRepository`; `build_repository` elige por extensión de `DATA_PATH`.
- Datos: los CSV crudos (`data/raw/`, no versionados) se consolidan **offline** con
  `backend/scripts/build_dataset.py` en `data/availability.parquet` + `availability.manifest.json`
  (versionados). La API nunca lee los CSV crudos.
- Capas, dependencias solo hacia abajo: `routers → services → repositories → datos`.
- `services/` son **funciones puras**: reciben `pd.Series`/DataFrames y devuelven modelos
  Pydantic (nunca DataFrames). Se reutilizarán tal cual como tools del chatbot.
- El repositorio se crea en el `lifespan` (`app/main.py`) y se inyecta con
  `Depends(get_repository)` (`app/routers/deps.py`); en tests se sustituye con `dependency_overrides`.
- Parámetros de algoritmos: fuente única `ALGORITHM_CATALOG` (`app/services/algorithms.py`).
- **Huecos**: nunca se rellenan. Toda variación entre puntos se calcula con `split_deltas`
  (`services/series.py`), que excluye las que cruzan un hueco y las devuelve en `quality`.
- **Tamaño de respuesta**: ninguna respuesta pasa de `MAX_RESPONSE_POINTS` (1.000) puntos: LTTB en
  `/series` y `/deltas`, `coarsen` (sube la granularidad) en `/analysis/*`. Los algoritmos, sin
  rango, analizan el último día completo; los `params` del resultado dicen qué se usó.
- **Multi-día**: `services/multiday.py` (curva diaria, día vs. día), `services/quality.py`
  (`DataQualityReport`: huecos nocturnos/cortos, cobertura, variaciones excluidas; un solo
  objeto para dashboard y chat) y `seasonal_anomalies` (z robusto por franja horaria contra los
  otros días). Endpoints: `/daily-profile`, `/quality`, `/compare/days`,
  `/analysis/seasonal-anomalies`.
- **Chatbot por reglas** (`services/chat_nlu.py` + `services/chatbot.py`, decisiones 35–40):
  normaliza, puntúa intenciones por palabras clave (con `difflib` para errores leves), extrae
  fechas y horas, y responde **solo** con números de los servicios (`data` + `source`). Rango:
  mensaje > visible > último día completo. Rate limit por IP en memoria (`app/rate_limit.py`).
  Para una intención nueva: palabras en `_KEYWORDS`, un handler en `HANDLERS`, sugerencias y
  casos en la tabla de `tests/test_chatbot.py`.
- Errores: `{"error": {"code", "message", "details"}}`; códigos `INVALID_RANGE`,
  `METRIC_NOT_FOUND`, `NO_DATA_IN_RANGE`, `INVALID_PARAMETER`, `INTERNAL_ERROR` (`app/errors.py`).

## Comandos del frontend (desde `frontend/`)

```bash
npm ci && npm run dev                      # http://localhost:5173, proxy /api -> :8000
npm run lint && npm run typecheck && npm test && npm run build
```

## Comandos (desde `backend/`)

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
ruff check . && ruff format --check .
pytest -q --cov=app
uvicorn app.main:app --reload      # docs en http://localhost:8000/docs
```

Regenerar el dataset (desde la raíz del repo, con los CSV en `data/raw/`):

```bash
python backend/scripts/build_dataset.py --input data/raw --output data/availability.parquet
```

Versiones: pins exactos en `backend/pyproject.toml`; `backend/requirements.lock` (Linux, 3.12)
se regenera con el comando que figura en su cabecera.

Configuración solo por variables de entorno (ver `backend/.env.example`): `ENV`, `DATA_PATH`,
`TIMEZONE`, `CORS_ORIGINS` (JSON), `MAX_POINTS_RESPONSE`, `CHAT_RATE_LIMIT`,
`CHAT_RATE_WINDOW_SECONDS`, `CHAT_MAX_MESSAGE_CHARS`.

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

Dataset completo (`data/availability.parquet`, ver `data/availability.manifest.json`):

- 201 CSV exportados del monitor (ventanas de ~1 h solapadas 3 puntos, algunas parciales);
  una sola métrica, `synthetic_monitoring_visible_stores`.
- 69.128 filas leídas → 67.141 puntos únicos; 1.987 duplicados exactos; 0 conflictos.
- Del 2026-02-01 06:11:20 al 2026-02-11 15:00:00 (UTC−5), paso 10 s.
- 17 huecos: uno cada noche ~00:06 → 06:11 (~6 h; el monitor no cubre la madrugada) y varios
  cortos (1–60 min). Se reportan, no se rellenan.

Formato de cada CSV (ventana de referencia en `backend/tests/fixtures/`, 1 h, 363 puntos):

- Una fila por métrica (plot `NOW`) en formato **ancho**: columnas 5+ son instantes; la celda es
  el conteo agregado de tiendas visibles.
- Meta: `Plot name`, `metric (sf_metric)`, `Value Prefix`, `Value Suffix` (las dos últimas vacías).
- Encabezado de tiempo: `Fri Feb 06 2026 10:59:40 GMT-0500 (hora estándar de Colombia)`.
- Valores de referencia (2026-02-06 10:59:40 → 12:00:00): primero 2.749.152; último 3.487.039;
  máx 3.496.699 (11:56:30); media ≈ 3.271.103,01; mayor subida +14.647 (11:01:40); mayor caída
  −10.604 (11:56:40); 81 de 362 intervalos caen. Los tests con estos valores usan el CSV de fixtures.

Para todo el dataset:

- Es un **nivel (gauge)**: re-muestrear con el último valor, nunca sumar.
- No hay dimensiones (tienda, ciudad, vertical). El esquema puede ganarlas sin romper la API.

## Próximas fases (no bloquear)

- **Fase 5**: Vercel (front) + Railway (API), CORS con lista blanca, `/health` como health check.
