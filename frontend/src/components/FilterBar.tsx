import type { Granularity, MetricInfo, Range } from "../api/types";
import { daysBetween, fmtDate, fmtDateTime, GRANULARITY_LABEL, type RangePreset } from "../lib/format";

export interface Filters {
  preset: RangePreset;
  granularity: Granularity;
  day?: string;
  custom?: Range;
}

const PRESETS: { id: RangePreset; label: string }[] = [
  { id: "last-full-day", label: "Último día completo" },
  { id: "last-24h", label: "Últimas 24 h" },
  { id: "day", label: "Un día" },
  { id: "all", label: "Todo" },
  { id: "custom", label: "Personalizado" },
];

export function FilterBar({
  metric,
  filters,
  range,
  onChange,
}: {
  metric: MetricInfo;
  filters: Filters;
  range: Range;
  onChange: (f: Filters) => void;
}) {
  const days = daysBetween(metric.start, metric.end);
  const set = (patch: Partial<Filters>) => onChange({ ...filters, ...patch });
  return (
    <div className="filters" role="group" aria-label="Filtros">
      <label className="pill">
        <span className="pill-label">Rango</span>
        <select
          value={filters.preset}
          onChange={(e) => {
            const preset = e.target.value as RangePreset;
            set({ preset, custom: preset === "custom" ? (filters.custom ?? range) : filters.custom });
          }}
        >
          {PRESETS.map((p) => (
            <option key={p.id} value={p.id}>
              {p.label}
            </option>
          ))}
        </select>
      </label>
      {filters.preset === "day" && (
        <label className="pill">
          <span className="pill-label">Día</span>
          <select value={filters.day ?? days[days.length - 1]} onChange={(e) => set({ day: e.target.value })}>
            {days.map((d) => (
              <option key={d} value={d}>
                {fmtDate(d)}
              </option>
            ))}
          </select>
        </label>
      )}
      {filters.preset === "custom" && (
        <>
          <label className="pill">
            <span className="pill-label">Desde</span>
            <input
              type="datetime-local"
              step={1}
              value={filters.custom?.from ?? range.from}
              onChange={(e) => set({ custom: { from: withSeconds(e.target.value), to: filters.custom?.to ?? range.to } })}
            />
          </label>
          <label className="pill">
            <span className="pill-label">Hasta</span>
            <input
              type="datetime-local"
              step={1}
              value={filters.custom?.to ?? range.to}
              onChange={(e) => set({ custom: { from: filters.custom?.from ?? range.from, to: withSeconds(e.target.value) } })}
            />
          </label>
        </>
      )}
      <label className="pill">
        <span className="pill-label">Granularidad</span>
        <select value={filters.granularity} onChange={(e) => set({ granularity: e.target.value as Granularity })}>
          {Object.entries(GRANULARITY_LABEL).map(([id, label]) => (
            <option key={id} value={id}>
              {label}
            </option>
          ))}
        </select>
      </label>
      <p className="range-text">
        Viendo de <strong>{fmtDateTime(range.from)}</strong> a <strong>{fmtDateTime(range.to)}</strong>{" "}
        (hora de Bogotá)
      </p>
    </div>
  );
}

function withSeconds(v: string): string {
  return v.length === 16 ? `${v}:00` : v;
}
