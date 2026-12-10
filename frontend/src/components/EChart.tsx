import { BarChart, LineChart, PieChart } from "echarts/charts";
import { GridComponent, LegendComponent, TooltipComponent } from "echarts/components";
import * as echarts from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import { useEffect, useRef } from "react";

echarts.use([BarChart, LineChart, PieChart, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer]);

export type ChartOption = echarts.EChartsCoreOption;

/** Thin ECharts wrapper (tree-shaken: only line/bar/pie). Re-renders when `option` changes and follows the container size. */
export default function EChart({ option, height = 300, dark = false }: { option: ChartOption; height?: number; dark?: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  const chart = useRef<echarts.ECharts | null>(null);
  useEffect(() => {
    if (!ref.current || typeof ResizeObserver === "undefined") return;
    chart.current = echarts.init(ref.current, dark ? "dark" : undefined);
    const ro = new ResizeObserver(() => chart.current?.resize());
    ro.observe(ref.current);
    return () => { ro.disconnect(); chart.current?.dispose(); chart.current = null; };
  }, [dark]);
  useEffect(() => { chart.current?.setOption({ backgroundColor: "transparent", ...option }, true); }, [option, dark]);
  return <div ref={ref} style={{ width: "100%", height }} role="img" />;
}
