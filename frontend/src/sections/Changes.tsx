import { useMemo, useState } from "react";
import { api } from "../api/client";
import type { Change, Granularity, Range } from "../api/types";
import { Chart } from "../components/Chart";
import { Card, Status } from "../components/Status";
import { COLORS, gapAreas, grid, timeAxis, timeTooltip, toolbox, valueAxis, zoom } from "../lib/chartTheme";
import { download, fmtDateTime, fmtInt, fmtPct, fmtSigned, GRANULARITY_LABEL, toCsv } from "../lib/format";
import { useApi } from "../lib/useApi";

type Direction = "abs" | "up" | "down";
type SortKey = "timestamp" | "value" | "delta" | "pct_delta";

export function Changes({ range, granularity }: { range: Range; granularity: Granularity }) {
  const [direction, setDirection] = useState<Direction>("abs");
  const [top, setTop] = useState(10);
  const [sort, setSort] = useState<{ key: SortKey; asc: boolean } | null>(null);
  const deltas = useApi((s) => api.deltas(range, granularity, s), [range.from, range.to, granularity]);
  const changes = useApi(
    (s) => api.changes(range, granularity, top, direction, s),
    [range.from, range.to, granularity, top, direction],
  );

  const option = useMemo(() => {
    if (!deltas.data) return null;
    return {
      grid,
      toolbox,
      dataZoom: zoom,
      tooltip: timeTooltip(granularity === "10s"),
      xAxis: timeAxis,
      yAxis: valueAxis,
      series: [
        {
          name: "Variación",
          type: "bar",
          data: deltas.data.points.map((p) => ({
            value: [p.t, p.v],
            itemStyle: { color: p.v >= 0 ? COLORS.success : COLORS.danger },
          })),
          markArea: gapAreas(deltas.data.gaps),
        },
      ],
    };
  }, [deltas.data, granularity]);

  // Ordenar es solo presentación: las filas y sus valores vienen tal cual de /changes.
  const rows = useMemo(() => {
    const items = [...(changes.data?.items ?? [])];
    if (!sort) return items;
    const value = (c: Change) => (sort.key === "timestamp" ? c.timestamp : (c[sort.key] ?? -Infinity));
    return items.sort((a, b) => (value(a) < value(b) ? -1 : value(a) > value(b) ? 1 : 0) * (sort.asc ? 1 : -1));
  }, [changes.data, sort]);

  const header = (key: SortKey, label: string) => {
    const active = sort?.key === key;
    return (
      <th scope="col" aria-sort={active ? (sort.asc ? "ascending" : "descending") : "none"}>
        <button className="sort" onClick={() => setSort({ key, asc: active ? !sort.asc : false })}>
          {label} {active ? (sort.asc ? "▲" : "▼") : "↕"}
        </button>
      </th>
    );
  };

  return (
    <div className="stack">
      <Card title="Subidas y caídas entre puntos seguidos">
        <p className="muted small">
          Cada barra es el cambio respecto del punto anterior ({GRANULARITY_LABEL[granularity]}). Verde con
          valores positivos (subida), rojo con negativos (caída). Los cambios que cruzan un hueco no se
          dibujan.
          {deltas.data?.quality && deltas.data.quality.excluded_intervals > 0 &&
            ` Excluidos por huecos: ${deltas.data.quality.excluded_intervals}.`}
        </p>
        <Status loading={deltas.loading} error={deltas.error} empty={!!deltas.data && !deltas.data.points.length}>
          {option && <Chart option={option} height={300} label="Barras de variación entre puntos" />}
        </Status>
      </Card>
      <Card
        title="Mayores cambios"
        actions={
          <>
            <label className="pill">
              <span className="pill-label">Tipo</span>
              <select value={direction} onChange={(e) => setDirection(e.target.value as Direction)}>
                <option value="abs">Subidas y caídas</option>
                <option value="up">Solo subidas</option>
                <option value="down">Solo caídas</option>
              </select>
            </label>
            <label className="pill">
              <span className="pill-label">Cantidad</span>
              <select value={top} onChange={(e) => setTop(Number(e.target.value))}>
                {[10, 20, 50].map((n) => (
                  <option key={n}>{n}</option>
                ))}
              </select>
            </label>
            <button
              className="button"
              disabled={!rows.length}
              onClick={() =>
                download(
                  "mayores_cambios.csv",
                  toCsv(["timestamp", "valor", "variacion", "variacion_pct"], rows.map((c) => [c.timestamp, c.value, c.delta, c.pct_delta])),
                )
              }
            >
              CSV
            </button>
          </>
        }
      >
        <Status loading={changes.loading} error={changes.error} empty={!!changes.data && !rows.length}>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  {header("timestamp", "Momento")}
                  {header("value", "Tiendas visibles")}
                  {header("delta", "Cambio")}
                  {header("pct_delta", "Cambio %")}
                </tr>
              </thead>
              <tbody>
                {rows.map((c) => (
                  <tr key={c.timestamp}>
                    <td>{fmtDateTime(c.timestamp, granularity === "10s")}</td>
                    <td className="num">{fmtInt(c.value)}</td>
                    <td className={`num ${c.delta > 0 ? "up" : "down"}`}>{fmtSigned(c.delta)}</td>
                    <td className={`num ${c.delta > 0 ? "up" : "down"}`}>{fmtPct(c.pct_delta)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Status>
      </Card>
    </div>
  );
}
