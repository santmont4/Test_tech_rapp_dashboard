import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, api, buildUrl, request } from "./client";

function respond(status: number, body: unknown, headers: Record<string, string> = {}) {
  return vi.fn().mockResolvedValue(
    new Response(typeof body === "string" ? body : JSON.stringify(body), {
      status,
      headers: { "Content-Type": "application/json", ...headers },
    }),
  );
}

describe("buildUrl", () => {
  it("agrega solo los parámetros con valor", () => {
    expect(buildUrl("", "/api/v1/series", { from: "2026-02-10T00:00:00", to: undefined, granularity: "1min", x: "" })).toBe(
      "/api/v1/series?from=2026-02-10T00%3A00%3A00&granularity=1min",
    );
    expect(buildUrl("https://api.example.com", "/health")).toBe("https://api.example.com/health");
  });
});

describe("request", () => {
  beforeEach(() => vi.stubEnv("VITE_API_URL", "https://api.example.com/"));
  afterEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
  });

  it("usa VITE_API_URL y devuelve el JSON", async () => {
    const fetchMock = respond(200, { metrics: [] });
    vi.stubGlobal("fetch", fetchMock);
    await expect(api.metrics()).resolves.toEqual({ metrics: [] });
    expect(fetchMock.mock.calls[0][0]).toBe("https://api.example.com/api/v1/metrics");
  });

  it("envía el rango y la granularidad en la query", async () => {
    const fetchMock = respond(200, {});
    vi.stubGlobal("fetch", fetchMock);
    await api.series({ from: "2026-02-10T00:00:00", to: "2026-02-10T23:59:59" }, "5min");
    const url = new URL(fetchMock.mock.calls[0][0]);
    expect(url.pathname).toBe("/api/v1/series");
    expect(url.searchParams.get("from")).toBe("2026-02-10T00:00:00");
    expect(url.searchParams.get("granularity")).toBe("5min");
    expect(url.searchParams.get("max_points")).toBe("1000");
  });

  it("POST con cuerpo JSON (chat con el rango visible)", async () => {
    const fetchMock = respond(200, { answer: "ok" });
    vi.stubGlobal("fetch", fetchMock);
    await api.chat("resumen", { from: "2026-02-10T00:00:00", to: "2026-02-10T23:59:59" });
    const [, init] = fetchMock.mock.calls[0];
    expect(init.method).toBe("POST");
    expect(init.headers).toEqual({ "Content-Type": "application/json" });
    expect(JSON.parse(init.body)).toEqual({ message: "resumen", from: "2026-02-10T00:00:00", to: "2026-02-10T23:59:59" });
  });

  it("convierte el error uniforme de la API en ApiError con su mensaje", async () => {
    vi.stubGlobal(
      "fetch",
      respond(404, { error: { code: "NO_DATA_IN_RANGE", message: "No hay datos en el rango pedido.", details: { a: 1 } } }),
    );
    const err = await request("/x").catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({ status: 404, code: "NO_DATA_IN_RANGE", message: "No hay datos en el rango pedido.", details: { a: 1 } });
  });

  it("429: guarda Retry-After", async () => {
    vi.stubGlobal(
      "fetch",
      respond(429, { error: { code: "RATE_LIMITED", message: "Espera 42 s." } }, { "Retry-After": "42" }),
    );
    await expect(request("/x")).rejects.toMatchObject({ status: 429, code: "RATE_LIMITED", retryAfter: 42 });
  });

  it("error sin JSON: mensaje genérico en español", async () => {
    vi.stubGlobal("fetch", respond(502, "Bad gateway"));
    await expect(request("/x")).rejects.toMatchObject({ status: 502, code: "HTTP_ERROR", message: "El servidor respondió con un error (502)." });
  });

  it("sin conexión: ApiError NETWORK", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    await expect(request("/x")).rejects.toMatchObject({ status: 0, code: "NETWORK" });
  });

  it("una cancelación se propaga tal cual", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new DOMException("aborted", "AbortError")));
    await expect(request("/x")).rejects.toMatchObject({ name: "AbortError" });
  });
});
