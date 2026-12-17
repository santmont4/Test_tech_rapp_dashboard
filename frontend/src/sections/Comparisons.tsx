import { useMemo, useState } from "react";
import { api } from "../api/client";
import type { Comparison, DailyProfiles, MetricInfo, QualityStats, Range } from "../api/types";
import { Chart } from "../components/Chart";
import { Card, Info, Status } from "../components/Status";
import { grid, SERIES_PALETTE, toolbox, valueAxis } from "../lib/chartTheme";
import {
  daysBetween,
  fmtDate,
  fmtDateTime,
  fmtInt,
  fmtPct,
  fmtSecondOfDay,
  fmtShare,
  fmtSigned,
  presetRange,
  secondOfDay,
  shiftLocal,
  withGapBreaks,
} from "../lib/format";
import { useApi } from "../lib/useApi";

export function Comparisons({ range, metric }: { range: Range; metric: MetricInfo }) {
  return (
    <div className="stack">
      <PeriodCompare range={range} />
      <DayCompare metric={metric} />
      <DailyOverlay range={range} metric={metric} />
    </div>
  );
}

function PeriodCompare({ range }: { range: Range }) {
  // Por defecto: B = rango del filtro, A = el mismo tramo un día antes.
  const [a, setA] = useState<Range>({ from: shiftLocal(range.from, -1), to: shiftLocal(range.to, -1) });
  const [b, setB] = useState<Range>(range);
  const [asked, setAsked] = useState<{ a: Range; b: Range } | null>(null);
  const result = useApi(asked ? (s) => api.compare(asked.a, asked.b, s) : null, [asked]);
  return (
    <Card title="Periodo A vs. periodo B">
      <form
        className="form-row"
        onSubmit={(e) => {
          e.preventDefault();
          setAsked({ a, b });
        }}
      >
        <RangeInputs label="A" value={a} onChange={setA} />
        <RangeInputs label="B" value={b} onChange={setB} />
        <button className="button primary" type="submit">
          Comparar
        </button>
      </form>
      {asked ? (
        <Status loading={result.loading} error={result.error}>
          {result.data && <ComparisonView c={result.data} labelA="A" labelB="B" />}
        </Status>
      ) : (
        <p className="muted small">Elige los dos periodos y pulsa «Comparar».</p>
      )}
    </Card>
  );
}

function RangeInputs({ label, value, onChange }: { label: string; value: Range; onChange: (r: Range) => void }) {
  const fix = (v: string) => (v.length === 16 ? `${v}:00` : v);
  return (
    <fieldset className="range-inputs">
      <legend>Periodo {label}</legend>
      <label>
        Desde
        <input type="datetime-local" step={1} value={value.from} onChange={(e) => onChange({ ...value, from: fix(e.target.value) })} />
      </label>
      <label>
        Hasta
        <input type="datetime-local" step={1} value={value.to} onChange={(e) => onChange({ ...value, to: fix(e.target.value) })} />
      </label>
    </fieldset>
  );
}

function ComparisonView({ c, labelA, labelB }: { c: Comparison; labelA: string; labelB: string }) {
  const tone = (x: number | null) => (x === null || x === 0 ? "" : x > 0 ? "up" : "down");
  return (
    <>
      <div className="compare-grid">
        <Stat label={`Promedio ${labelA}`} value={fmtInt(c.a.mean)} hint={`${fmtDateTime(c.a.start)} – ${fmtDateTime(c.a.end)}`} />
        <Stat label={`Promedio ${labelB}`} value={fmtInt(c.b.mean)} hint={`${fmtDateTime(c.b.start)} – ${fmtDateTime(c.b.end)}`} />
        <Stat
          label={`Diferencia (${labelB} − ${labelA})`}
          value={fmtSigned(c.mean_diff)}
          hint={fmtPct(c.mean_pct_diff)}
          tone={tone(c.mean_diff)}
        />
        <Stat label={`Cambio neto ${labelA}`} value={fmtSigned(c.net_change_a)} hint="final − inicial" tone={tone(c.net_change_a)} />
        <Stat label={`Cambio neto ${labelB}`} value={fmtSigned(c.net_change_b)} hint="final − inicial" tone={tone(c.net_change_b)} />
        <Stat label="Tiempo con datos" value={`${fmtShare(c.data_quality_a.coverage_pct)} / ${fmtShare(c.data_quality_b.coverage_pct)}`} hint={gapsHint(c.data_quality_a, c.data_quality_b)} />
      </div>
      <Warnings items={c.warnings} />
    </>
  );
}

const gapsHint = (a: QualityStats, b: QualityStats) => `Huecos: ${a.n_gaps} en A, ${b.n_gaps} en B`;

function Stat({ label, value, hint, tone = "" }: { label: string; value: string; hint?: string; tone?: string }) {
  return (
    <div className="stat">
      <div className="stat-label">{label}</div>
      <div className={`stat-value ${tone}`}>{value}</div>
      {hint && <div className={`muted small ${tone}`}>{hint}</div>}
    </div>
  );
}

function Warnings({ items }: { items: string[] }) {
  if (!items.length) return null;
  return (
    <ul className="warnings" role="note">
      {items.map((w) => (
        <li key={w}>⚠ {w}</li>
      ))}
    </ul>
  );
}

