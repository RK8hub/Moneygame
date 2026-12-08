import type { Prediction } from "../types";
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

export function PredictionCard({ prediction }: { prediction: Prediction | null }) {
  if (!prediction) {
    return (
      <div className="rounded-md border border-dashed border-[#2a3546] px-3 py-4 text-center text-[11px] text-slate-500">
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
    <div className="rounded-md border border-[#26303e] bg-[#111822] p-3">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-[9px] uppercase tracking-[0.14em] text-slate-500">
            Próxima bandera
          </p>
          <p className={`mt-1 flex items-center gap-1 text-lg font-semibold ${accent}`}>
            <Icon name={isBull ? "arrow-up" : "arrow-down"} size={14} />
            {isBull ? "Bull" : "Bear"}
          </p>
        </div>
        <div className="text-right">
          <p className={`text-2xl font-bold tabular-nums ${accent}`}>
            {fmtProb(prediction.probability)}
          </p>
          <p className="text-[9px] uppercase tracking-[0.12em] text-slate-500">Probabilidad</p>
        </div>
      </div>

      <div className="mt-2.5 h-1.5 w-full overflow-hidden rounded-full bg-[#0a0e13]">
        <div
          className={`h-full rounded-full ${barColor} transition-[width] duration-500 ease-out`}
          style={{ width: `${pct}%` }}
        />
      </div>

      <p className="mt-2 text-[11px] leading-relaxed text-slate-400">{prediction.rationale}</p>

      <div className="mt-2 grid grid-cols-2 gap-1.5">
        {components.map(([key, value]) => (
          <div key={key} className="rounded border border-[#202936] bg-[#0a0e13]/60 px-1.5 py-1">
            <p className="truncate text-[8px] uppercase tracking-[0.1em] text-slate-600" title={key}>
              {translateKey(key)}
            </p>
            <p className="mt-0.5 truncate text-[10px] font-medium text-slate-300" title={String(value)}>
              {String(value)}
            </p>
          </div>
        ))}
      </div>

      <p className="mt-2 text-[9px] leading-relaxed text-slate-600">
        Heurística determinista: bandera en formación + secuencia + sentimiento + tendencia diaria.
      </p>
    </div>
  );
}
