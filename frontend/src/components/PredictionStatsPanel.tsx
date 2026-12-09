import type { Prediction } from "../types";
import { fmtProb } from "../format";

const WEIGHT_LABELS: Record<string, string> = {
  bias: "Base",
  quality: "Calidad de la bandera",
  reward_risk: "Ganancia/riesgo",
  momentum: "Secuencia de banderas",
  sentiment: "Noticias",
  daily_agree: "Tendencia diaria",
  pred_agree: "Coincide el predictor",
  pred_conf: "Confianza del predictor",
  forming_quality: "Calidad de formación",
  forming_resolution: "Resolución de formación",
  volume_ratio: "Relación de volumen",
  atr_ratio: "Relación de ATR",
  time_decay: "Decaimiento tiempo",
};

export function PredictionStatsPanel({
  prediction,
  phase,
  learners,
}: {
  prediction: Prediction | null;
  phase: string;
  learners: Record<string, any>;
}) {
  const isBull = prediction?.direction === "bull";
  const accent = isBull ? "text-emerald-300" : "text-rose-300";

  return (
    <div className="flex flex-col min-h-0 p-6">
      {/* Estadísticas principales */}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4 mb-6">
        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
          <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-500">
            Estado del motor
          </p>
          <p className={`mt-1 text-lg font-semibold ${accent}`}>
            {phase === "live" ? "ACTIVO" : phase === "polling" ? "POLLING" : "DESACTIVADO"}
          </p>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
          <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-500">
            Probabilidad
          </p>
          <p className={`mt-1 text-2xl font-bold tabular-nums ${accent}`}>
            {prediction ? fmtProb(prediction.probability) : "—"}
          </p>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
          <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-500">
            Dirección
          </p>
          <p className={`mt-1 text-lg font-semibold ${accent}`}>
            {prediction
              ? isBull
                ? "▲ Bull"
                : "▼ Bear"
              : "—"}
          </p>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
          <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-500">
            Razón
          </p>
          <p className="mt-1 text-[11px] leading-relaxed text-slate-400">
            {prediction ? prediction.rationale : "—"}
          </p>
        </div>
      </div>

      {/* Pesos del motor de aprendizaje */}
      <div className="flex min-h-0 flex-col">
        <h2 className="mb-3 text-sm font-semibold uppercase tracking-[0.16em] text-slate-400">
          Pesos del motor de aprendizaje
        </h2>
        <div className="flex flex-col">
          {Object.entries(learners).length > 0 ? (
            <>
              {Object.entries(learners).map(([resolution, learner]: [string, any]) => (
                <div key={resolution} className="mb-4">
                  <h3 className="mb-2 text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-500">
                    {resolution}
                  </h3>
                  <div className="space-y-1.5">
                    {Object.entries(learner.components ?? {}).map(([name, value]: [string, any]) => (
                      <div key={name} className="flex items-center gap-3 text-xs">
                        <span className="w-44 shrink-0 text-slate-400">
                          {WEIGHT_LABELS[name] ?? name}
                        </span>
                        <div className="relative h-2 flex-1 rounded bg-slate-800">
                          <div className="absolute left-1/2 top-0 h-2 w-px bg-slate-600" />
                          <div
                            className={`absolute top-0 h-2 rounded ${value >= 0 ? "bg-emerald-500" : "bg-rose-500"}`}
                            style={{
                              left: value >= 0 ? "50%" : `calc(50% - ${Math.abs(value) * 100}%)`,
                              width: `${Math.abs(value) * 100}%`,
                            }}
                          />
                        </div>
                        <span className="w-12 text-right tabular-nums text-slate-300">
                          {Number(value).toFixed(2)}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </>
          ) : (
            <div className="flex h-full items-center justify-center text-xs text-slate-500">
              Sin datos de aprendizaje aún
            </div>
          )}
        </div>
      </div>
    </div>
  );
}