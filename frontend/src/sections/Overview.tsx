import { useMemo, useRef, useState } from "react";
import { api } from "../api/client";
import type { Granularity, MetricInfo, Range, SeriesResponse, Summary } from "../api/types";
import { Chart, type ChartHandle } from "../components/Chart";
import { QualityPanel } from "../components/QualityPanel";
import { Card, Info, Status } from "../components/Status";
import {
  areaGradient,
  COLORS,
  gapAreas,
  grid,
  timeAxis,
  timeTooltip,
  toolbox,
  valueAxis,
  zoom,
} from "../lib/chartTheme";
import {
  download,
  fmtDateTime,
  fmtInt,
  fmtPct,
  fmtSigned,
  GRANULARITY_LABEL,
  toCsv,
  toLocalIso,
  withGapBreaks,
} from "../lib/format";
import { useApi } from "../lib/useApi";

type View = "level" | "deltas";

export function Overview({
  range,
  granularity,
  metrics,
  onApplyRange,
}: {
  range: Range;
  granularity: Granularity;
  metrics: MetricInfo[];
  onApplyRange: (r: Range) => void;
}) {
  const [view, setView] = useState<View>("level");
  const [zoomed, setZoomed] = useState<Range | null>(null);
  const chartRef = useRef<ChartHandle>(null);
  const key = [range.from, range.to, granularity];
  const summary = useApi((s) => api.summary(range, s), [range.from, range.to]);
  const series = useApi(
    (s) => (view === "level" ? api.series(range, granularity, s) : api.deltas(range, granularity, s)),
    [...key, view],
  );

  const option = useMemo(() => (series.data ? chartOption(series.data, view) : null), [series.data, view]);
  const exportCsv = () => {
    if (!series.data) return;
    const name = view === "level" ? "tiendas_visibles" : "variacion_entre_puntos";
    const csv = toCsv(
      ["timestamp", name],
      series.data.points.map((p) => [p.t, p.v]),
    );
    download(`${name}_${range.from}_${range.to}.csv`.replace(/:/g, "-"), csv);
  };
  const exportPng = () => {
    const url = chartRef.current?.toPng();
    if (!url) return;
    const a = document.createElement("a");
    a.href = url;
    a.download = `grafico_${range.from}_${range.to}.png`.replace(/:/g, "-");
    a.click();
  };

  return (
    <div className="with-aside">
      <div className="stack">
        <Status loading={summary.loading} error={summary.error}>
          {summary.data && <Kpis s={summary.data} />}
        </Status>
        <Card
          title={
            <div className="tabs" role="tablist" aria-label="Métrica y vista">
              {metrics.map((m) => (
                <span key={m.name} className="metric-name" title={m.name}>
                  Tiendas visibles
                </span>
              ))}
              {(
                [
                  ["level", "Nivel"],
                  ["deltas", "Variación entre puntos"],
                ] as const
              ).map(([id, label]) => (
                <button
                  key={id}
                  role="tab"
                  aria-selected={view === id}
                  className={`tab ${view === id ? "active" : ""}`}
                  onClick={() => setView(id)}
                >
                  {label}
                </button>
              ))}
            </div>
          }
          actions={
            <>
              <button
                className="button"
                disabled={!zoomed}
                onClick={() => zoomed && onApplyRange(zoomed)}
                title="Aplica la ventana del zoom como rango de todo el panel y del chat"
              >
                Usar el zoom como rango
              </button>
              <button className="button" onClick={exportCsv} disabled={!series.data}>
                CSV
              </button>
              <button className="button" onClick={exportPng} disabled={!series.data}>
                PNG
              </button>
            </>
          }
        >
          <Status
            loading={series.loading}
            error={series.error}
            empty={!!series.data && series.data.points.length === 0}
          >
            {series.data && option && (
              <>
                <p className="muted small">
                  Granularidad {GRANULARITY_LABEL[series.data.granularity] ?? series.data.granularity}
                  {series.data.downsampled &&
                    ` · se muestran ${fmtInt(series.data.n_returned)} de ${fmtInt(series.data.n_original)} puntos (reducidos para graficar sin perder picos)`}
                  {series.data.gaps.length > 0 && ` · ${series.data.gaps.length} huecos en gris`}
                  {" · Arrastra o usa la rueda para hacer zoom."}
                </p>
                <Chart
                  ref={chartRef}
                  option={option}
                  height={360}
                  label="Gráfico de tiendas visibles en el rango elegido"
                  onZoom={(a, b) =>
                    setZoomed({
                      from: toLocalIso(new Date(a).toISOString()),
                      to: toLocalIso(new Date(b).toISOString()),
                    })
                  }
                />
                {zoomed && (
                  <p className="muted small">
                    Zoom: {fmtDateTime(zoomed.from)} – {fmtDateTime(zoomed.to)}
                  </p>
                )}
              </>
            )}
          </Status>
        </Card>
      </div>
      <QualityPanel range={range} />
    </div>
  );
}

