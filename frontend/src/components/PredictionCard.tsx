import type { Prediction } from "../types";
import { fmtProb } from "../format";

export function PredictionCard({ prediction }: { prediction: Prediction | null }) {
  if (!prediction) {
    return (
      <div className="rounded-2xl border border-slate-800 bg-slate-900/60 p-4 text-sm text-slate-400">
        Sin predicción todavía. Pulsa «Actualizar» para generar el análisis.
      </div>
    );
  }

  const isBull = prediction.direction === "bull";
  const pct = Math.round(prediction.probability * 100);
  const barColor = isBull ? "bg-emerald-500" : "bg-rose-500";
  const accent = isBull ? "text-emerald-300" : "text-rose-300";
  const components = Object.entries(prediction.components);

  return (
    <div className="rounded-2xl border border-slate-800 bg-slate-900/60 p-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-xs uppercase tracking-wide text-slate-400">
            Próxima bandera estimada
          </p>
          <p className={`mt-1 text-2xl font-semibold ${accent}`}>
            {isBull ? "▲ Bull" : "▼ Bear"}
          </p>
        </div>
        <div className="text-right">
          <p className={`text-3xl font-bold ${accent}`}>{fmtProb(prediction.probability)}</p>
          <p className="text-xs text-slate-500">probabilidad</p>
        </div>
      </div>

      <div className="mt-3 h-2 w-full overflow-hidden rounded-full bg-slate-800">
        <div className={`h-full ${barColor}`} style={{ width: `${pct}%` }} />
      </div>

      <p className="mt-3 text-sm text-slate-300">{prediction.rationale}</p>

      <dl className="mt-3 grid grid-cols-2 gap-2 text-xs text-slate-400">
        {components.map(([key, value]) => (
          <div key={key} className="rounded-lg bg-slate-950/50 px-2 py-1">
            <dt className="text-slate-500">{key}</dt>
            <dd className="font-medium text-slate-200">{String(value)}</dd>
          </div>
        ))}
      </dl>

      <p className="mt-3 text-[11px] text-slate-500">
        Heurística determinista: bandera en formación + secuencia + sentimiento + tendencia diaria.
      </p>
    </div>
  );
}
