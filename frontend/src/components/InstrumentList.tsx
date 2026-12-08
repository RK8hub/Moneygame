import type { InstrumentSummary } from "../types";
import { fmtPct, fmtPrice, fmtProb } from "../format";

interface Props {
  instruments: InstrumentSummary[];
  selectedEpic: string | null;
  onSelect: (epic: string) => void;
  onRemove: (epic: string) => void;
}

export function InstrumentList({ instruments, selectedEpic, onSelect, onRemove }: Props) {
  return (
    <div className="flex h-full flex-col">
      <div className="border-b border-slate-800 px-4 py-3">
        <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-300">Watchlist</h2>
        <p className="text-xs text-slate-500">{instruments.length} instrumentos</p>
      </div>
      {instruments.length === 0 ? (
        <p className="p-4 text-sm text-slate-500">Busca un instrumento para empezar.</p>
      ) : (
        <ul className="flex-1 overflow-y-auto">
          {instruments.map((instrument) => {
            const selected = instrument.epic === selectedEpic;
            const change = instrument.change_pct;
            const changeColor =
              change == null ? "text-slate-400" : change >= 0 ? "text-emerald-400" : "text-rose-400";
            const pred = instrument.prediction;
            return (
              <li key={instrument.epic} className="border-b border-slate-800/60">
                <div
                  role="button"
                  tabIndex={0}
                  onClick={() => onSelect(instrument.epic)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      onSelect(instrument.epic);
                    }
                  }}
                  className={`w-full px-4 py-3 text-left transition ${
                    selected ? "bg-slate-800/70" : "hover:bg-slate-900/70"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex min-w-0 items-center gap-2">
                      <span className="font-semibold text-slate-100">{instrument.symbol}</span>
                      <span className={`text-sm ${changeColor}`}>{fmtPct(change)}</span>
                    </div>
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        onRemove(instrument.epic);
                      }}
                      className="shrink-0 rounded px-1.5 py-0.5 text-xs text-slate-500 transition hover:bg-slate-700 hover:text-slate-200"
                      title="Quitar de watchlist"
                      aria-label={`Quitar ${instrument.symbol}`}
                    >
                      ×
                    </button>
                  </div>
                  <div className="mt-0.5 flex items-center justify-between">
                    <span className="truncate text-xs text-slate-500">{instrument.name}</span>
                    <span className="ml-2 shrink-0 text-xs text-slate-400">
                      {fmtPrice(instrument.last_price)}
                    </span>
                  </div>
                  {pred && (
                    <div className="mt-1.5 flex items-center gap-2">
                      <span
                        className={`text-[11px] font-medium ${
                          pred.direction === "bull" ? "text-emerald-400" : "text-rose-400"
                        }`}
                      >
                        {pred.direction === "bull" ? "▲" : "▼"} {fmtProb(pred.probability)}
                      </span>
                      <div className="h-1 flex-1 overflow-hidden rounded-full bg-slate-800">
                        <div
                          className={
                            pred.direction === "bull" ? "h-full bg-emerald-500" : "h-full bg-rose-500"
                          }
                          style={{ width: `${Math.round(pred.probability * 100)}%` }}
                        />
                      </div>
                    </div>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
