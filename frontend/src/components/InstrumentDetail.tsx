import type { InstrumentDetail as Detail } from "../types";
import { fmtPct, fmtPrice, sentimentLabel } from "../format";
import { CandleChart } from "./CandleChart";
import { FlagBadge } from "./FlagBadge";
import { NewsList } from "./NewsList";
import { PredictionCard } from "./PredictionCard";

export function InstrumentDetail({ detail }: { detail: Detail }) {
  const changeColor =
    detail.change_pct == null
      ? "text-slate-400"
      : detail.change_pct >= 0
        ? "text-emerald-400"
        : "text-rose-400";

  const recentFlags = [...detail.flags].reverse();

  return (
    <div className="flex h-full flex-col overflow-y-auto">
      <header className="flex flex-wrap items-end justify-between gap-3 border-b border-slate-800 px-6 py-4">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-2xl font-bold text-slate-100">{detail.symbol}</h1>
            <span className="rounded-full bg-slate-800 px-2 py-0.5 text-[11px] uppercase text-slate-400">
              {detail.kind}
            </span>
          </div>
          <p className="text-sm text-slate-400">{detail.name}</p>
        </div>
        <div className="text-right">
          <p className="text-2xl font-semibold text-slate-100">{fmtPrice(detail.last_price)}</p>
          <p className={`text-sm ${changeColor}`}>{fmtPct(detail.change_pct)} · 24h</p>
          <p className="text-xs text-slate-500">
            sentimiento {sentimentLabel(detail.sentiment)} ({detail.sentiment.toFixed(2)})
          </p>
        </div>
      </header>

      <div className="grid gap-4 p-6 lg:grid-cols-3">
        <section className="lg:col-span-2">
          <div className="rounded-2xl border border-slate-800 bg-slate-900/40 p-3">
            <div className="mb-2 flex items-center justify-between px-1">
              <h2 className="text-sm font-semibold text-slate-300">
                Velas 15m + banderas detectadas
              </h2>
              <span className="text-xs text-slate-500">{detail.candles_15m.length} velas</span>
            </div>
            <CandleChart candles={detail.candles_15m} flags={detail.flags} />
          </div>

          <div className="mt-4 rounded-2xl border border-slate-800 bg-slate-900/40 p-3">
            <h2 className="mb-2 px-1 text-sm font-semibold text-slate-300">
              Últimas banderas ({recentFlags.length})
            </h2>
            <div className="grid gap-2 sm:grid-cols-2">
              {recentFlags.map((flag) => (
                <FlagBadge key={flag.id} flag={flag} />
              ))}
              {recentFlags.length === 0 && (
                <p className="text-sm text-slate-500">Sin banderas detectadas.</p>
              )}
            </div>
          </div>
        </section>

        <aside className="space-y-4">
          <PredictionCard prediction={detail.prediction} />
          <div className="rounded-2xl border border-slate-800 bg-slate-900/40 p-3">
            <h2 className="mb-2 px-1 text-sm font-semibold text-slate-300">
              Últimas noticias
            </h2>
            <NewsList news={detail.news} />
          </div>
        </aside>
      </div>
    </div>
  );
}
