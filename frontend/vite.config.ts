/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

// En desarrollo, /api y /health van al backend local (sin CORS). En producción la URL de la
// API se fija con VITE_API_URL al compilar.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, ".", "VITE_");
  const target = env.VITE_PROXY_TARGET || "http://localhost:8000";
  return {
    plugins: [react()],
    server: { proxy: { "/api": target, "/health": target } },
    // ECharts (solo los módulos usados) es la mayor parte del bundle: ~290 KB con gzip.
    build: { chunkSizeWarningLimit: 1000 },
    test: { environment: "node" },
  };
});
