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
  epic: string;
  candles: Candle[];
  flags: Flag[];
  lastCandle?: Candle | null;
  resetKey?: number;
}

function toSeriesCandle(candle: Candle) {
  return {
    time: candle.ts as UTCTimestamp,
    open: candle.open,
    high: candle.high,
    low: candle.low,
    close: candle.close,
  };
}

export function CandleChart({ epic, candles, flags, lastCandle, resetKey }: Props) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const seriesRef = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const firstTs = candles[0]?.ts;
  const lastTs = candles[candles.length - 1]?.ts;

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const chart = createChart(container, {
      width: container.clientWidth,
      height: container.clientHeight || 360,
      layout: {
        background: { type: ColorType.Solid, color: "transparent" },
        textColor: "#7d8b9f",
        fontFamily:
          'Inter, ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif',
        fontSize: 11,
      },
      grid: {
        vertLines: { color: "rgba(125,139,159,0.06)" },
        horzLines: { color: "rgba(125,139,159,0.06)" },
      },
      rightPriceScale: {
        borderColor: "#202936",
        scaleMargins: { top: 0.08, bottom: 0.08 },
      },
      timeScale: {
        borderColor: "#202936",
        timeVisible: true,
        secondsVisible: false,
        rightOffset: 4,
      },
      crosshair: {
        mode: 0,
        vertLine: { color: "rgba(148,163,184,0.35)", labelBackgroundColor: "#1b2431" },
        horzLine: { color: "rgba(148,163,184,0.35)", labelBackgroundColor: "#1b2431" },
      },
    });

    const series = chart.addCandlestickSeries({
      upColor: "#22c55e",
      downColor: "#ef4444",
      borderVisible: false,
      wickUpColor: "#22c55e",
      wickDownColor: "#ef4444",
      priceLineColor: "#475569",
    });

    chartRef.current = chart;
    seriesRef.current = series;

    const observer = new ResizeObserver((entries) => {
      for (const entry of entries) {
        chart.applyOptions({
          width: entry.contentRect.width,
          height: entry.contentRect.height || 360,
        });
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
    series.setData(candles.map(toSeriesCandle));
    chart.timeScale().fitContent();
    // Only a new instrument or a fresh snapshot should rebuild the series.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [epic, resetKey]);

  useEffect(() => {
    const series = seriesRef.current;
    if (!series || !lastCandle) return;
    series.update(toSeriesCandle(lastCandle));
  }, [lastCandle]);

  useEffect(() => {
    const series = seriesRef.current;
    if (!series) return;

    const inRange = (ts: number) =>
      firstTs !== undefined && lastTs !== undefined && ts >= firstTs && ts <= lastTs;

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
  }, [flags, firstTs, lastTs]);

  return (
    <div className="relative h-full min-h-[320px] w-full">
      <div ref={containerRef} className="h-full w-full" />
      {candles.length === 0 && (
        <p className="absolute inset-0 flex items-center justify-center text-sm text-slate-500">
          Sin velas disponibles.
        </p>
      )}
    </div>
  );
}
