import type { Flag } from "../types";
import { fmtPrice, fmtTime } from "../format";

export function FlagBadge({ flag }: { flag: Flag }) {
  const isBull = flag.direction === "bull";
  const color = isBull
    ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-300"
    : "border-rose-500/40 bg-rose-500/10 text-rose-300";

  return (
    <div className={`rounded-xl border px-3 py-2 text-xs ${color}`}>
      <div className="flex items-center justify-between gap-2">
        <span className="font-semibold uppercase tracking-wide">
          {isBull ? "▲ Bull flag" : "▼ Bear flag"}
        </span>
        <span
          className={`rounded-full px-2 py-0.5 text-[10px] uppercase ${
            flag.status === "forming"
              ? "bg-amber-500/20 text-amber-300"
              : "bg-slate-500/20 text-slate-300"
          }`}
        >
          {flag.status === "forming" ? "en formación" : "confirmada"}
        </span>
      </div>
      <div className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 text-slate-400">
        <span>calidad {flag.quality.toFixed(2)}</span>
        <span>polo {fmtPrice(flag.pole_height)}</span>
        <span>retrazo {(flag.retracement * 100).toFixed(0)}%</span>
      </div>
      <div className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 text-slate-500">
        {flag.target != null && <span>objetivo {fmtPrice(flag.target)}</span>}
        {flag.stop != null && <span>stop {fmtPrice(flag.stop)}</span>}
        <span>
          {flag.breakout_ts ? `ruptura ${fmtTime(flag.breakout_ts)}` : `fin ${fmtTime(flag.flag_end_ts)}`}
        </span>
      </div>
    </div>
  );
}
