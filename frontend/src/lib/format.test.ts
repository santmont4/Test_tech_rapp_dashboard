import { describe, expect, it } from "vitest";
import {
  daysBetween,
  fmtDate,
  fmtDateTime,
  fmtDuration,
  fmtInt,
  fmtPct,
  fmtSecondOfDay,
  fmtShare,
  fmtSigned,
  presetRange,
  secondOfDay,
  shiftLocal,
  toCsv,
  toLocalIso,
  withGapBreaks,
} from "./format";

describe("números", () => {
  it("separa miles con punto", () => {
    expect(fmtInt(3487039)).toBe("3.487.039");
    expect(fmtInt(0)).toBe("0");
    expect(fmtInt(999)).toBe("999");
    expect(fmtInt(-10604)).toBe("−10.604");
    expect(fmtInt(3271103.01)).toBe("3.271.103");
    expect(fmtInt(null)).toBe("—");
    expect(fmtInt(Number.NaN)).toBe("—");
  });
  it("muestra signo y flecha, no solo color", () => {
    expect(fmtSigned(14647)).toBe("↑ +14.647");
    expect(fmtSigned(-10604)).toBe("↓ −10.604");
    expect(fmtSigned(0)).toBe("0");
    expect(fmtSigned(-5, false)).toBe("−5");
  });
  it("porcentajes con coma decimal y signo", () => {
    expect(fmtPct(4.6935)).toBe("+4,7 %");
    expect(fmtPct(-68.04)).toBe("−68,0 %");
    expect(fmtPct(0.01)).toBe("0,0 %");
    expect(fmtPct(null)).toBe("—");
    expect(fmtShare(74.95)).toBe("75 %");
  });
});

describe("fechas en hora de Bogotá", () => {
  it("formatea instantes con offset", () => {
    expect(fmtDateTime("2026-02-10T15:26:50-05:00")).toBe("10 feb 2026, 15:26");
    expect(fmtDateTime("2026-02-10T15:26:50-05:00", true)).toBe("10 feb 2026, 15:26:50");
    expect(fmtDateTime("2026-02-10T20:26:50Z")).toBe("10 feb 2026, 15:26"); // UTC -> Bogotá
  });
  it("interpreta fechas sin offset como hora de Bogotá", () => {
    expect(fmtDateTime("2026-02-10T00:00:00")).toBe("10 feb 2026, 00:00");
    expect(fmtDate("2026-02-01")).toBe("1 feb 2026");
    expect(toLocalIso("2026-02-11T15:00:00-05:00")).toBe("2026-02-11T15:00:00");
  });
  it("hora del día", () => {
    expect(secondOfDay("2026-02-10T16:15:00-05:00")).toBe(58500);
    expect(fmtSecondOfDay(58500)).toBe("16:15");
  });
  it("duraciones legibles", () => {
    expect(fmtDuration(21900)).toBe("6 h 5 min");
    expect(fmtDuration(3600)).toBe("1 h");
    expect(fmtDuration(160)).toBe("2 min 40 s");
    expect(fmtDuration(10)).toBe("10 s");
  });
  it("desplaza días y lista los días de un rango", () => {
    expect(shiftLocal("2026-02-01T06:00:00", -1)).toBe("2026-01-31T06:00:00");
    expect(daysBetween("2026-02-09T23:00:00-05:00", "2026-02-11T01:00:00-05:00")).toEqual([
      "2026-02-09",
      "2026-02-10",
      "2026-02-11",
    ]);
  });
});

describe("rangos predefinidos", () => {
  const start = "2026-02-01T06:11:20-05:00";
  const end = "2026-02-11T15:00:00-05:00";
  it("último día completo: el anterior si el último no termina", () => {
    expect(presetRange("last-full-day", start, end)).toEqual({
      from: "2026-02-10T00:00:00",
      to: "2026-02-10T23:59:59",
    });
    expect(presetRange("last-full-day", start, "2026-02-10T23:59:50-05:00").from).toBe("2026-02-10T00:00:00");
  });
  it("todo, últimas 24 h y un día", () => {
    expect(presetRange("all", start, end)).toEqual({ from: "2026-02-01T06:11:20", to: "2026-02-11T15:00:00" });
    expect(presetRange("last-24h", start, end).from).toBe("2026-02-10T15:00:00");
    expect(presetRange("day", start, end, "2026-02-03")).toEqual({
      from: "2026-02-03T00:00:00",
      to: "2026-02-03T23:59:59",
    });
  });
});

describe("cortes de línea en los huecos", () => {
  const gap = { start: "2026-02-10T00:06:30-05:00", end: "2026-02-10T06:11:20-05:00", duration_seconds: 21890 };
  it("inserta un null entre los puntos que rodean un hueco", () => {
    const pts = [
      { t: "2026-02-10T00:06:20-05:00", v: 1 },
      { t: "2026-02-10T00:06:30-05:00", v: 2 },
      { t: "2026-02-10T06:11:20-05:00", v: 3 },
    ];
    expect(withGapBreaks(pts, [gap])).toEqual([
      ["2026-02-10T00:06:20-05:00", 1],
      ["2026-02-10T00:06:30-05:00", 2],
      ["2026-02-10T00:06:30-05:00", null],
      ["2026-02-10T06:11:20-05:00", 3],
    ]);
  });
  it("también corta con datos re-muestreados (el borde exacto no está)", () => {
    const pts = [
      { t: "2026-02-10T00:00:00-05:00", v: 1 },
      { t: "2026-02-10T06:00:00-05:00", v: 2 },
    ];
    expect(withGapBreaks(pts, [gap]).filter(([, v]) => v === null)).toHaveLength(1);
  });
  it("no corta por un hueco corto dentro de un tramo largo", () => {
    const short = { start: "2026-02-10T08:00:00-05:00", end: "2026-02-10T08:02:20-05:00", duration_seconds: 140 };
    const pts = [
      { t: "2026-02-10T08:00:00-05:00", v: 1 },
      { t: "2026-02-10T08:15:00-05:00", v: 2 },
    ];
    expect(withGapBreaks(pts, [short])).toHaveLength(2);
  });
  it("sin huecos no cambia nada", () => {
    expect(withGapBreaks([{ t: "2026-02-10T08:00:00-05:00", v: 1 }], [])).toEqual([["2026-02-10T08:00:00-05:00", 1]]);
  });
});

describe("CSV", () => {
  it("escapa comas y comillas, deja vacíos los null y agrega BOM", () => {
    const csv = toCsv(["a", "b"], [["x,y", 'di "hola"'], [1, null]]);
    expect(csv).toBe('\uFEFFa,b\n"x,y","di ""hola"""\n1,\n');
  });
});
