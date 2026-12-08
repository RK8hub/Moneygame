import type { Flag } from "../types";
import { fmtPrice, fmtTime } from "../format";
import { Icon } from "./Icon";

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded border border-[#202936] bg-[#0a0e13]/60 px-1.5 py-1">
      <p className="text-[8px] uppercase tracking-[0.1em] text-slate-600">{label}</p>
      <p className="mt-0.5 text-[10px] font-medium tabular-nums text-slate-300">{value}</p>
    </div>
  );
}

export function FlagBadge({ flag }: { flag: Flag }) {
  const isBull = flag.direction === "bull";
  const accent = isBull ? "text-emerald-400" : "text-rose-400";

  return (
    <div className="relative overflow-hidden rounded-md border border-[#26303e] bg-[#111822] px-2.5 py-2">
      <span
        className={`absolute inset-y-0 left-0 w-[2px] ${isBull ? "bg-emerald-500/70" : "bg-rose-500/70"}`}
      />

      <div className="flex items-center justify-between gap-2">
        <span
          className={`flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wide ${accent}`}
        >
          <Icon name={isBull ? "arrow-up" : "arrow-down"} size={10} />
          {isBull ? "Bull flag" : "Bear flag"}
        </span>
        <span
          className={`rounded border px-1.5 py-0.5 text-[8px] font-semibold uppercase tracking-wide ${
            flag.status === "forming"
              ? "border-amber-500/30 bg-amber-500/10 text-amber-300"
              : "border-slate-500/30 bg-slate-500/10 text-slate-300"
          }`}
        >
          {flag.status === "forming" ? "En formación" : "Confirmada"}
        </span>
      </div>

      <div className="mt-1.5 grid grid-cols-3 gap-1">
        <Metric label="Calidad" value={flag.quality.toFixed(2)} />
        <Metric label="Polo" value={fmtPrice(flag.pole_height)} />
        <Metric label="Retrazo" value={`${(flag.retracement * 100).toFixed(0)}%`} />
      </div>

      <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-[10px] tabular-nums text-slate-500">
        {flag.target != null && (
          <span>
            Objetivo <b className="font-medium text-slate-300">{fmtPrice(flag.target)}</b>
          </span>
        )}
        {flag.stop != null && (
          <span>
            Stop <b className="font-medium text-slate-300">{fmtPrice(flag.stop)}</b>
          </span>
        )}
        <span className="ml-auto">
          {flag.breakout_ts
            ? `Ruptura ${fmtTime(flag.breakout_ts)}`
            : `Fin ${fmtTime(flag.flag_end_ts)}`}
        </span>
      </div>
    </div>
  );
}
