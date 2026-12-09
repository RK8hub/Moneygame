import { useEffect, useState } from "react";
import type { InstrumentDetail as Detail } from "../types";
import { fmtCountdown, fmtPct, fmtPrice, fmtTime, resolutionSeconds, sentimentLabel } from "../format";
import { CandleChart } from "./CandleChart";
import { Icon } from "./Icon";

interface LiveInfo {
  phase: string;
  source: string | null;
  lastUpdate: number | null;
  resetKey: number;
}

function liveLabel(live?: LiveInfo): { text: string; className: string } {
  if (!live || live.phase === "offline") {
    return { text: "SIN LIVE", className: "border-slate-600/40 bg-slate-500/10 text-slate-400" };
  }
  if (live.phase === "live") {
    if (live.source === "mock") {
      return { text: "SIMULADO", className: "border-sky-500/30 bg-sky-500/10 text-sky-300" };
    }
    return {
      text: "EN VIVO",
      className: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
    };
  }
  if (live.phase === "polling") {
    return { text: "POLLING", className: "border-amber-500/30 bg-amber-500/10 text-amber-300" };
  }
  return { text: "CONECTANDO", className: "border-sky-500/30 bg-sky-500/10 text-sky-300" };
}

function sourceLabel(source: string | null): string {
  if (source === "stream") return "Capital.com · WebSocket";
  if (source === "poll") return "Capital.com · REST";
  if (source === "mock") return "Datos simulados";
  return "Sin conexión";
}

