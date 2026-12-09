import { useState } from "react";
import type { CandlePrediction, CandlePredictionStats, Prediction } from "../types";
import { fmtProb } from "../format";
import { Icon } from "./Icon";

const COMPONENT_LABELS: Record<string, string> = {
  basis: "Base",
  forming_flag: "bandera en formación",
  sequence: "secuencia",
  forming_quality: "calidad de formación",
  forming_resolution: "resolución de formación",
  momentum: "momentum",
  sentiment_alignment: "alineación sentimiento",
  daily_agreement: "acuerdo diario",
  last_flag_quality: "calidad última bandera",
  last_flag_direction: "dirección última bandera",
};

function translateKey(key: string): string {
  return COMPONENT_LABELS[key] ?? key;
}

function predictNextCandleClient(candles: { open: number; high: number; low: number; close: number }[]): CandlePrediction | null {
  const series = candles.slice(-12);
  if (series.length < 3) return null;
  const closes = series.map((c) => c.close);
  const last = series[series.length - 1];
  const avgRange = series.reduce((s, c) => s + Math.max(c.high - c.low, 1e-9), 0) / series.length;
  const mom = Math.max(-1, Math.min(1, (closes[closes.length - 1] - closes[0]) / Math.max(avgRange, 1e-9) / 3));
  const tail = series.slice(-3);
  const bodyBias = tail.reduce((s, c) => s + (c.close >= c.open ? 1 : -1), 0) / tail.length;
  const lastBody = Math.max(-1, Math.min(1, (last.close - last.open) / Math.max(last.high - last.low, 1e-9)));
  let score = 0.55 * mom + 0.3 * bodyBias + 0.15 * lastBody;
  if (Math.abs(score) < 0.02) score = last.close >= last.open ? 0.02 : -0.02;
  const direction = score >= 0 ? "bull" : "bear";
  const probability = Math.max(0.52, Math.min(0.9, 0.52 + 0.33 * Math.min(1, Math.abs(score))));
  return {
    direction,
    probability,
    rationale: `Momentum ${mom >= 0 ? "+" : ""}${mom.toFixed(2)}; sesgo últimas 3 velas ${bodyBias >= 0 ? "+" : ""}${bodyBias.toFixed(2)}; cuerpo última vela ${lastBody >= 0 ? "+" : ""}${lastBody.toFixed(2)} -> próxima vela ${direction}.`,
    components: { basis: "next_candle", momentum: +mom.toFixed(3), body_bias_3: +bodyBias.toFixed(3), last_body: +lastBody.toFixed(3), window: series.length },
  };
}