function Kpis({ s }: { s: Summary }) {
  const tone = (x: number | null) => (x === null || x === 0 ? "" : x > 0 ? "up" : "down");
  const items = [
    { label: "Valor inicial", value: fmtInt(s.first_value), hint: fmtDateTime(s.start), info: "Tiendas visibles en el primer punto del rango." },
    { label: "Valor final", value: fmtInt(s.last_value), hint: fmtDateTime(s.end), info: "Tiendas visibles en el último punto del rango." },
    { label: "Mínimo", value: fmtInt(s.min_value), hint: fmtDateTime(s.min_at), info: "El valor más bajo y cuándo se alcanzó por primera vez." },
    { label: "Máximo", value: fmtInt(s.max_value), hint: fmtDateTime(s.max_at), info: "El valor más alto y cuándo se alcanzó por primera vez." },
    { label: "Promedio", value: fmtInt(s.mean), hint: `${fmtInt(s.n_points)} lecturas`, info: "Promedio de todas las lecturas del rango." },
    {
      label: "Variación",
      value: fmtSigned(s.abs_change),
      hint: fmtPct(s.pct_change),
      info: "Diferencia entre el valor final y el inicial, en tiendas y en porcentaje.",
      tone: tone(s.abs_change),
    },
  ];
  return (
    <div className="kpis">
      {items.map((k) => (
        <div key={k.label} className="kpi card">
          <div className="kpi-label">
            {k.label} <Info text={k.info} />
          </div>
          <div className={`kpi-value ${k.tone ?? ""}`}>{k.value}</div>
          <div className={`kpi-hint ${k.tone ?? ""}`}>{k.hint}</div>
        </div>
      ))}
    </div>
  );
}

function chartOption(data: SeriesResponse, view: View) {
  const common = {
    grid,
    toolbox,
    dataZoom: zoom,
    tooltip: timeTooltip(data.granularity === "10s"),
    xAxis: timeAxis,
    yAxis: valueAxis,
  };
  if (view === "deltas") {
    return {
      ...common,
      series: [
        {
          name: "Variación",
          type: "bar",
          data: data.points.map((p) => ({
            value: [p.t, p.v],
            itemStyle: { color: p.v >= 0 ? COLORS.success : COLORS.danger },
          })),
          markArea: gapAreas(data.gaps),
        },
      ],
    };
  }
  return {
    ...common,
    series: [
      {
        name: "Tiendas visibles",
        type: "line",
        showSymbol: false,
        connectNulls: false,
        lineStyle: { color: COLORS.accent, width: 2 },
        itemStyle: { color: COLORS.accent },
        areaStyle: { color: areaGradient },
        data: withGapBreaks(data.points, data.gaps),
        markArea: gapAreas(data.gaps),
      },
    ],
  };
}
