// Piezas comunes de los gráficos, con los tokens de docs/design.md.
import type { Gap } from "../api/types";
import { fmtDateTime, fmtDuration, fmtInt } from "./format";

export const COLORS = {
  text: "#1F2430",
  muted: "#5B6270",
  border: "#E4E6EB",
  accent: "#6D4FC2",
  warm: "#C2622D",
  success: "#1E7F52",
  danger: "#B83A44",
  gap: "rgba(91, 98, 112, 0.10)",
};

/** Paleta para varias series (curva diaria): el acento primero, luego tonos distinguibles. */
export const SERIES_PALETTE = [
  "#6D4FC2", "#C2622D", "#1E7F52", "#2F6DB5", "#B83A44", "#8A6D1F",
  "#5B6270", "#9C4F9E", "#2B8A8A", "#4A4FB3", "#A34F2A",
];

export const areaGradient = {
  type: "linear",
  x: 0,
  y: 0,
  x2: 0,
  y2: 1,
  colorStops: [
    { offset: 0, color: "rgba(109, 79, 194, 0.20)" },
    { offset: 1, color: "rgba(109, 79, 194, 0)" },
  ],
};

export const timeAxis = {
  type: "time",
  axisLine: { lineStyle: { color: COLORS.border } },
  axisLabel: { color: COLORS.muted, hideOverlap: true },
  splitLine: { show: false },
};

export const valueAxis = {
  type: "value",
  scale: true,
  axisLabel: { color: COLORS.muted, formatter: (v: number) => fmtInt(v) },
  splitLine: { lineStyle: { color: COLORS.border } },
};

export const zoom = [
  { type: "inside", filterMode: "none" },
  { type: "slider", height: 22, bottom: 8, filterMode: "none", labelFormatter: "" },
];

export const toolbox = {
  right: 8,
  feature: {
    saveAsImage: { title: "Guardar imagen", name: "tiendas-visibles", backgroundColor: "#FFFFFF" },
  },
};

export const grid = { left: 72, right: 24, top: 40, bottom: 56 };

interface TooltipItem {
  seriesName: string;
  value: [string, number | null] | number;
  marker: string;
  axisValue?: string;
}

/** Tooltip en español: hora de Bogotá y valores con separador de miles. */
export function timeTooltip(seconds = false) {
  return {
    trigger: "axis",
    formatter: (items: TooltipItem[]) => {
      const list = Array.isArray(items) ? items : [items];
      const first = list[0];
      const t = Array.isArray(first?.value) ? first.value[0] : first?.axisValue;
      const rows = list
        .filter((i) => Array.isArray(i.value) && i.value[1] !== null)
        .map((i) => `${i.marker}${i.seriesName}: <b>${fmtInt((i.value as [string, number])[1])}</b>`);
      return `${t ? fmtDateTime(String(t), seconds) : ""}<br/>${rows.join("<br/>") || "Sin datos"}`;
    },
  };
}

/** Franjas grises en los huecos, con tooltip "Sin datos del monitor". */
export function gapAreas(gaps: Gap[]) {
  return {
    silent: false,
    itemStyle: { color: COLORS.gap },
    label: { show: false },
    tooltip: {
      formatter: (p: { data?: { duration?: number } }) =>
        `Sin datos del monitor${p.data?.duration ? ` (${fmtDuration(p.data.duration)})` : ""}`,
    },
    data: gaps.map((g) => [{ xAxis: g.start, duration: g.duration_seconds }, { xAxis: g.end }]),
  };
}
