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

## Huecos y tamaño de respuesta (sesión 3, `feat/gap-aware-analytics`)

28. **Variaciones que cruzan un hueco se excluyen de todo cálculo de variación** (decidido por
    Tago). Criterio: si entre dos puntos consecutivos pasan más de 1,5 × el paso típico (el mismo
    criterio de hueco del ETL), su diferencia no es un cambio ocurrido en un paso, sino "último
    antes − primero después" de una pausa del monitor. Sin esta regla, la mayor caída del dataset
    era −1.134.935 a las 06:11:20 del 5-feb (el salto sobre la noche), y los huecos dominaban las
    anomalías. Implementación única: `split_deltas` (`services/series.py`).
    - Afecta: conteos de subidas/bajadas/planos del resumen, `interval_changes`/`top_changes`,
      `/deltas`, anomalías (z robusto y agrupación en eventos: un hueco corta el evento) y CUSUM
      (el acumulador se reinicia tras un hueco).
    - No afecta: `abs_change`/`pct_change` del periodo (son primer vs. último valor, un nivel),
      min/máx/media, la tendencia lineal y la media móvil (trabajan sobre niveles, no variaciones).
    - **No se borran en silencio**: cada respuesta que usa variaciones trae
      `quality: {excluded_intervals, excluded: [{start, end, duration_seconds, delta}]}`
      (`Summary`, `/changes`, `/deltas`, anomalías y cambios de ritmo).
    - En una serie re-muestreada el paso es la granularidad, así que los huecos menores que un
      intervalo desaparecen solos al agrupar.
29. **Rango por defecto de los algoritmos: el último día calendario completo** (zona de los
    datos). Un día está completo si los datos llegan a su último paso (23:59:50 con paso 10 s).
    Hoy es el 2026-02-10. Si no hay ningún día completo (p. ej. la ventana de 1 h de los tests),
    se usa todo el rango. Solo aplica a `/analysis/*`; `/series`, `/summary` y `/changes` siguen
    usando todo el rango por defecto.
30. **Tope de ~1.000 puntos por respuesta** (`MAX_RESPONSE_POINTS`).
    - `/series` y `/deltas`: LTTB con `max_points` entre 10 y **1.000** (antes 2.000).
    - `/analysis/*`: si la serie a la granularidad pedida supera 1.000 puntos, se sube a la
      siguiente granularidad (`coarsen`). Se agregaron `30min` y `1h` a las granularidades para
      cubrir el dataset completo (11 días a 10 min serían ~1.600 puntos). Más allá de ~41 días
      ni `1h` alcanza: anotado como `shortcut` en el código.
    - Cada resultado de algoritmo informa en `params` el `from`, `to` y `granularity` realmente
      usados, para que la UI muestre qué se analizó.

## Análisis multi-día (sesión 4, `feat/multi-day-analysis`)

Todo se apoya en los servicios que ya existían (`coarsen`, `resample_series`, `detect_gaps`,
`split_deltas`, `compare_periods`, `_check_params`). Los endpoints solo cargan la serie y llaman
a un servicio. Módulos nuevos: `services/multiday.py` (curva diaria y día vs. día),
`services/quality.py` (calidad de datos) y el algoritmo `seasonal_anomalies` en
`services/algorithms.py`.

31. **Curva diaria** (`GET /api/v1/daily-profile`). Cada día se agrupa por su fecha local y cada
    punto lleva `second_of_day` (segundos desde la medianoche), el eje X común para superponer
    los días.
    - Granularidad automática: la pedida es la mínima y `coarsen` la sube hasta que el **total**
      de puntos de todos los días quepa en 1.000. Para eso se agregó `15min` a las
      granularidades: los 11 días a 10 min dan ~1.070 puntos y a 30 min la curva queda muy
      gruesa. A 15 min son 765. Efecto colateral: `/analysis/*` sobre todo el rango pasa de
      `30min` a `15min`.
    - Huecos: se calculan sobre los datos crudos y cada día lista los que lo tocan. No se
      insertan nulls (mismo criterio que `/series`); la UI corta la línea con esa lista.
    - Limitación: supone días de 24 h (Bogotá no tiene horario de verano). Está anotado como
      `shortcut` en el código.
