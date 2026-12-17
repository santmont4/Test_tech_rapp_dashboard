import { BarChart, LineChart, ScatterChart } from "echarts/charts";
import {
  DataZoomComponent,
  GridComponent,
  LegendComponent,
  MarkAreaComponent,
  MarkLineComponent,
  ToolboxComponent,
  TooltipComponent,
} from "echarts/components";
import * as echarts from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import { forwardRef, useEffect, useImperativeHandle, useRef } from "react";

// Solo los módulos que se usan: el bundle queda bastante más chico que importando todo ECharts.
echarts.use([
  LineChart,
  BarChart,
  ScatterChart,
  GridComponent,
  TooltipComponent,
  LegendComponent,
  DataZoomComponent,
  MarkAreaComponent,
  MarkLineComponent,
  ToolboxComponent,
  CanvasRenderer,
]);

export type ChartOption = echarts.EChartsCoreOption;

export interface ChartHandle {
  /** PNG del gráfico como data URL (fondo blanco). */
  toPng: () => string | null;
}

interface Props {
  option: ChartOption;
  height?: number;
  label: string; // descripción accesible del gráfico
  onZoom?: (startMs: number, endMs: number) => void;
}

export const Chart = forwardRef<ChartHandle, Props>(function Chart(
  { option, height = 320, label, onZoom },
  ref,
) {
  const el = useRef<HTMLDivElement>(null);
  const chart = useRef<echarts.ECharts | null>(null);
  const zoomCb = useRef(onZoom);
  useEffect(() => {
    zoomCb.current = onZoom;
  }, [onZoom]);

  useEffect(() => {
    if (!el.current) return;
    const instance = echarts.init(el.current);
    chart.current = instance;
    instance.on("datazoom", () => {
      // Ventana visible en milisegundos del eje de tiempo.
      const axis = (instance.getOption() as { dataZoom?: { startValue?: number; endValue?: number }[] })
        .dataZoom?.[0];
      if (axis?.startValue !== undefined && axis?.endValue !== undefined) {
        zoomCb.current?.(axis.startValue, axis.endValue);
      }
    });
    const resize = new ResizeObserver(() => instance.resize());
    resize.observe(el.current);
    return () => {
      resize.disconnect();
      instance.dispose();
      chart.current = null;
    };
  }, []);

  useEffect(() => {
    const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    chart.current?.setOption({ animation: !reduced, ...option }, { notMerge: true });
  }, [option]);

  useImperativeHandle(ref, () => ({
    toPng: () =>
      chart.current?.getDataURL({ type: "png", pixelRatio: 2, backgroundColor: "#FFFFFF" }) ?? null,
  }));

  return <div ref={el} role="img" aria-label={label} style={{ width: "100%", height }} />;
});
