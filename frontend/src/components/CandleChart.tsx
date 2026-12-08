import { useEffect, useRef } from "react";
import {
  ColorType,
  createChart,
  type IChartApi,
  type ISeriesApi,
  type SeriesMarker,
  type Time,
  type UTCTimestamp,
} from "lightweight-charts";
import type { Candle, Flag } from "../types";

interface Props {
  candles: Candle[];
  flags: Flag[];
}

export function CandleChart({ candles, flags }: Props) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const seriesRef = useRef<ISeriesApi<"Candlestick"> | null>(null);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const chart = createChart(container, {
      width: container.clientWidth,
      height: 360,
      layout: {
        background: { type: ColorType.Solid, color: "transparent" },
        textColor: "#94a3b8",
      },
      grid: {
        vertLines: { color: "rgba(148,163,184,0.08)" },
        horzLines: { color: "rgba(148,163,184,0.08)" },
      },
      rightPriceScale: { borderColor: "#1e293b" },
      timeScale: { borderColor: "#1e293b", timeVisible: true, secondsVisible: false },
      crosshair: { mode: 0 },
    });

    const series = chart.addCandlestickSeries({
      upColor: "#22c55e",
      downColor: "#ef4444",
      borderVisible: false,
      wickUpColor: "#22c55e",
      wickDownColor: "#ef4444",
    });

    chartRef.current = chart;
    seriesRef.current = series;

    const observer = new ResizeObserver((entries) => {
      for (const entry of entries) {
        chart.applyOptions({ width: entry.contentRect.width });
      }
    });
    observer.observe(container);

    return () => {
      observer.disconnect();
      chart.remove();
      chartRef.current = null;
      seriesRef.current = null;
    };
  }, []);

  useEffect(() => {
    const series = seriesRef.current;
    const chart = chartRef.current;
    if (!series || !chart) return;

    const data = candles.map((candle) => ({
      time: candle.ts as UTCTimestamp,
      open: candle.open,
      high: candle.high,
      low: candle.low,
      close: candle.close,
    }));
    series.setData(data);

    const inRange = (ts: number) =>
      candles.length > 0 && ts >= candles[0].ts && ts <= candles[candles.length - 1].ts;

    const markers: SeriesMarker<Time>[] = [];
    for (const flag of flags) {
      const markerTs = flag.breakout_ts ?? flag.flag_end_ts;
      if (!inRange(markerTs)) continue;
      markers.push({
        time: markerTs as UTCTimestamp,
        position: flag.direction === "bull" ? "belowBar" : "aboveBar",
        color: flag.direction === "bull" ? "#22c55e" : "#ef4444",
        shape: flag.direction === "bull" ? "arrowUp" : "arrowDown",
        text: flag.status === "forming" ? `${flag.direction} …` : flag.direction,
      });
    }
    markers.sort((a, b) => (a.time as number) - (b.time as number));

    series.setMarkers(markers);
    chart.timeScale().fitContent();
  }, [candles, flags]);

  return (
    <div className="relative">
      <div ref={containerRef} className="h-[360px] w-full" />
      {candles.length === 0 && (
        <p className="absolute inset-0 flex items-center justify-center text-sm text-slate-500">
          Sin velas disponibles.
        </p>
      )}
    </div>
  );
}
