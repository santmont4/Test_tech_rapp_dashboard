// Cliente de la API. Todo dato del panel sale de aquí: el frontend no calcula estadísticas.
import type {
  AlgorithmInfo,
  AlgorithmResult,
  ChangesResponse,
  ChatResponse,
  Comparison,
  DailyProfiles,
  DataQualityReport,
  DayComparison,
  Granularity,
  MetricInfo,
  Range,
  SeriesResponse,
  Summary,
} from "./types";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details: Record<string, unknown> = {},
    readonly retryAfter: number | null = null,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

type Query = Record<string, string | number | undefined | null>;

export interface RequestOptions {
  method?: "GET" | "POST";
  query?: Query;
  body?: unknown;
  signal?: AbortSignal;
}

/** URL base: VITE_API_URL en producción; vacía en desarrollo (proxy de Vite). */
export function apiBase(): string {
  return (import.meta.env.VITE_API_URL ?? "").replace(/\/+$/, "");
}

export function buildUrl(base: string, path: string, query: Query = {}): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== null && value !== "") params.set(key, String(value));
  }
  const qs = params.toString();
  return `${base}${path}${qs ? `?${qs}` : ""}`;
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = "GET", query, body, signal } = options;
  let response: Response;
  try {
    response = await fetch(buildUrl(apiBase(), path, query), {
      method,
      signal,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new ApiError(
      0,
      "NETWORK",
      "No se pudo conectar con el servidor. Revisa que la API esté encendida.",
    );
  }
  if (response.ok) return (await response.json()) as T;

  // Errores de la API: {"error": {"code", "message", "details"}}, con mensaje en español.
  let code = "HTTP_ERROR";
  let message = `El servidor respondió con un error (${response.status}).`;
  let details: Record<string, unknown> = {};
  try {
    const payload = (await response.json()) as {
      error?: { code?: string; message?: string; details?: Record<string, unknown> };
    };
    if (payload.error) {
      code = payload.error.code ?? code;
      message = payload.error.message ?? message;
      details = payload.error.details ?? {};
    }
  } catch {
    // cuerpo no JSON: se queda el mensaje genérico
  }
  const retry = response.headers.get("Retry-After");
  throw new ApiError(response.status, code, message, details, retry ? Number(retry) : null);
}

const API = "/api/v1";
const rangeQuery = (r: Range) => ({ from: r.from, to: r.to });

export const api = {
  metrics: (signal?: AbortSignal) =>
    request<{ metrics: MetricInfo[] }>(`${API}/metrics`, { signal }),
  series: (r: Range, granularity: Granularity, signal?: AbortSignal, maxPoints = 1000) =>
    request<SeriesResponse>(`${API}/series`, {
      query: { ...rangeQuery(r), granularity, max_points: maxPoints },
      signal,
    }),
  deltas: (r: Range, granularity: Granularity, signal?: AbortSignal) =>
    request<SeriesResponse>(`${API}/deltas`, {
      query: { ...rangeQuery(r), granularity, max_points: 1000 },
      signal,
    }),
  summary: (r: Range, signal?: AbortSignal) =>
    request<Summary>(`${API}/summary`, { query: rangeQuery(r), signal }),
  changes: (
    r: Range,
    granularity: Granularity,
    top: number,
    direction: "abs" | "up" | "down",
    signal?: AbortSignal,
  ) =>
    request<ChangesResponse>(`${API}/changes`, {
      query: { ...rangeQuery(r), granularity, top, direction },
      signal,
    }),
  quality: (r: Range, signal?: AbortSignal) =>
    request<DataQualityReport>(`${API}/quality`, { query: rangeQuery(r), signal }),
  compare: (a: Range, b: Range, signal?: AbortSignal) =>
    request<Comparison>(`${API}/compare`, { method: "POST", body: { a, b }, signal }),
  compareDays: (dayA: string, dayB: string, signal?: AbortSignal) =>
    request<DayComparison>(`${API}/compare/days`, {
      method: "POST",
      body: { day_a: dayA, day_b: dayB },
      signal,
    }),
  dailyProfile: (r: Range, signal?: AbortSignal) =>
    request<DailyProfiles>(`${API}/daily-profile`, { query: rangeQuery(r), signal }),
  catalog: (signal?: AbortSignal) => request<AlgorithmInfo[]>(`${API}/analysis/catalog`, { signal }),
  runAlgorithm: (
    id: string,
    r: Range,
    granularity: Granularity,
    params: Record<string, number>,
    signal?: AbortSignal,
  ) =>
    request<AlgorithmResult>(`${API}/analysis/${id}`, {
      method: "POST",
      body: { ...rangeQuery(r), granularity, ...params },
      signal,
    }),
  chat: (message: string, r: Range | null, signal?: AbortSignal) =>
    request<ChatResponse>(`${API}/chat`, {
      method: "POST",
      body: { message, ...(r ? rangeQuery(r) : {}) },
      signal,
    }),
};
