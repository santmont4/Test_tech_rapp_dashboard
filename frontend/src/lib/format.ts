// Formato y utilidades de presentación. Nada de estadística: solo mostrar lo que da la API.
import type { Gap, Range } from "../api/types";

export const TIMEZONE = "America/Bogota";
const MONTHS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];

/** 3487039 -> "3.487.039" (separador de miles español, sin decimales). */
export function fmtInt(x: number | null | undefined): string {
  if (x === null || x === undefined || !Number.isFinite(x)) return "—";
  const rounded = Math.round(x);
  const digits = Math.abs(rounded).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  return rounded < 0 ? `−${digits}` : digits;
}

/** Con signo y flecha: "↑ +14.647", "↓ −10.604". El color nunca es la única señal. */
export function fmtSigned(x: number | null | undefined, arrow = true): string {
  if (x === null || x === undefined || !Number.isFinite(x)) return "—";
  const r = Math.round(x);
  const sign = r > 0 ? "+" : r < 0 ? "−" : "";
  const head = arrow ? (r > 0 ? "↑ " : r < 0 ? "↓ " : "") : "";
  return `${head}${sign}${fmtInt(Math.abs(r))}`;
}

/** 4.6935 -> "+4,7 %"; null (sin base) -> "—". */
export function fmtPct(x: number | null | undefined, decimals = 1): string {
  if (x === null || x === undefined || !Number.isFinite(x)) return "—";
  const fixed = Math.abs(x).toFixed(decimals).replace(".", ",");
  const zero = Number(fixed.replace(",", ".")) === 0;
  const sign = zero ? "" : x > 0 ? "+" : "−";
  return `${sign}${fixed} %`;
}

/** Porcentaje sin signo, para coberturas: 74.95 -> "75 %". */
export function fmtShare(x: number | null | undefined): string {
  if (x === null || x === undefined || !Number.isFinite(x)) return "—";
  return `${Math.round(x)} %`;
}

/** Partes de una fecha ISO (con o sin offset) en hora de Bogotá, sin depender del navegador. */
function bogotaParts(iso: string): { y: number; mo: number; d: number; time: string } {
  const date = new Date(hasOffset(iso) ? iso : `${iso}-05:00`);
  // Bogotá es UTC−5 todo el año (sin horario de verano).
  const local = new Date(date.getTime() - 5 * 3600 * 1000);
  return {
    y: local.getUTCFullYear(),
    mo: local.getUTCMonth(),
    d: local.getUTCDate(),
    time: local.toISOString().slice(11, 19),
  };
}

function hasOffset(iso: string): boolean {
  return /([+-]\d{2}:\d{2}|Z)$/.test(iso);
}

/** "2026-02-10T15:26:50-05:00" -> "10 feb 2026, 15:26" (o con segundos). */
export function fmtDateTime(iso: string, seconds = false): string {
  const p = bogotaParts(iso);
  return `${p.d} ${MONTHS[p.mo]} ${p.y}, ${seconds ? p.time : p.time.slice(0, 5)}`;
}

export function fmtDate(iso: string): string {
  const p = bogotaParts(iso.length === 10 ? `${iso}T00:00:00` : iso);
  return `${p.d} ${MONTHS[p.mo]} ${p.y}`;
}

export function fmtTime(iso: string, seconds = false): string {
  const t = bogotaParts(iso).time;
  return seconds ? t : t.slice(0, 5);
}

/** 21900 -> "6 h 5 min"; 160 -> "2 min 40 s". */
export function fmtDuration(totalSeconds: number): string {
  const s = Math.round(totalSeconds);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  if (h) return m ? `${h} h ${m} min` : `${h} h`;
  if (m) return sec ? `${m} min ${sec} s` : `${m} min`;
  return `${sec} s`;
}

/** Segundos desde la medianoche -> "HH:MM" (eje de la curva diaria). */
export function fmtSecondOfDay(sec: number): string {
  const h = Math.floor(sec / 3600) % 24;
  const m = Math.floor((sec % 3600) / 60);
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
}