function DayCompare({ metric }: { metric: MetricInfo }) {
  const days = daysBetween(metric.start, metric.end);
  const lastFull = presetRange("last-full-day", metric.start, metric.end).from.slice(0, 10);
  const [dayA, setDayA] = useState(shiftLocal(`${lastFull}T00:00:00`, -1).slice(0, 10));
  const [dayB, setDayB] = useState(lastFull);
  const [asked, setAsked] = useState<[string, string] | null>(null);
  const result = useApi(asked ? (s) => api.compareDays(asked[0], asked[1], s) : null, [asked]);
  const select = (value: string, onChange: (v: string) => void, label: string) => (
    <label className="pill">
      <span className="pill-label">{label}</span>
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        {days.map((d) => (
          <option key={d} value={d}>
            {fmtDate(d)}
          </option>
        ))}
      </select>
    </label>
  );
  return (
    <Card title="Día vs. día">
      <form
        className="form-row"
        onSubmit={(e) => {
          e.preventDefault();
          setAsked([dayA, dayB]);
        }}
      >
        {select(dayA, setDayA, "Día A")}
        {select(dayB, setDayB, "Día B")}
        <button className="button primary" type="submit">
          Comparar
        </button>
      </form>
      {asked ? (
        <Status loading={result.loading} error={result.error}>
          {result.data && (
            <>
              <ComparisonView c={result.data.comparison} labelA="día A" labelB="día B" />
              <h3 className="subtitle">
                Mismas horas en ambos días{" "}
                <Info text="La serie depende mucho de la hora. Aquí solo se comparan las franjas horarias que tienen los dos días." />
              </h3>
              <div className="compare-grid">
                <Stat
                  label="Diferencia en las mismas horas"
                  value={fmtPct(result.data.aligned.mean_pct_diff)}
                  hint={`${result.data.aligned.n_common_slots} franjas de ${result.data.aligned.granularity} en común`}
                  tone={(result.data.aligned.mean_diff ?? 0) > 0 ? "up" : (result.data.aligned.mean_diff ?? 0) < 0 ? "down" : ""}
                />
                {result.data.aligned.biggest_diff && (
                  <Stat
                    label="Mayor diferencia"
                    value={fmtSigned(result.data.aligned.biggest_diff.diff)}
                    hint={`a las ${fmtSecondOfDay(result.data.aligned.biggest_diff.second_of_day)} (${fmtInt(result.data.aligned.biggest_diff.value_a)} → ${fmtInt(result.data.aligned.biggest_diff.value_b)})`}
                    tone={result.data.aligned.biggest_diff.diff > 0 ? "up" : "down"}
                  />
                )}
              </div>
            </>
          )}
        </Status>
      ) : (
        <p className="muted small">Elige dos días y pulsa «Comparar».</p>
      )}
    </Card>
  );
}

function DailyOverlay({ range, metric }: { range: Range; metric: MetricInfo }) {
  const [onlyFilter, setOnlyFilter] = useState(false);
  const r = onlyFilter ? range : presetRange("all", metric.start, metric.end);
  const profile = useApi((s) => api.dailyProfile(r, s), [r.from, r.to]);
  const option = useMemo(() => (profile.data ? overlayOption(profile.data) : null), [profile.data]);
  return (
    <Card
      title="Curva diaria superpuesta"
      actions={
        <label className="check">
          <input type="checkbox" checked={onlyFilter} onChange={(e) => setOnlyFilter(e.target.checked)} /> Solo el
          rango del filtro
        </label>
      }
    >
      <p className="muted small">
        Cada línea es un día, sobre la hora del día. Haz clic en la leyenda para ocultar o mostrar días.
        {profile.data && ` Granularidad ${profile.data.granularity} (elegida para no pasar de 1.000 puntos).`}
      </p>
      <Status loading={profile.loading} error={profile.error} empty={!!profile.data && !profile.data.days.length}>
        {option && <Chart option={option} height={380} label="Curvas diarias superpuestas por hora del día" />}
      </Status>
    </Card>
  );
}

function overlayOption(data: DailyProfiles) {
  return {
    grid: { ...grid, top: 64 },
    toolbox,
    legend: { type: "scroll", top: 0, left: 0, right: 48, textStyle: { color: "#5B6270" } },
    tooltip: {
      trigger: "axis",
      valueFormatter: (v: number | null) => (v === null ? "Sin datos" : fmtInt(v)),
      axisPointer: { label: { formatter: (p: { value: number }) => fmtSecondOfDay(p.value) } },
    },
    xAxis: {
      type: "value",
      min: 0,
      max: 86400,
      interval: 3 * 3600,
      axisLabel: { color: "#5B6270", formatter: (v: number) => fmtSecondOfDay(v) },
      splitLine: { show: false },
    },
    yAxis: valueAxis,
    dataZoom: [{ type: "inside" }],
    series: data.days.map((d, i) => {
      const pts = withGapBreaks(d.points, d.gaps).map(([t, v]) => [secondOfDay(t), v]);
      return {
        name: fmtDate(d.date),
        type: "line",
        showSymbol: false,
        connectNulls: false,
        lineStyle: { width: 1.5, color: SERIES_PALETTE[i % SERIES_PALETTE.length] },
        itemStyle: { color: SERIES_PALETTE[i % SERIES_PALETTE.length] },
        data: pts,
      };
    }),
  };
}
