import { api } from "../api/client";
import type { Range } from "../api/types";
import { fmtDate, fmtDateTime, fmtDuration, fmtShare, fmtTime } from "../lib/format";
import { useApi } from "../lib/useApi";
import { Card, Info, Status } from "./Status";

/** Panel lateral de calidad de datos (/quality): cobertura, huecos y variaciones excluidas. */
export function QualityPanel({ range }: { range: Range }) {
  const q = useApi((s) => api.quality(range, s), [range.from, range.to]);
  return (
    <aside className="stack aside" aria-label="Calidad de datos">
      <Status loading={q.loading} error={q.error}>
        {q.data && (
          <>
            <Card>
              <div className="stat-label">
                Tiempo con datos <Info text="Porcentaje del rango en el que el monitor registró lecturas." />
              </div>
              <div className="stat-value">{fmtShare(q.data.range.coverage_pct)}</div>
              <p className="muted small">
                Una lectura cada {q.data.step_seconds} s; los huecos no se rellenan.
              </p>
            </Card>
            <Card>
              <div className="stat-label">
                Huecos sin datos{" "}
                <Info text="Tramos en los que el monitor no registró. Los de madrugada se repiten cada noche." />
              </div>
              <div className="stat-value">{q.data.range.n_gaps}</div>
              <p className="muted small">
                {q.data.range.n_night_gaps} de madrugada · {q.data.range.n_short_gaps} {q.data.range.n_short_gaps === 1 ? "corto" : "cortos"} ·{" "}
                {fmtDuration(q.data.range.gap_seconds)} sin datos en total. La causa no se conoce.
              </p>
            </Card>
            <Card>
              <div className="stat-label">
                Variaciones excluidas{" "}
                <Info text="Cambios que cruzan un hueco: no son un cambio real en 10 s, así que no entran en los cálculos." />
              </div>
              <div className="stat-value">{q.data.range.excluded_changes}</div>
            </Card>
            {q.data.gaps.length > 0 && (
              <Card title="Huecos del rango">
                <ul className="gap-list">
                  {q.data.gaps.slice(0, 12).map((g) => (
                    <li key={g.start}>
                      <span className={`badge ${g.kind}`}>{g.kind === "night" ? "Madrugada" : "Corto"}</span>{" "}
                      {fmtDateTime(g.start)} → {fmtTime(g.end)} ({fmtDuration(g.duration_seconds)})
                    </li>
                  ))}
                </ul>
                {q.data.gaps.length > 12 && <p className="muted small">y {q.data.gaps.length - 12} más.</p>}
              </Card>
            )}
            {q.data.days.length > 1 && (
              <Card title="Cobertura por día">
                <table className="table compact">
                  <thead>
                    <tr>
                      <th scope="col">Día</th>
                      <th scope="col">Con datos</th>
                      <th scope="col">Huecos</th>
                    </tr>
                  </thead>
                  <tbody>
                    {q.data.days.map((d) => (
                      <tr key={d.date}>
                        <td>{fmtDate(d.date)}</td>
                        <td>{fmtShare(d.coverage_pct)}</td>
                        <td>{d.n_gaps}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Card>
            )}
          </>
        )}
      </Status>
    </aside>
  );
}
