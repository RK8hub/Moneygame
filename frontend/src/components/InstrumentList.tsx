import type { InstrumentSummary } from "../types";
import { fmtPct, fmtPrice, fmtProb } from "../format";
import { Icon } from "./Icon";

interface Props {
  instruments: InstrumentSummary[];
  selectedEpic: string | null;
  onSelect: (epic: string) => void;
  onRemove: (epic: string) => void;
}

export function InstrumentList({ instruments, selectedEpic, onSelect, onRemove }: Props) {
  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between border-b border-[#202936] px-3 py-2">
        <div>
          <h2 className="text-[10px] font-semibold uppercase tracking-[0.16em] text-slate-400">
            Watchlist
          </h2>
          <p className="text-[10px] text-slate-600">{instruments.length} instrumentos</p>
        </div>
        <span className="rounded border border-[#2a3546] bg-[#10161f] px-1.5 py-0.5 text-[10px] tabular-nums text-slate-400">
          {instruments.length}
        </span>
      </div>

      {instruments.length === 0 ? (
        <div className="p-4 text-center">
          <Icon name="search" size={18} className="mx-auto text-slate-600" />
          <p className="mt-2 text-xs text-slate-500">Busca un instrumento para empezar.</p>
        </div>
      ) : (
        <ul className="flex-1 overflow-y-auto">
          {instruments.map((instrument) => {
            const selected = instrument.epic === selectedEpic;
            const change = instrument.change_pct;
            const changeColor =
              change == null ? "text-slate-500" : change >= 0 ? "text-emerald-400" : "text-rose-400";
            const pred = instrument.prediction;
            const isBull = pred?.direction === "bull";

            return (
              <li key={instrument.epic} className="group border-b border-[#202936]/70">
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
                  className={`relative w-full cursor-pointer px-3 py-2.5 text-left transition ${
                    selected ? "bg-[#131b26]" : "hover:bg-[#111821]"
                  }`}
                >
                  {selected && (
                    <span className="absolute bottom-2 left-0 top-2 w-[2px] rounded-r bg-emerald-400" />
                  )}

                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5">
                        <span className="text-xs font-semibold text-slate-100">
                          {instrument.symbol}
                        </span>
                        <span className="rounded border border-[#26303e] bg-[#10161f] px-1 py-0.5 text-[8px] uppercase tracking-wide text-slate-500">
                          {instrument.kind}
                        </span>
                      </div>
                      <p className="truncate text-[10px] text-slate-500" title={instrument.name}>
                        {instrument.name}
                      </p>
                    </div>
                    <div className="shrink-0 text-right">
                      <p className="text-xs font-medium tabular-nums text-slate-200">
                        {fmtPrice(instrument.last_price)}
                      </p>
                      <p className={`text-[10px] tabular-nums ${changeColor}`}>
                        {fmtPct(change)}
                      </p>
                    </div>
                  </div>

                  <div className="mt-1.5 flex items-center gap-2">
                    {pred ? (
                      <>
                        <span
                          className={`flex items-center gap-0.5 text-[10px] font-medium tabular-nums ${
                            isBull ? "text-emerald-400" : "text-rose-400"
                          }`}
                        >
                          <Icon name={isBull ? "arrow-up" : "arrow-down"} size={9} />
                          {fmtProb(pred.probability)}
                        </span>
                        <div className="h-1 flex-1 overflow-hidden rounded-full bg-[#1b2431]">
                          <div
                            className={`h-full rounded-full transition-[width] duration-500 ${
                              isBull ? "bg-emerald-500" : "bg-rose-500"
                            }`}
                            style={{ width: `${Math.round(pred.probability * 100)}%` }}
                          />
                        </div>
                      </>
                    ) : (
                      <span className="text-[10px] text-slate-600">Sin predicción</span>
                    )}
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        onRemove(instrument.epic);
                      }}
                      className="ml-auto flex h-5 w-5 shrink-0 items-center justify-center rounded text-slate-600 transition hover:bg-[#1e2836] hover:text-slate-300 focus:outline-none focus:ring-1 focus:ring-emerald-500/40"
                      title="Quitar de watchlist"
                      aria-label={`Quitar ${instrument.symbol}`}
                    >
                      <Icon name="x" size={11} />
                    </button>
                  </div>
                  {pred?.skip_reason ? (
                    <p className="mt-1 truncate text-[9px] text-slate-600" title={pred.skip_reason}>
                      bot: {pred.skip_reason}
                    </p>
                  ) : null}
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