export function InstrumentDetail({
  detail,
  live,
  resolution: resolutionProp,
  toggleLive,
}: {
  detail: Detail;
  live?: LiveInfo;
  resolution?: string;
  toggleLive?: () => Promise<void>;
}) {
  const changeColor =
    detail.change_pct == null
      ? "text-slate-400"
      : detail.change_pct >= 0
        ? "text-emerald-400"
        : "text-rose-400";

  const badge = liveLabel(live);
  const resolution = resolutionProp ?? detail.resolution ?? "MINUTE_15";
  const lastCandle = detail.candles_15m[detail.candles_15m.length - 1] ?? null;
  const activeFlags = detail.flags.filter((flag) => flag.status === "forming").length;
  const [now, setNow] = useState(() => Math.floor(Date.now() / 1000));
  useEffect(() => {
    const id = window.setInterval(() => setNow(Math.floor(Date.now() / 1000)), 1000);
    return () => window.clearInterval(id);
  }, []);
  const resSec = resolutionSeconds(resolution);
  const countdown = lastCandle ? Math.max(0, lastCandle.ts + resSec - now) : null;

  return (
    <div className="flex h-full min-h-0 flex-col">
      <header className="shrink-0 border-b border-[#202936] bg-[#0d1219] px-4 py-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-lg font-semibold tracking-wide text-slate-100">
                {detail.symbol}
              </h1>
              <span className="rounded border border-[#2a3546] bg-[#10161f] px-1.5 py-0.5 text-[9px] uppercase tracking-wide text-slate-500">
                {detail.kind}
              </span>
            <div className="flex items-center gap-1.5">
              <span
                className={`inline-flex items-center gap-1.5 rounded border px-1.5 py-0.5 text-[9px] font-semibold tracking-wide ${badge.className}`}
              >
                <span className="inline-block h-1.5 w-1.5 animate-pulse rounded-full bg-current" />
                {badge.text}
              </span>
              <button
                type="button"
                onClick={() => toggleLive?.()}
                disabled={!live}
                className="flex items-center gap-1.5 rounded border px-1.5 py-0.5 text-[9px] font-semibold tracking-wide transition hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-50"
                title={live ? (live.phase === "offline" ? "Activar en vivo" : "Desactivar en vivo") : "SIN LIVE"}
              >
                {live?.phase === "offline" ? "ACTIVAR" : "DETENER"}
              </button>
            </div>
            </div>
            <p className="mt-0.5 truncate text-[11px] text-slate-500" title={detail.name}>
              {detail.name}
            </p>
          </div>

          <div className="flex shrink-0 items-start gap-6 text-right">
            <div>
              <p className="text-xl font-semibold tabular-nums text-slate-100">
                {fmtPrice(detail.last_price)}
              </p>
              <p className={`text-[11px] tabular-nums ${changeColor}`}>
                {fmtPct(detail.change_pct)} <span className="text-slate-600">· 24h</span>
              </p>
            </div>
            <div className="hidden border-l border-[#202936] pl-4 sm:block">
              <p className="text-[9px] uppercase tracking-[0.12em] text-slate-500">Sentimiento</p>
              <p className="mt-0.5 text-[11px] font-medium text-slate-300">
                {sentimentLabel(detail.sentiment)}{" "}
                <span className="tabular-nums text-slate-500">
                  ({detail.sentiment.toFixed(2)})
                </span>
              </p>
            </div>
          </div>
        </div>

        <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-[10px] text-slate-500">
          <span className="flex items-center gap-1">
            <Icon name="pulse" size={11} className="text-emerald-400" />
            {sourceLabel(live?.source ?? null)}
          </span>
          <span className="flex items-center gap-1">
            <Icon name="clock" size={11} />
            {live?.lastUpdate != null ? `Actualizado ${fmtTime(live.lastUpdate)}` : "Sin actualizar"}
          </span>
          <span className="flex items-center gap-1">
            <Icon name="flag" size={11} />
            {detail.flags.length} banderas · {activeFlags} en formación
          </span>
        </div>
      </header>

      <div className="flex min-h-0 flex-1 flex-col p-3 lg:p-4">
        <div className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-md border border-[#202936] bg-[#0d1219]">
          <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-[#202936] px-3 py-2">
            <div className="flex items-center gap-2">
              <span className="rounded border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[10px] font-semibold text-emerald-300">
                {resolution.replace("_", " ")}
              </span>
              <span className="text-[10px] tabular-nums text-slate-500">
                {detail.candles_15m.length} velas
              </span>
              <span className="h-3 w-px bg-[#202936]" />
              <span className="flex items-center gap-2 text-[10px] text-slate-500">
                <span className="flex items-center gap-1">
                  <Icon name="arrow-up" size={9} className="text-emerald-400" />
                  Bull
                </span>
                <span className="flex items-center gap-1">
                  <Icon name="arrow-down" size={9} className="text-rose-400" />
                  Bear
                </span>
              </span>
            </div>
            <span className="flex items-center gap-3">
              {countdown != null && (
                <span className="flex items-center gap-1 rounded border border-[#2a3546] bg-[#10161f] px-1.5 py-0.5 text-[10px] tabular-nums text-slate-300">
                  <Icon name="clock" size={11} className="text-amber-400" />
                  Cierra en {fmtCountdown(countdown)}
                </span>
              )}
              <span className="flex items-center gap-1 text-[10px] text-slate-500">
                <Icon name="candles" size={12} />
                Velas japonesas
              </span>
            </span>
          </div>

          <div className="min-h-[320px] flex-1 px-1 pb-1">
            <CandleChart
              epic={detail.epic}
              candles={detail.candles_15m}
              flags={detail.flags}
              lastCandle={lastCandle}
              resolution={resolution}
              resetKey={live?.resetKey ?? 0}
            />
          </div>

          {lastCandle && (
            <div className="flex shrink-0 flex-wrap items-center gap-x-4 gap-y-1 border-t border-[#202936] px-3 py-2 text-[10px] tabular-nums text-slate-500">
              <span>
                O <b className="font-medium text-slate-300">{fmtPrice(lastCandle.open)}</b>
              </span>
              <span>
                H <b className="font-medium text-emerald-400">{fmtPrice(lastCandle.high)}</b>
              </span>
              <span>
                L <b className="font-medium text-rose-400">{fmtPrice(lastCandle.low)}</b>
              </span>
              <span>
                C <b className="font-medium text-slate-300">{fmtPrice(lastCandle.close)}</b>
              </span>
              <span className="ml-auto hidden sm:inline">
                Última vela {fmtTime(lastCandle.ts)}
              </span>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
