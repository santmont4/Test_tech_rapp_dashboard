// Tipos de las respuestas de la API (/api/v1). Reflejan los modelos Pydantic del backend.

export type Granularity = "10s" | "1min" | "5min" | "10min" | "15min" | "30min" | "1h";

export interface Point {
  t: string;
  v: number;
}

export interface Gap {
  start: string; // último punto antes del hueco
  end: string; // primer punto después
  duration_seconds: number;
}

export interface ExcludedChange extends Gap {
  delta: number;
}

export interface DataQuality {
  excluded_intervals: number;
  excluded: ExcludedChange[];
}

export interface MetricInfo {
  name: string;
  start: string;
  end: string;
  n_points: number;
  step_seconds: number;
  n_gaps: number;
}

export interface SeriesResponse {
  metric: string;
  granularity: string;
  from: string;
  to: string;
  n_original: number;
  n_returned: number;
  downsampled: boolean;
  points: Point[];
  gaps: Gap[];
  quality: DataQuality | null;
}

export interface Summary {
  metric: string;
  start: string;
  end: string;
  n_points: number;
  first_value: number;
  last_value: number;
  min_value: number;
  min_at: string;
  max_value: number;
  max_at: string;
  mean: number;
  median: number;
  std: number | null;
  abs_change: number;
  pct_change: number | null;
  up_intervals: number;
  down_intervals: number;
  flat_intervals: number;
  quality: DataQuality;
}

export interface Change {
  timestamp: string;
  value: number;
  delta: number;
  pct_delta: number | null;
}

export interface ChangesResponse {
  granularity: string;
  items: Change[];
  quality: DataQuality;
}

export interface QualityStats {
  start: string;
  end: string;
  n_points: number;
  coverage_pct: number;
  n_gaps: number;
  n_night_gaps: number;
  n_short_gaps: number;
  gap_seconds: number;
  excluded_changes: number;
}

export interface QualityGap extends ExcludedChange {
  kind: "night" | "short";
}

export interface DataQualityReport {
  step_seconds: number;
  range: QualityStats;
  days: (QualityStats & { date: string })[];
  gaps: QualityGap[];
}

export interface Comparison {
  a: Summary;
  b: Summary;
  mean_diff: number;
  mean_pct_diff: number | null;
  net_change_a: number;
  net_change_b: number;
  data_quality_a: QualityStats;
  data_quality_b: QualityStats;
  warnings: string[];
}

export interface DayComparison {
  comparison: Comparison;
  aligned: {
    granularity: string;
    n_slots_a: number;
    n_slots_b: number;
    n_common_slots: number;
    mean_a: number | null;
    mean_b: number | null;
    mean_diff: number | null;
    mean_pct_diff: number | null;
    biggest_diff: { second_of_day: number; value_a: number; value_b: number; diff: number } | null;
  };
}

export interface DailyProfiles {
  metric: string;
  granularity: string;
  n_points: number;
  days: {
    date: string;
    points: { t: string; second_of_day: number; v: number }[];
    gaps: Gap[];
  }[];
}

export interface AlgorithmParam {
  name: string;
  type: "int" | "float";
  default: number;
  min: number;
  max: number;
  description: string;
}

export interface AlgorithmInfo {
  id: string;
  name: string;
  what_it_does: string;
  when_to_use: string;
  limitations: string;
  params: AlgorithmParam[];
}

export interface AlgorithmResult {
  algorithm: string;
  params: Record<string, number | string>;
  headline: string;
  quality?: DataQuality | null;
  // Campos según el algoritmo:
  points?: { t: string; v: number; smoothed?: number | null; expected?: number | null; lower?: number | null; upper?: number | null; score?: number | null }[];
  anomalies?: { timestamp: string; value: number; score: number; direction: "up" | "down"; expected?: number }[];
  events?: { start: string; end: string; n_points: number; net_change: number }[];
  forecast?: { t: string; v: number; lower: number; upper: number }[];
  slope_per_minute?: number;
  r2?: number | null;
  warning?: string | null;
  indicative?: boolean;
  changepoints?: { timestamp: string; direction: "acceleration" | "deceleration" }[];
  reference_days?: number;
  unscored_points?: number;
}

export interface ChatResponse {
  answer: string;
  intent: string;
  data: Record<string, unknown>;
  source: string[];
  suggestions: string[];
  found: boolean;
  range_used: { from: string; to: string; origin: string } | null;
}

/** Rango global del panel. Fechas ISO sin offset: la API las interpreta en hora de Bogotá. */
export interface Range {
  from: string;
  to: string;
}
