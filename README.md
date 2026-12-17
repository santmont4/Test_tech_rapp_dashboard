# Disponibilidad de tiendas: dashboard y chatbot

Prueba técnica para Rappi: visualización de la disponibilidad histórica de tiendas y un chatbot
que responde preguntas sobre esos datos. Hoy está listo el **backend** (FastAPI): ingestión,
analítica, algoritmos, API REST, un chatbot por reglas y el **panel web** (React + ECharts).

LINK DE VERCEL DESPLEGADO: https://test-tech-rapp-dashboard-backend.vercel.app/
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

## Chatbot

`POST /api/v1/chat` responde en español preguntas sobre los datos: resumen, mayor caída o
subida, momentos inusuales, tendencia, cambios de ritmo, comparar días, huecos, mejor y peor
día u hora, y qué datos hay. Funciona **por reglas**, sin IA ni claves: cada número de la
respuesta sale de un servicio de análisis y viene en `data`, con el servicio en `source`.

```bash
curl -X POST "http://localhost:8000/api/v1/chat" -H "Content-Type: application/json" \
  -d '{"message":"¿Hubo algo inusual el 10 de febrero?"}'
```

`from` y `to` (opcionales) son el rango visible del dashboard. Un rango en el mensaje tiene
prioridad y, sin ninguno, se usa el último día completo. Límite: 20 preguntas por minuto por
IP y 500 caracteres por mensaje (configurable, ver `backend/.env.example`). Decisiones y
limitaciones en `docs/decisions.md` (35–40).

## Datos

La API sirve `data/availability.parquet`: la consolidación de ~200 CSV exportados del monitor
(11 días, 67.141 puntos cada 10 s). Para regenerarlo, pon los CSV en `data/raw/` (no se
versionan) y corre desde la raíz del repo:

```bash
python backend/scripts/build_dataset.py --input data/raw --output data/availability.parquet
```

El resumen del proceso (archivos, duplicados, conflictos y huecos) queda en
`data/availability.manifest.json`.

## Correr el frontend en local

Requiere Node 22 (o 20.19+) y el backend corriendo en `http://localhost:8000` (sección
anterior).

```bash
cd frontend
npm ci
npm run dev        # http://localhost:5173
```

En desarrollo, Vite redirige `/api` al backend (sin CORS). Para apuntar a otra API, copia
`frontend/.env.example` a `frontend/.env` y define `VITE_PROXY_TARGET` (en desarrollo) o
`VITE_API_URL` (al compilar para producción). En producción, el backend debe permitir el dominio
del frontend en `CORS_ORIGINS` (lista JSON).

```bash
npm run lint && npm run typecheck && npm test && npm run build   # lo mismo que corre el CI
```

El panel tiene cuatro secciones: Visión general (KPIs, gráfico con zoom y calidad de datos),
Variaciones, Comparativas (A vs. B, día vs. día y curva diaria) y Algoritmos. Además, un chat
flotante usa el rango visible. Se puede exportar a CSV y PNG.

## Desplegar en Vercel

Un solo proyecto de Vercel con dos servicios (`vercel.json`, Vercel Services, en beta): `/api/*` y
`/health` van al backend FastAPI (`backend/`) y el resto al panel (`frontend/`). Al compartir dominio
no hace falta `VITE_API_URL` ni CORS. Como Vercel solo empaqueta `backend/`, el build copia
`data/availability.parquet` dentro de esa carpeta (`backend/scripts/vercel_build.py`).

Importa el repo en Vercel con Root Directory en la raíz del repo; cada push a `main` publica en
producción y cada rama tiene su vista previa.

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
frontend/        panel React + Vite + ECharts
```

Contexto completo para desarrollo en `CLAUDE.md`; decisiones en `docs/decisions.md`.