export function PredictionCard({
  prediction,
  candlePrediction,
  candleStats,
  candles,
}: {
  prediction: Prediction | null;
  candlePrediction?: CandlePrediction | null;
  candleStats?: CandlePredictionStats | null;
  candles?: { open: number; high: number; low: number; close: number }[];
}) {
  const [mode, setMode] = useState<"figure" | "candle">("figure");
  const candlePred = candlePrediction ?? (candles ? predictNextCandleClient(candles) : null);
  const active = mode === "candle" ? candlePred : prediction;

  if (!prediction && !candlePred) {
    return (
      <div className="rounded-md border border-dashed border-[#2a3546] px-3 py-4 text-center text-[11px] text-slate-500">
        Sin predicción todavía. Pulsa «Actualizar» para generar el análisis.
      </div>
    );
  }

  const isBull = active?.direction === "bull";
  const pct = Math.round((active?.probability ?? 0.5) * 100);
  const barColor = isBull ? "bg-emerald-500" : "bg-rose-500";
  const accent = isBull ? "text-emerald-300" : "text-rose-300";
  const components = Object.entries(active?.components ?? {});

  return (
    <div className="rounded-md border border-[#26303e] bg-[#111822] p-3">
      <div className="mb-2 flex rounded border border-[#2a3546] bg-[#0a0e13] p-0.5 text-[10px]">
        <button
          type="button"
          onClick={() => setMode("figure")}
          className={`flex-1 rounded px-2 py-1 transition ${mode === "figure" ? "bg-[#1a2432] text-slate-100" : "text-slate-500 hover:text-slate-300"}`}
        >
          Próxima figura
        </button>
        <button
          type="button"
          onClick={() => setMode("candle")}
          className={`flex-1 rounded px-2 py-1 transition ${mode === "candle" ? "bg-[#1a2432] text-slate-100" : "text-slate-500 hover:text-slate-300"}`}
        >
          Próxima vela
        </button>
      </div>

      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-[9px] uppercase tracking-[0.14em] text-slate-500">
            {mode === "figure" ? "Próxima figura (bandera)" : "Próxima vela"}
          </p>
          <p className={`mt-1 flex items-center gap-1 text-lg font-semibold ${accent}`}>
            <Icon name={isBull ? "arrow-up" : "arrow-down"} size={14} />
            {isBull ? "Bull" : "Bear"}
          </p>
        </div>
        <div className="text-right">
          <p className={`text-2xl font-bold tabular-nums ${accent}`}>{fmtProb(active?.probability ?? 0.5)}</p>
          <p className="text-[9px] uppercase tracking-[0.12em] text-slate-500">Probabilidad</p>
        </div>
      </div>

      <div className="mt-2.5 h-1.5 w-full overflow-hidden rounded-full bg-[#0a0e13]">
        <div className={`h-full rounded-full ${barColor} transition-[width] duration-500 ease-out`} style={{ width: `${pct}%` }} />
      </div>

      <p className="mt-2 text-[11px] leading-relaxed text-slate-400">
        {active?.rationale ?? "Sin datos suficientes."}
      </p>

      {mode === "figure" && prediction?.skip_reason ? (
        <p className="mt-1.5 text-[10px] leading-relaxed text-slate-500">
          Bot: omitida · {prediction.skip_reason}
        </p>
      ) : mode === "figure" && prediction?.operable ? (
        <p className="mt-1.5 text-[10px] leading-relaxed text-emerald-500/80">Bot: señal operable</p>
      ) : null}

      {mode === "candle" && (
        <div className="mt-2 rounded border border-[#202936] bg-[#0a0e13]/60 p-2">
          <div className="flex items-center justify-between gap-2 text-[10px]">
            <span className="text-slate-400">
              Marcador: próxima vela <span className={isBull ? "text-emerald-300" : "text-rose-300"}>{isBull ? "ALZA" : "BAJA"} {pct}%</span>
              <span className="text-slate-500"> · esperando cierre</span>
            </span>
          </div>
          <div className="mt-1 flex items-center justify-between gap-2 text-[10px]">
            <span className="text-slate-300">
              Acierto: {candleStats && candleStats.n > 0 ? `${Math.round((candleStats.hit_rate ?? 0) * 100)}%` : "—"}
              <span className="text-slate-500"> ({candleStats?.hits ?? 0}/{candleStats?.n ?? 0})</span>
            </span>
            <span className="text-slate-500">pendientes: {candleStats?.pending ?? 0}</span>
          </div>
          {candleStats && candleStats.recent.length > 0 && (
            <div className="mt-1.5 flex flex-wrap gap-1">
              {candleStats.recent.slice(0, 10).map((r) => (
                <span
                  key={`${r.candle_ts}-${r.direction}`}
                  title={`${new Date(r.candle_ts * 1000).toLocaleTimeString("es-ES", { hour: "2-digit", minute: "2-digit" })} pred ${r.direction} ${Math.round(r.probability * 100)}%${r.actual_direction ? ` · real ${r.actual_direction}` : " · pendiente"}`}
                  className={`rounded px-1.5 py-0.5 text-[9px] font-medium ${
                    r.correct == null
                      ? "bg-slate-800 text-slate-400"
                      : r.correct
                      ? "bg-emerald-900/50 text-emerald-300"
                      : "bg-rose-900/50 text-rose-300"
                  }`}
                >
                  {r.correct == null ? "⏳" : r.correct ? "✓" : "✗"} {r.direction === "bull" ? "↑" : "↓"}{Math.round(r.probability * 100)}
                </span>
              ))}
            </div>
          )}
          <p className="mt-1.5 text-[9px] text-slate-600">
            Se guarda al ver la predicción y se evalúa al cerrar la vela. Base para ajustar pesos luego.
          </p>
        </div>
      )}

      <div className="mt-2 grid grid-cols-2 gap-1.5">
        {components.map(([key, value]) => (
          <div key={key} className="rounded border border-[#202936] bg-[#0a0e13]/60 px-1.5 py-1">
            <p className="truncate text-[8px] uppercase tracking-[0.1em] text-slate-600" title={key}>{translateKey(key)}</p>
            <p className="mt-0.5 truncate text-[10px] font-medium text-slate-300" title={String(value)}>{String(value)}</p>
          </div>
        ))}
      </div>

      <p className="mt-2 text-[9px] leading-relaxed text-slate-600">
        {mode === "figure"
          ? "Predice la dirección de la próxima FIGURA/BANDERA chartista (no la próxima vela). Heurística determinista."
          : "Predice la dirección probable de la PRÓXIMA VELA según momentum y sesgo reciente. Heurística simple."}
      </p>
    </div>
  );
}
