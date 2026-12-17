# Diseño del frontend (referencia estética)

Guía visual para la Fase 4. Aquí se fija **solo la estética**; los datos y las pantallas salen de
la API (`/api/v1`) y de los requerimientos. Todavía no hay código de frontend.

Referencia: una captura (local, no versionada) de un panel de
comercio y se usa **solo por su estructura y su sensación**. No se copian logos, nombres ni marca
de Rappi, ni la foto del asistente que aparece en la esquina.

## Sensación general

- Panel de comercio sobrio: fondo gris muy claro, tarjetas blancas, mucho aire entre bloques.
- Calma visual: un solo acento (morado suave) y un secundario cálido; nada de rojos o verdes
  saturados salvo en indicadores de variación.
- Todo en español claro, sin jerga: "Tiendas visibles", "Comparado con el periodo anterior".

## Tokens

Contraste medido con la fórmula WCAG 2.x (texto normal AA ≥ 4,5:1; gráficos y texto grande ≥ 3:1).

| Token | Valor | Uso | Contraste sobre blanco |
|---|---|---|---|
| `bg` | `#F5F6F8` | fondo de página | — |
| `surface` | `#FFFFFF` | tarjetas | — |
| `border` | `#E4E6EB` | borde fino de tarjetas (1 px) | decorativo |
| `text` | `#1F2430` | texto principal y números grandes | 15,5:1 |
| `text-muted` | `#5B6270` | descripciones, ejes, leyendas | 6,1:1 |
| `accent` | `#6D4FC2` | pestaña activa, enlaces, línea del periodo actual | 5,9:1 |
| `accent-area` | `#6D4FC2` al 20 % → 0 % | relleno degradado bajo la línea actual | decorativo |
| `warm` | `#C2622D` | línea "periodo anterior" (solo gráfico, no texto pequeño) | 4,1:1 |
| `success` | `#1E7F52` | flecha y % de mejora | 5,0:1 |
| `danger` | `#B83A44` | flecha y % de empeoramiento | 5,6:1 |

- Radio de esquinas: 12 px en tarjetas, 999 px en píldoras. Sombra: ninguna o muy leve.
- Tipografía sans-serif de sistema (Inter si se agrega): números grandes 28–32 px semibold,
  títulos de tarjeta 14 px medium, texto secundario 12–13 px.
- Espaciado base de 8 px; 24 px entre tarjetas.
- El color nunca es la única señal: las variaciones llevan flecha (↑/↓) y signo además del color.
  La línea del periodo anterior es discontinua, además de usar otro color.

## Estructura de la pantalla

```
┌────────────┬──────────────────────────────────────────────┬──────────────────┐
│            │  [Rango ▾] [Granularidad ▾] [Comparar con ▾]   │                  │
│  Barra     ├──────────────────────────────────────────────┤  Métricas de     │
│  lateral   │  Tiendas visibles · Variación · Algoritmos   │  servicio        │
│            │  ─────────                                   │  ┌────────────┐  │
│  • Visión  │  ┌──────┐ ┌──────┐ ┌──────┐ ┌──────┐          │  │ 99,2 %  ↑  │  │
│    general │  │ KPI  │ │ KPI  │ │ KPI  │ │ KPI  │          │  │ texto      │  │
│  • Cambios │  └──────┘ └──────┘ └──────┘ └──────┘          │  └────────────┘  │
│  • Algorit.│  ┌──────────────────────────────────────┐    │  ┌────────────┐  │
│  • Chat    │  │ Gráfico de área: actual vs anterior  │    │  │ ...        │  │
│            │  │                       ● Anterior ● Actual│  └────────────┘  │
│            │  └──────────────────────────────────────┘    │                  │
└────────────┴──────────────────────────────────────────────┴──────────────────┘
```

1. **Barra lateral izquierda**: navegación por secciones (Visión general, Mayores cambios,
   Algoritmos, Chat). La activa con fondo `accent` al 10 % y texto `accent`. En móvil colapsa a
   un menú (botón hamburguesa) y se abre como panel superpuesto.
2. **Fila de filtros tipo píldora** arriba: rango (últimas 24 h, día, semana, todo, personalizado),
   granularidad (10 s … 1 h) y periodo de comparación. Cada píldora muestra etiqueta + valor
   actual + icono de editar, como en la referencia.
3. **Pestañas de métrica** sobre el gráfico principal, con subrayado `accent` de 2 px en la
   activa. Hoy hay una sola métrica (tiendas visibles); las pestañas cambian la *vista* (nivel,
   variación entre puntos, algoritmos), y quedan listas para más métricas.
4. **Fila de KPIs** en tarjetas pequeñas: número grande + descripción corta + ícono ⓘ con
   tooltip. Candidatas (de `/summary`): último valor, cambio neto del periodo, máximo y su hora,
   % de intervalos con caída.
5. **Gráfico principal de área**: periodo actual (línea `accent` + área degradada) vs. periodo
   anterior (línea `warm` discontinua, sin relleno). Leyenda arriba a la derecha con puntos de
   color. Subtítulo con las fechas comparadas ("10/02 comparado con 09/02"). Los **huecos se
   dibujan como cortes de la línea**, con una franja gris suave y tooltip "Sin datos del monitor".
   Datos de `/series` (dos llamadas, una por periodo) y la comparación de `/compare`.
6. **Panel derecho de "métricas de servicio"**: tarjetas apiladas con porcentaje grande, flecha
   verde/roja de variación vs. el periodo anterior y una línea explicativa en lenguaje simple.
   Candidatas: % del tiempo con datos (cobertura, desde `gaps`), % de intervalos con caída,
   variación de la media vs. el periodo anterior, cantidad de momentos inusuales.

## Comportamiento

- Tooltips en español: hora local de Bogotá, valor con separador de miles (3.487.039) y variación
  con signo.
- Estados vacíos y de error con frase clara, usando el `message` de la API (ya viene en español).
- Responsive: ≥ 1280 px tres columnas; 768–1279 px el panel derecho baja debajo del gráfico;
  < 768 px una columna, barra lateral colapsada y KPIs en carrusel o en 2 × 2.
- Animaciones mínimas (transiciones de 150 ms); respetar `prefers-reduced-motion`.
