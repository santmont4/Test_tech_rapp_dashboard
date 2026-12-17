import { useMemo, useState } from "react";
import { api } from "./api/client";
import type { Granularity, Range } from "./api/types";
import { ChatPanel } from "./components/ChatPanel";
import { FilterBar, type Filters } from "./components/FilterBar";
import { Limitations } from "./components/Limitations";
import { Sidebar, type Section } from "./components/Sidebar";
import { Status } from "./components/Status";
import { presetRange } from "./lib/format";
import { useApi } from "./lib/useApi";
import { Algorithms } from "./sections/Algorithms";
import { Changes } from "./sections/Changes";
import { Comparisons } from "./sections/Comparisons";
import { Overview } from "./sections/Overview";

const TITLES: Record<Section, string> = {
  overview: "Visión general",
  changes: "Variaciones",
  compare: "Comparativas",
  algorithms: "Algoritmos",
};

export default function App() {
  const metrics = useApi((signal) => api.metrics(signal), []);
  const [section, setSection] = useState<Section>("overview");
  const [menuOpen, setMenuOpen] = useState(false);
  const [chatOpen, setChatOpen] = useState(false);
  const [filters, setFilters] = useState<Filters>({ preset: "last-full-day", granularity: "1min" });

  const metric = metrics.data?.metrics[0] ?? null;
  // Rango global: lo usan todas las pantallas y el chatbot.
  const range: Range | null = useMemo(() => {
    if (!metric) return null;
    if (filters.preset === "custom" && filters.custom) return filters.custom;
    return presetRange(filters.preset, metric.start, metric.end, filters.day);
  }, [metric, filters]);

  const granularity: Granularity = filters.granularity;
  const applyRange = (r: Range) => setFilters((f) => ({ ...f, preset: "custom", custom: r }));

  return (
    <div className="layout">
      <Sidebar
        section={section}
        open={menuOpen}
        onSelect={(s) => {
          setSection(s);
          setMenuOpen(false);
        }}
        onClose={() => setMenuOpen(false)}
        onChat={() => {
          setChatOpen(true);
          setMenuOpen(false);
        }}
      />
      <main className="main">
        <header className="topbar">
          <button
            className="hamburger"
            aria-label="Abrir menú"
            aria-expanded={menuOpen}
            onClick={() => setMenuOpen(true)}
          >
            ☰
          </button>
          <h1>{TITLES[section]}</h1>
        </header>
        <Status loading={metrics.loading} error={metrics.error} empty={!metric}>
          {metric && range && (
            <>
              <FilterBar metric={metric} filters={filters} range={range} onChange={setFilters} />
              <Limitations />
              {section === "overview" && (
                <Overview
                  range={range}
                  granularity={granularity}
                  metrics={metrics.data?.metrics ?? []}
                  onApplyRange={applyRange}
                />
              )}
              {section === "changes" && <Changes range={range} granularity={granularity} />}
              {section === "compare" && <Comparisons range={range} metric={metric} />}
              {section === "algorithms" && <Algorithms range={range} granularity={granularity} />}
            </>
          )}
        </Status>
      </main>
      <ChatPanel open={chatOpen} onOpen={() => setChatOpen(true)} onClose={() => setChatOpen(false)} range={range} />
    </div>
  );
}
