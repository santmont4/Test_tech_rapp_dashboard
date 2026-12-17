import { useMemo, useState } from "react";
import { api } from "../api/client";
import type { AlgorithmInfo, AlgorithmResult, Granularity, Range, SeriesResponse } from "../api/types";
import { Chart } from "../components/Chart";
import { Card, Status } from "../components/Status";
import {
  COLORS,
  gapAreas,
  grid,
  timeAxis,
  timeTooltip,
  toolbox,
  valueAxis,
  zoom,
} from "../lib/chartTheme";
import { fmtDateTime, fmtInt, fmtSigned, GRANULARITY_LABEL, withGapBreaks } from "../lib/format";
import { useApi } from "../lib/useApi";

export function Algorithms({ range, granularity }: { range: Range; granularity: Granularity }) {
  const catalog = useApi((s) => api.catalog(s), []);
  const [selected, setSelected] = useState<string>("seasonal-anomalies");
  const algo = catalog.data?.find((a) => a.id === selected) ?? null;
  return (
    <div className="stack">
      <Status loading={catalog.loading} error={catalog.error}>
        <div className="algo-list" role="tablist" aria-label="Algoritmos">
          {catalog.data?.map((a) => (
            <button
              key={a.id}
              role="tab"
              aria-selected={a.id === selected}
              className={`algo-chip ${a.id === selected ? "active" : ""}`}
              onClick={() => setSelected(a.id)}
            >
              {a.name}
            </button>
          ))}
        </div>
        {algo && <AlgorithmRunner key={algo.id} algo={algo} range={range} granularity={granularity} />}
      </Status>
    </div>
  );
}

function AlgorithmRunner({ algo, range, granularity }: { algo: AlgorithmInfo; range: Range; granularity: Granularity }) {
  const [params, setParams] = useState<Record<string, number>>(
    Object.fromEntries(algo.params.map((p) => [p.name, p.default])),
  );
  const [asked, setAsked] = useState<{ range: Range; granularity: Granularity; params: Record<string, number> } | null>(null);
  const result = useApi(
    asked ? (s) => api.runAlgorithm(algo.id, asked.range, asked.granularity, asked.params, s) : null,
    [asked],
  );
  // Serie de fondo con el mismo rango y granularidad que usó el algoritmo (vienen en `params`).
  const used = result.data?.params;
  const base = useApi(
    used ? (s) => api.series({ from: String(used.from).slice(0, 19), to: String(used.to).slice(0, 19) }, used.granularity as Granularity, s) : null,
    [used?.from, used?.to, used?.granularity],
  );
  const option = useMemo(
    () => (result.data && base.data ? algoOption(result.data, base.data) : null),
    [result.data, base.data],
  );

  return (
    <>
      <Card title={algo.name}>
        <div className="explain">
          <p>
            <strong>Qué hace:</strong> {algo.what_it_does}
          </p>
          <p>
            <strong>Cuándo usarlo:</strong> {algo.when_to_use}
          </p>
          <p>
            <strong>Límites:</strong> {algo.limitations}
          </p>
        </div>
        <form
          className="form-row"
          onSubmit={(e) => {
            e.preventDefault();
            setAsked({ range, granularity, params });
          }}
        >
          {algo.params.map((p) => (
            <label key={p.name} className="param">
              <span>
                {p.description} <strong>{params[p.name]}</strong>
              </span>
              <input
                type="range"
                min={p.min}
                max={p.max}
                step={p.type === "int" ? 1 : 0.1}
                value={params[p.name]}
                onChange={(e) => setParams({ ...params, [p.name]: Number(e.target.value) })}
              />
            </label>
          ))}
          <button className="button primary" type="submit">
            Ejecutar sobre el rango
          </button>
        </form>
      </Card>
      {asked && (
        <Card title="Resultado">
          <Status loading={result.loading || base.loading} error={result.error ?? base.error}>
            {result.data && (
              <>
                <p className="headline">{result.data.headline}</p>
                {result.data.indicative && <p className="badge-line"><span className="badge warn">Orientativo</span> {result.data.warning}</p>}
                {!result.data.indicative && result.data.warning && <p className="warnings">⚠ {result.data.warning}</p>}
                <p className="muted small">
                  Analizado: {fmtDateTime(String(result.data.params.from))} – {fmtDateTime(String(result.data.params.to))} ·
                  granularidad {GRANULARITY_LABEL[String(result.data.params.granularity)] ?? result.data.params.granularity}
                  {result.data.params.granularity !== asked.granularity && " (subida automáticamente para no pasar de 1.000 puntos)"}
                  {result.data.quality && result.data.quality.excluded_intervals > 0 &&
                    ` · ${result.data.quality.excluded_intervals} variaciones excluidas por huecos`}
                </p>
                {option && <Chart option={option} height={380} label={`Resultado de ${algo.name} sobre la serie`} />}
                <ResultDetails r={result.data} />
              </>
            )}
          </Status>
        </Card>
      )}
    </>
  );
}