/** Hora local de Bogotá de un instante, como segundos desde la medianoche. */
export function secondOfDay(iso: string): number {
  const [h, m, s] = bogotaParts(iso).time.split(":").map(Number);
  return h * 3600 + m * 60 + s;
}

/** Fecha/hora ISO sin offset en hora de Bogotá ("2026-02-10T15:26:50"), como la espera la API. */
export function toLocalIso(iso: string): string {
  const p = bogotaParts(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${p.y}-${pad(p.mo + 1)}-${pad(p.d)}T${p.time}`;
}

/** Desplaza una fecha local sin offset en días (Bogotá no tiene horario de verano). */
export function shiftLocal(local: string, days: number): string {
  const d = new Date(`${local}Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 19);
}

export type RangePreset = "last-full-day" | "last-24h" | "all" | "day" | "custom";

/** Rangos predefinidos a partir del inicio y fin de los datos (de /metrics). */
export function presetRange(preset: RangePreset, start: string, end: string, day?: string): Range {
  const first = toLocalIso(start);
  const last = toLocalIso(end);
  switch (preset) {
    case "all":
      return { from: first, to: last };
    case "last-24h":
      return { from: shiftLocal(last, -1), to: last };
    case "day": {
      const d = day ?? last.slice(0, 10);
      return { from: `${d}T00:00:00`, to: `${d}T23:59:59` };
    }
    default: {
      // Último día completo: si los datos llegan a las 23:59:50 es el último; si no, el anterior.
      const lastDay = last.slice(11) >= "23:59:50" ? last.slice(0, 10) : shiftLocal(last, -1).slice(0, 10);
      return { from: `${lastDay}T00:00:00`, to: `${lastDay}T23:59:59` };
    }
  }
}

/** Días (YYYY-MM-DD) entre dos instantes, ambos incluidos, para los selectores de día. */
export function daysBetween(start: string, end: string): string[] {
  const out: string[] = [];
  let d = toLocalIso(start).slice(0, 10);
  const last = toLocalIso(end).slice(0, 10);
  while (d <= last) {
    out.push(d);
    d = shiftLocal(`${d}T00:00:00`, 1).slice(0, 10);
  }
  return out;
}

/**
 * Puntos para ECharts con la línea cortada en cada hueco: entre dos puntos seguidos se inserta
 * un null si un hueco de la API se superpone a ese tramo y dura al menos la mitad de él. Así se
 * corta la línea en los huecos reales, también con datos re-muestreados o reducidos con LTTB, sin
 * cortarla por un hueco de 2 min dentro de una barra de 15 min. No inventa valores.
 */
export function withGapBreaks<T extends { t: string; v: number }>(
  points: T[],
  gaps: Gap[],
): [string, number | null][] {
  const spans = gaps.map((g) => [Date.parse(g.start), Date.parse(g.end), g.duration_seconds * 1000]);
  const out: [string, number | null][] = [];
  for (let i = 0; i < points.length; i++) {
    out.push([points[i].t, points[i].v]);
    if (i === points.length - 1) break;
    const t = Date.parse(points[i].t);
    const next = Date.parse(points[i + 1].t);
    if (spans.some(([s, e, d]) => s < next && e > t && d >= (next - t) / 2)) {
      out.push([points[i].t, null]);
    }
  }
  return out;
}

/** CSV con separador coma, comillas solo cuando hacen falta y BOM para que Excel lea tildes. */
export function toCsv(header: string[], rows: (string | number | null | undefined)[][]): string {
  const cell = (v: string | number | null | undefined) => {
    if (v === null || v === undefined) return "";
    const s = String(v);
    return /[",\n;]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const lines = [header, ...rows].map((r) => r.map(cell).join(","));
  return `\uFEFF${lines.join("\n")}\n`;
}

/** Descarga un archivo generado en el navegador. */
export function download(filename: string, content: Blob | string, type = "text/csv;charset=utf-8"): void {
  const blob = typeof content === "string" ? new Blob([content], { type }) : content;
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

export const GRANULARITY_LABEL: Record<string, string> = {
  "10s": "10 s",
  "1min": "1 min",
  "5min": "5 min",
  "10min": "10 min",
  "15min": "15 min",
  "30min": "30 min",
  "1h": "1 h",
};
