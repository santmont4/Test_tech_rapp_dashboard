# Registro de decisiones (ADR-lite)

Decisiones que el documento de la prueba no fijaba, o que conviene poder explicar.

## Ya definidas por la prueba

- **Cliente-servidor**: React (Vercel) + FastAPI (Railway). Capas `routers → services → repositories → datos`.
- **Sin base de datos**: el CSV se carga en memoria al arrancar, detrás del `Protocol DataRepository`.
- **Formato largo** `(timestamp, metric, value)`: el parser soporta N métricas × M instantes.
- **Serie de nivel (gauge)**: al re-muestrear se toma el último valor del intervalo, nunca la suma.
- **Servicios puros** que devuelven modelos Pydantic, para reutilizarlos como tools del chatbot.

## Tomadas en esta sesión

1. **Ventana de referencia.** El CSV original de 1 h (`AVAILABILITY-data - 2026-02-11T155953.683.csv`)
   vive en `backend/tests/fixtures/AVAILABILITY-data_-_2026-02-11T155953_683.csv`, sin modificar,
   y alimenta los tests con valores de referencia. `.gitattributes` marca `*.csv -text` para que
   git no cambie sus finales de línea.
2. **"Sin columnas de tiempo" se valida en `load_wide_csv`, no en `validate_long`.** El
   DataFrame largo ya no sabe qué encabezados tenía el CSV; el error se lanza donde se conoce.
   `validate_long` cubre vacío, duplicados y negativos.
3. **Columnas desconocidas** (ni meta ni fecha, p. ej. un encabezado de fecha malformado) se
   ignoran con un `WARNING` que las lista, en vez de abortar la carga.
4. **Etiqueta del re-muestreo**: cada intervalo se etiqueta con su inicio (convención de
   pandas). Por eso `/series?granularity=1min` devuelve `from = 10:59:00` aunque el primer dato
   real sea 10:59:40: el punto de las 10:59:00 representa el minuto `[10:59:00, 11:00:00)`.
5. **Intervalos sin datos** al re-muestrear se omiten, no se rellenan (no inventamos datos).
6. **`from`/`to` en las respuestas** = primer y último punto devuelto (rango real tras recortar).
7. **Rango completamente fuera de los datos** → 404 `NO_DATA_IN_RANGE` con
   `details.available_from/available_to`. `from >= to` → 422 `INVALID_RANGE`. Un rango que cae
   en un hueco interno sin datos también da 404.
8. **Validación de parámetros de algoritmos** en el servicio, contra `ALGORITHM_CATALOG`
   (fuente única para la UI, la API y el futuro chatbot). Los errores de validación de FastAPI
   (tipos, `max_points`, `top`, granularidad) se mapean también a `INVALID_PARAMETER`.
9. **Rangos de parámetros** que elegí: `window_points` 2–360; `sensitivity` 1,5–6 (dado);
   `horizon_points` 1–360; `threshold_sigma` 1–10; `drift_sigma` 0–3; `min_gap_points` 1–60.
10. **Anomalías con MAD = 0**: se usa `(delta − media) / desviación estándar`. El método
    usado se informa en `params.scale` (`mad`, `std` o `none`).
11. **Eventos de anomalías**: anomalías en posiciones consecutivas forman un evento;
    `net_change` es la suma de sus variaciones.
12. **CUSUM**: el z robusto usa la misma escala que las anomalías (`0,6745·(x−mediana)/MAD`),
    con la misma caída a desviación estándar. El timestamp es el del aviso, no el del cambio real.
    **Un aviso por episodio** (decidido por Tago): tras cada alarma se reinicia el acumulador,
    pero solo se emite un aviso si la dirección cambió respecto al último (aceleración ↔
    desaceleración). Antes avisaba cada `min_gap_points` puntos mientras durara el régimen
    (19 avisos en la ventana de referencia; ahora 8, alternados). Limitación: dos episodios de
    la misma dirección separados por un tramo normal se reportan como uno.
13. **Tendencia**: la banda es ±1,96 × desviación estándar de los residuos (`ddof=2`); no
    incluye la incertidumbre de la propia recta. Con menos de 3 puntos → 404 con mensaje claro.
14. **`std` del resumen** con un solo punto → `null`. Todo porcentaje con denominador 0 → `null`.
15. **Errores no controlados** → 500 `INTERNAL_ERROR` con la misma forma JSON.
16. **Python**: local 3.13 (la máquina no tiene 3.12); el despliegue declara 3.12
    (`backend/.python-version`) y el CI prueba 3.12 y 3.13.
17. **Tests del repositorio** en `tests/test_repository.py` (archivo extra a la estructura pedida).
18. **Helpers de routers** (`get_repository`, rango, métrica) en `app/routers/deps.py` (archivo
    extra), para no repetir la lógica en cada endpoint.

## Dataset completo (sesión 2, `feat/dataset-etl`)

19. **Fuente**: todos los CSV de `ZIP_DISP_TIEND` (201 archivos; 197 contenidos distintos). La
    carpeta "zip de disponibilidad de tiendas" ya no existía al comparar, así que no hubo nada
    que contrastar; el CSV de referencia es idéntico byte a byte al de `ZIP_DISP_TIEND`.
20. **ETL offline** (`backend/scripts/build_dataset.py` → `app/services/dataset.py`): la lógica
    vive en `services/` para poder testearla; el script solo maneja argumentos y escritura.
    La API carga **solo** `data/availability.parquet`; los CSV crudos van en `data/raw/` (ignorado).
21. **Validación por archivo y por consolidado**: cada CSV pasa `load_wide_csv` + `validate_long`
    por separado (uno inválido se omite con su motivo en el manifiesto); luego se deduplica y el
    consolidado vuelve a pasar `validate_long` (la regla "sin duplicados" se aplica ahí).
22. **Deduplicación**: duplicado exacto (misma métrica, fecha y valor) se descarta; si el valor
    difiere gana el archivo que va último en orden de nombre (orden lexicográfico de la ruta
    relativa, p. ej. `(10)` antes que `(2)`). En los datos reales hay 0 conflictos, así que la
    regla no afecta el resultado.
23. **Huecos**: diferencia entre puntos consecutivos > 1,5 × paso típico (mediana). No se
    rellenan ni interpolan. `/series` los calcula sobre los datos crudos del rango pedido con el
    paso de toda la métrica (un rango corto no basta para estimarlo). Un hueco que empieza antes
    del rango pedido no se reporta.
24. **Manifiesto determinista**: sin fecha de generación, para que regenerarlo sin cambios en
    los datos no produzca diffs.
25. **Selección del repositorio por extensión** de `DATA_PATH` (`build_repository`): `.parquet`
    → `ParquetRepository`, otro → `CsvRepository`. Ambos heredan de `InMemoryRepository`.
26. **Versiones**: pins exactos (`==`) en `pyproject.toml`; `backend/requirements.lock` con las
    transitivas de ejecución resueltas por `uv pip compile` para Linux x86_64 + Python 3.12 (el
    destino de Railway). No incluye el extra `dev`.
27. **Eliminado** `TimeRange` de `schemas/common.py`: no lo usaba nadie.