function ResultDetails({ r }: { r: AlgorithmResult }) {
  if (r.algorithm === "trend" && r.slope_per_minute !== undefined) {
    return (
      <p className="muted small">
        Ritmo: {fmtSigned(r.slope_per_minute)} tiendas por minuto. La banda punteada es aproximada.
      </p>
    );
  }
  if (r.events?.length) {
    return (
      <p className="muted small">
        Eventos: {r.events.slice(0, 5).map((e) => `${fmtDateTime(e.start)} (${fmtSigned(e.net_change)})`).join(" · ")}
        {r.events.length > 5 && ` y ${r.events.length - 5} más`}
      </p>
    );
  }
  if (r.algorithm === "seasonal-anomalies") {
    return (
      <p className="muted small">
        Referencia: {r.reference_days} días. La banda punteada es lo habitual a cada hora; los puntos fuera de
        ella se marcan.{r.unscored_points ? ` ${r.unscored_points} puntos sin evaluar (pocos días con datos a esa hora).` : ""}
      </p>
    );
  }
  return null;
}

const line = (name: string, data: [string, number | null][], color: string, dashed = false) => ({
  name,
  type: "line",
  showSymbol: false,
  connectNulls: false,
  data,
  lineStyle: { color, width: dashed ? 1.5 : 2, type: dashed ? "dashed" : "solid" },
  itemStyle: { color },
});

function algoOption(r: AlgorithmResult, base: SeriesResponse) {
  const series: object[] = [
    { ...line("Tiendas visibles", withGapBreaks(base.points, base.gaps), COLORS.accent), markArea: gapAreas(base.gaps) },
  ];
  const marks = (items: { timestamp: string; value: number }[], name: string) => ({
    name,
    type: "scatter",
    symbolSize: 9,
    itemStyle: { color: COLORS.danger, borderColor: "#fff", borderWidth: 1 },
    data: items.map((a) => [a.timestamp, a.value]),
  });
  switch (r.algorithm) {
    case "moving-average":
      series.push(line("Media móvil", (r.points ?? []).map((p) => [p.t, p.smoothed ?? null]), COLORS.warm));
      break;
    case "anomalies":
      series.push(marks(r.anomalies ?? [], "Momento inusual"));
      break;
    case "seasonal-anomalies":
      series.push(line("Lo habitual", (r.points ?? []).map((p) => [p.t, p.expected ?? null]), COLORS.warm, true));
      series.push(line("Banda superior", (r.points ?? []).map((p) => [p.t, p.upper ?? null]), COLORS.muted, true));
      series.push(line("Banda inferior", (r.points ?? []).map((p) => [p.t, p.lower ?? null]), COLORS.muted, true));
      series.push(marks(r.anomalies ?? [], "Inusual para su horario"));
      break;
    case "trend":
      series.push(line("Proyección (orientativa)", (r.forecast ?? []).map((p) => [p.t, p.v]), COLORS.warm, true));
      series.push(line("Banda superior", (r.forecast ?? []).map((p) => [p.t, p.upper]), COLORS.muted, true));
      series.push(line("Banda inferior", (r.forecast ?? []).map((p) => [p.t, p.lower]), COLORS.muted, true));
      break;
    case "changepoints":
      (series[0] as Record<string, unknown>).markLine = {
        symbol: "none",
        label: { formatter: (p: { name: string }) => p.name, color: COLORS.text, fontSize: 11 },
        data: (r.changepoints ?? []).map((c) => ({
          xAxis: c.timestamp,
          name: c.direction === "acceleration" ? "↑ acelera" : "↓ frena",
          lineStyle: { color: c.direction === "acceleration" ? COLORS.success : COLORS.danger, type: "dashed" },
        })),
      };
      break;
  }
  return {
    grid: { ...grid, top: 56 },
    toolbox,
    legend: { top: 0, left: 0, textStyle: { color: COLORS.muted } },
    dataZoom: zoom,
    tooltip: {
      ...timeTooltip(base.granularity === "10s"),
    },
    xAxis: timeAxis,
    yAxis: { ...valueAxis, axisLabel: { ...valueAxis.axisLabel, formatter: (v: number) => fmtInt(v) } },
    series,
  };
}
