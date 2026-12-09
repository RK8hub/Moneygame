import type { InstrumentDetail } from "../types";
import { FlagBadge } from "./FlagBadge";
import { Icon, type IconName } from "./Icon";
import { NewsList } from "./NewsList";
import { PredictionCard } from "./PredictionCard";

interface LiveInfo {
  phase: string;
  source: string | null;
  lastUpdate: number | null;
}

function SectionTitle({
  icon,
  title,
  count,
}: {
  icon: IconName;
  title: string;
  count?: number;
}) {
  return (
    <div className="flex items-center justify-between gap-2">
      <h2 className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-[0.16em] text-slate-400">
        <Icon name={icon} size={12} className="text-slate-500" />
        {title}
      </h2>
      {count !== undefined && (
        <span className="rounded border border-[#2a3546] bg-[#10161f] px-1.5 py-0.5 text-[10px] tabular-nums text-slate-400">
          {count}
        </span>
      )}
    </div>
  );
}

function liveState(live: LiveInfo) {
  if (live.phase === "live") {
    return {
      text: live.source === "mock" ? "SIMULADO" : "EN VIVO",
      dot: live.source === "mock" ? "bg-sky-400" : "bg-emerald-400",
      textColor: live.source === "mock" ? "text-sky-300" : "text-emerald-300",
    };
  }
  if (live.phase === "polling") {
    return { text: "POLLING", dot: "bg-amber-400", textColor: "text-amber-300" };
  }
  if (live.phase === "connecting") {
    return { text: "CONECTANDO", dot: "bg-sky-400", textColor: "text-sky-300" };
  }
  return { text: "SIN LIVE", dot: "bg-slate-500", textColor: "text-slate-400" };
}

function flagKey(flag: InstrumentDetail["flags"][number]): string {
  return `${flag.resolution}:${flag.direction}:${flag.pole_start_ts}:${flag.flag_end_ts}`;
}

export function AnalysisRail({ detail, live }: { detail: InstrumentDetail; live: LiveInfo }) {
  const recentFlags = [...detail.flags].reverse();
  const state = liveState(live);

  return (
    <div className="flex h-full min-h-0 flex-col overflow-y-auto">
      <div className="flex shrink-0 items-center justify-between gap-2 border-b border-[#202936] px-3 py-2">
        <div className="min-w-0">
          <h2 className="text-[10px] font-semibold uppercase tracking-[0.16em] text-slate-400">
            Panel de análisis
          </h2>
          <p className="truncate text-[10px] text-slate-600">
            {detail.symbol} · {(detail.resolution ?? "MINUTE_15").replace("_", " ")} · heurística determinista
          </p>
        </div>
        <span className={`flex shrink-0 items-center gap-1 text-[10px] font-medium ${state.textColor}`}>
          <span className={`h-1.5 w-1.5 rounded-full ${state.dot}`} />
          {state.text}
        </span>
      </div>

      <section className="border-b border-[#202936] p-3">
        <SectionTitle icon="target" title="Predicción" />
        <div className="mt-2">
          <PredictionCard
            prediction={detail.prediction}
            candlePrediction={detail.candle_prediction}
            candleStats={detail.candle_prediction_stats}
            candles={detail.candles_15m}
          />
        </div>
      </section>

      <section className="border-b border-[#202936] p-3">
        <SectionTitle icon="flag" title="Banderas recientes" count={recentFlags.length} />
        <div className="mt-2 space-y-2">
          {recentFlags.map((flag) => (
            <FlagBadge key={flagKey(flag)} flag={flag} />
          ))}
          {recentFlags.length === 0 && (
            <p className="rounded-md border border-dashed border-[#2a3546] px-3 py-4 text-center text-[11px] text-slate-500">
              Sin banderas detectadas.
            </p>
          )}
        </div>
      </section>

      <section className="p-3">
        <SectionTitle icon="news" title="Últimas noticias" count={detail.news.length} />
        <div className="mt-2">
          <NewsList news={detail.news} />
        </div>
      </section>
    </div>
  );
}