32. **Anomalías contra el mismo horario** (`POST /api/v1/analysis/seasonal-anomalies`, en el
    catálogo como "Inusual para su horario").
    - Cada punto del rango (por defecto, el último día completo, como los demás algoritmos) se
      compara con la misma franja horaria de los **otros** días. El propio día no se usa como
      referencia: una caída larga se diluiría en su propia mediana.
    - Se trabaja sobre niveles, no sobre variaciones. La serie es muy estacional (13 mil
      tiendas a las 6 h, ~6 M a las 15 h), así que comparar niveles por horario es lo que
      responde "¿esto es normal a esta hora?". Al no usar variaciones, no cruza huecos.
    - Lo esperado es la **mediana** de la franja. La escala es la mediana de |día − mediana de
      los demás días| (dejando fuera cada día), medida en la franja y sus 2 vecinas a cada lado.
      Por qué: con ~10 días, la MAD de una sola franja es muy inestable. Además, medirla contra
      la mediana que incluye al propio día la subestima (el día mediano aporta un 0), y un test
      sintético con ruido puro daba falsos positivos. Con la versión que deja fuera cada día,
      ese test da cero.
    - Umbral: |z| > `sensitivity` (por defecto 3,5, el mismo criterio que "Momentos
      inusuales"). La respuesta trae la banda `lower`/`upper` de cada punto para dibujarla.
    - Días de referencia: se informa `reference_days` (días distintos usados) y, por punto,
      `n_reference_days`. Una franja con **menos de 3** días no se puntúa (`score: null`, se
      cuenta en `unscored_points`). Con **menos de 5** días en total, `warning` lo dice.
    - Limitaciones: mezcla días de semana y fines de semana (los domingos tienen ~15–20 %
      menos tiendas a la misma hora). Esto agranda la escala y le resta sensibilidad: la caída
      real del 10-feb (−68 %) da z ≈ −4, no −20. Con más semanas de datos convendría comparar
      solo contra el mismo día de la semana.
33. **Indicador de calidad de datos** (`GET /api/v1/quality`, `DataQualityReport`). Es un solo
    objeto para el rango y para cada día: `n_points`, `coverage_pct`, `n_gaps`,
    `n_night_gaps`, `n_short_gaps`, `gap_seconds` y `excluded_changes`, más la lista de huecos
    con su tipo y la variación excluida.
    - Hueco **nocturno**: dura 1 h o más y toca la franja 00:00–06:00. Todo lo demás es
      **corto**. Con esta regla, el hueco de 59,7 min a las 19:00 del 8-feb es corto. Es la
      opción más simple que separa "el monitor no corre de madrugada" de "el monitor falló".
    - **Cobertura** = puntos × paso / duración del periodo, con tope de 100 %. El periodo es
      el rango pedido; sin rango, va del primer punto al último. Un día del periodo sin ningún
      punto aparece con 0 %. Cada hueco se cuenta en el día en que empieza.
    - `excluded_changes` coincide con `n_gaps`: en la serie cruda cada hueco excluye
      exactamente una variación (`split_deltas`). Se informa aparte porque responde otra
      pregunta ("¿cuántas variaciones no entraron en los cálculos?").
34. **Comparativas sobre los mismos servicios.**
    - Periodo A vs. B (`POST /compare`): `Comparison` suma `data_quality_a`/`data_quality_b`
      (el mismo `QualityStats`) y `warnings`. Se avisa si las coberturas difieren en más de 10
      puntos porcentuales. El cambio es aditivo: no se quitó ningún campo.
    - Día vs. día (`POST /api/v1/compare/days`): `comparison` es `compare_periods` sobre los
      dos días completos. `aligned` compara solo las franjas horarias (5 min por defecto) que
      tienen **ambos** días, porque una madrugada sin datos en uno solo sesgaría la media. Por
      ejemplo, el 1-feb arranca a las 06:11 y el 8-feb no: sin alinear, −9,3 %; alineado,
      −6,5 %. Si las franjas no coinciden, se avisa en `warnings`.

## Chatbot por reglas (sesión 5, `feat/rule-chatbot`)

35. **Chatbot por reglas, no LLM** (decidido por Tago). `POST /api/v1/chat` entiende la pregunta
    con reglas (`services/chat_nlu.py`) y responde llamando a los servicios existentes
    (`services/chatbot.py`). Por qué:
    - **Determinista y testeable**: la misma pregunta da siempre la misma intención, el mismo
      rango y el mismo texto. Hay una tabla de 53 preguntas con su intención esperada.
    - **Sin costo, sin claves y sin APIs externas**: no hay secretos que gestionar ni llamadas
      que puedan fallar o costar dinero.
    - **No puede inventar números**: el módulo no calcula ninguna cifra. Cada número del texto
      sale de un servicio y queda en `data`, con el servicio en `source`. Un test lo verifica:
      extrae todos los números de las respuestas y exige que estén en `data`.
    - **Auditable**: cada respuesta dice qué rango usó y de dónde salen sus números, y el log
      registra la intención y los puntajes.
    - Reemplaza el plan anterior de Fase 3 (LLM con tool calling). Los servicios siguen siendo
      funciones puras, así que un LLM podría usarlos más adelante como herramientas.
36. **Cómo entiende el texto.**
    - Normaliza el mensaje: minúsculas, sin tildes y sin signos.
    - Cada intención tiene palabras clave y sinónimos. Una frase de varias palabras suma 2 y
      cada palabra del mensaje que coincide suma 1, una sola vez. Las palabras fuera de alcance
      (ventas, ciudad, pedidos…) se multiplican por 3 para ganarle a todo lo demás.
    - **Errores leves**: `difflib.SequenceMatcher` con un parecido de 0,85 o más, solo entre
      palabras de 5 letras o más. Una palabra que ya es clave exacta de otra intención no se
      compara "a ojo": así "caída" no se confunde con "calidad" ni "cada" con "caída".
    - **Empate** entre dos intenciones: pide aclarar con botones. **Ninguna coincidencia**:
      dice "No estoy seguro de haber entendido" y muestra botones. Un saludo no compite con una
      pregunta real.
37. **Entidades y rango.**
    - **Fechas**: «10 de febrero», «10 feb 2026», «10/02», «2026-02-10» y «el día 9». También
      «el 3 y el 10 de febrero», que son dos días para comparar, y «del 3 al 5» o «entre el 3 y
      el 5», que son un rango.
    - **Fechas relativas**: como los datos son históricos, «hoy» es el último día con datos,
      «ayer» el anterior, y «el domingo» el domingo más reciente con datos. La respuesta lo
      aclara en una nota.
    - **Horas**: «a las 3 pm», «a las 15:30», «a las 10 de la noche», «entre 15:20 y 16:35» y
      «de 3 a 5 pm». Una sola hora se toma como una ventana de 1 h.
    - **Prioridad del rango**: el del mensaje, luego el visible en el dashboard y, si no hay
      ninguno, el último día completo (igual que `/analysis/*`). Todo va en hora de Bogotá.
      Cada respuesta con números termina con «Rango usado (…): de … a …».
38. **Respuestas honestas.**
    - Si el rango tiene huecos, la respuesta lo dice (cuántos, de madrugada y cortos) y aclara
      que no se rellenan.
    - La tendencia siempre se marca como orientativa.
    - Las anomalías combinan `seasonal_anomalies` (contra la misma hora en otros días) y
      `detect_anomalies` (saltos bruscos). Se agrupan en episodios de tramos seguidos y se
      describe el más largo. Así, en el 10-feb sale la caída de la tarde y no el borde de
      medianoche, aunque ese borde tenga el z más alto. La respuesta advierte que inusual no
      es lo mismo que un problema y que la referencia mezcla días de semana y fines de semana.
    - Sobre los huecos, la causa **no se conoce** y así se dice.
    - La métrica se describe "por su nombre", aclarando que su definición exacta no está
      confirmada.
    - **Mejor y peor día**: se elige por el promedio (`compute_summary` de cada día). Se dejan
      fuera los días cuyos datos no llegan a las 23:00 (el 11-feb). Con un rango de un solo
      día, se usa todo el dataset y se dice.
    - **Fuera de alcance**: el dataset solo tiene el total de tiendas visibles, sin tienda,
      ciudad, vertical, ventas ni pedidos.
39. **Seguridad y trazabilidad (RNF6 y RNF8).**
    - **Rate limit en memoria por IP** con ventana deslizante. Se configura con
      `CHAT_RATE_LIMIT` (por defecto 20) y `CHAT_RATE_WINDOW_SECONDS` (60). Al pasarse responde
      429 `RATE_LIMITED`, con un mensaje claro y el encabezado `Retry-After`.
      - Es por proceso: con varias réplicas habría que pasarlo a Redis (anotado como `shortcut`).
      - La IP es `request.client.host`. Detrás de un proxy hay que arrancar uvicorn con
        `--proxy-headers`; no se confía en `X-Forwarded-For` a mano, porque se podría falsificar
        para saltarse el límite.
    - **Largo del mensaje**: `CHAT_MAX_MESSAGE_CHARS` (500) se valida en el router y da 422
      con un mensaje amable. El esquema tiene además un tope fijo de 5.000 caracteres.
    - **Validación con Pydantic** (`ChatRequest`).
    - **Errores esperados** (por ejemplo, un rango sin datos): se responden con amabilidad
      (`found: false`, con el rango disponible) y se registran como `warning`. Los errores
      inesperados pasan al manejador global, que los registra y devuelve `INTERNAL_ERROR`.
    - **Log**: registra la intención, los puntajes y el largo del mensaje. No guarda el texto,
      porque podría contener datos personales.
40. **Limitaciones.**
    - Solo entiende su lista de intenciones. No razona libremente, no encadena preguntas ni
      recuerda la conversación.
    - Varias preguntas en un mensaje dan un empate (pide aclarar) o la intención con más
      puntaje.
    - Fechas: no entiende «la semana pasada» ni «el domingo anterior». Una hora aplicada a un
      rango de varios días se ignora.
    - «las 3» se lee como hora aun cuando son «las 3 mayores caídas».
    - Los sinónimos son una lista fija: lo que no esté ahí no se reconoce.

## Frontend (sesión 6, `feat/frontend`)

41. **Stack: React + Vite + TypeScript + ECharts, sin más librerías de runtime.** Solo hay 3
    dependencias de producción: `react`, `react-dom` y `echarts`.
    - **ECharts** (pedido para esta fase) en lugar de Recharts, que era el plan anterior. Trae
      de fábrica el zoom (`dataZoom`), el área con degradado, la exportación a imagen
      (`saveAsImage`), las franjas para los huecos (`markArea`) y las líneas de los cambios de
      ritmo (`markLine`). Se importan solo los módulos que se usan (`echarts/core`): unos
      290 KB con gzip, la mayor parte del bundle.
    - **Sin Tailwind, shadcn/ui ni TanStack Query.** Los tokens de `docs/design.md` caben en
      un CSS de unas 250 líneas. Para pedir datos basta un hook de unas 30 líneas (`useApi`),
      que cancela el pedido anterior con `AbortController`. No hace falta caché: cada vista
      pide lo suyo y la API responde rápido.
    - **Sin router**: las secciones cambian con el estado de la app. Es un panel de una sola
      pantalla.
    - **Para desarrollar**: Vite, TypeScript estricto, ESLint (con `typescript-eslint` y
      `react-hooks`) y Vitest.
42. **El frontend no calcula estadísticas.** Cada número sale de la API. El frontend solo da
    formato (miles con punto, % con coma, hora de Bogotá), ordena la tabla de mayores cambios,
    colorea las barras según su signo y corta las líneas en los huecos (`withGapBreaks`). Para
    cortar, inserta un null entre dos puntos cuando un hueco de la API cubre al menos la mitad
    de ese tramo: así no inventa valores y funciona también con datos re-muestreados o
    reducidos con LTTB.
43. **Rango global compartido.**
    - La barra de filtros (rango y granularidad) define un solo rango que usan todas las
      pantallas y que el chat envía con cada pregunta (`from` y `to`).
    - Rangos predefinidos: último día completo (por defecto, igual que los algoritmos),
      últimas 24 h, un día, todo y personalizado. Se calculan a partir de `/metrics`.
    - Al hacer zoom en el gráfico, el botón «Usar el zoom como rango» lo convierte en el rango
      global. Es un botón y no algo automático para no disparar pedidos con cada movimiento
      del zoom.
    - Las fechas viajan sin offset y la API las interpreta en hora de Bogotá. Al mostrarlas se
      convierten con UTC−5 fijo (Bogotá no tiene horario de verano), sin depender de la zona
      del navegador.
44. **URL de la API**: `VITE_API_URL` al compilar. En desarrollo va vacía y el proxy de Vite
    manda `/api` y `/health` al backend local (`VITE_PROXY_TARGET`, por defecto
    `http://localhost:8000`), así que no hace falta CORS. En producción, el backend debe
    incluir el dominio del frontend en `CORS_ORIGINS`; hay tests de que solo esos orígenes
    reciben las cabeceras CORS.
45. **Accesibilidad, estados y limitaciones visibles.**
    - Contraste AA con los tokens de `design.md`, y el color nunca es la única señal: las
      variaciones llevan flecha y signo.
    - Foco visible, `aria-label` en gráficos y botones de solo ícono, tablas con `aria-sort`,
      y `prefers-reduced-motion` respetado.
    - Cada bloque tiene estado de carga, de error (con el `message` en español de la API) y de
      vacío.
    - Un aviso arriba recuerda los huecos de madrugada, que la definición de la métrica no
      está confirmada y que no hay detalle por tienda.
    - Chat: los 429 se muestran como «Vas muy rápido: …» con el tiempo de espera, y los «no
      sé» con borde punteado.
    - **Limitaciones**:
      - La vista móvil (menú superpuesto y KPIs en 2 × 2) está hecha con CSS, pero no se
        probó en un dispositivo real.
      - En la curva diaria, los puntos sueltos antes del corte nocturno (00:00–00:06) quedan
        aislados entre huecos y no se ven como línea.
      - No hay pruebas de componentes, solo de formato y del cliente de la API.
    - De paso se corrigió en el backend el aviso de la tendencia, que aún decía «ventana de
      cerca de 1 hora» (venía de cuando solo existía la ventana de referencia).

46. **Despliegue en Vercel con Services**: un proyecto, dos servicios (FastAPI en `backend/` y
    Vite en `frontend/`) bajo el mismo dominio, así que no hace falta CORS y frontend y backend se
    despliegan y revierten juntos. Vercel solo empaqueta la carpeta del servicio, así que el build
    del backend (`[tool.vercel.scripts]`) copia el Parquet y su manifiesto a `backend/data/`
    (ignorada por git), y `config.py` la usa si existe. Límites: Services está en beta, y el límite
    de 20 preguntas por minuto del chat vive en la memoria de cada instancia, así que en Vercel es
    aproximado.
