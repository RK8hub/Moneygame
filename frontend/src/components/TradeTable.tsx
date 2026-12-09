import { fmtPrice, fmtTime, resolutionLabel } from "../format";
import type { TradeRow } from "../types";

function money(value: number | null): string {
  if (value == null) return "—";
  return `${value >= 0 ? "+" : ""}${value.toFixed(2)}`;
}

function pnlColor(value: number | null): string {
  if (value == null || value === 0) return "text-slate-300";
  return value > 0 ? "text-emerald-400" : "text-rose-400";
}

function directionColor(direction: string | undefined): string {
  if (direction === "buy") return "text-emerald-400";
  if (direction === "sell") return "text-rose-400";
  return "text-slate-300";
}

export function TradeTable({
  rows,
  showClose,
  onClose,
  busy,
}: {
  rows: TradeRow[];
  showClose?: boolean;
  onClose?: (id: number) => void;
  busy?: boolean;
}) {
  if (rows.length === 0) {
    return <p className="p-4 text-center text-xs text-slate-500">Sin operaciones.</p>;
  }

  return (
    <div className="overflow-x-auto rounded-xl border border-slate-800">
      <table className="w-full text-left text-xs">
        <thead className="bg-slate-900 text-slate-500">
          <tr>
            <th className="px-3 py-2">Instrumento</th>
            <th className="px-3 py-2">Res.</th>
            <th className="px-3 py-2">Lado</th>
            <th className="px-3 py-2">Entrada</th>
            <th className="px-3 py-2">Stop / Objetivo</th>
            <th className="px-3 py-2">{showClose ? "Precio" : "Salida"}</th>
            <th className="px-3 py-2">P/L</th>
            <th className="px-3 py-2">R</th>
            <th className="px-3 py-2">Fecha</th>
            {showClose && <th className="px-3 py-2" />}
          </tr>
        </thead>
        <tbody>
          {rows.map((t) => {
            const pnl = t.status === "open" ? t.unrealized_pnl : t.pnl;
            return (
              <tr key={t.id} className="border-t border-slate-800 text-slate-300">
                <td className="px-3 py-2 font-medium text-slate-100">
                  {t.symbol || t.epic}
                </td>
                <td className="px-3 py-2 text-slate-400">
                  {resolutionLabel(t.resolution)}
                </td>
                <td className={`px-3 py-2 ${directionColor(t.direction)}`}>
                  {t.direction === "buy" ? "Compra" : "Venta"}
                </td>
                <td className="px-3 py-2">{fmtPrice(t.entry_price)}</td>
                <td className="px-3 py-2">
                  {fmtPrice(t.stop)} / {fmtPrice(t.target)}
                </td>
                <td className="px-3 py-2">
                  {t.status === "open" ? fmtPrice(t.last_price) : `${fmtPrice(t.exit_price)} (${t.exit_reason})`}
                </td>
                <td className={`px-3 py-2 font-medium ${pnlColor(pnl)}`}>
                  {money(pnl)}
                </td>
                <td className={`px-3 py-2 ${pnlColor(t.r_multiple)}`}>
                  {t.r_multiple == null ? "—" : t.r_multiple.toFixed(2)}
                </td>
                <td className="px-3 py-2 text-slate-500">
                  {fmtTime(t.closed_at ?? t.opened_at)}
                </td>
                {showClose && (
                  <td className="px-3 py-2">
                    <button
                      disabled={busy}
                      onClick={() => onClose?.(t.id)}
                      className="rounded border border-slate-700 px-2 py-1 text-slate-200 hover:bg-slate-800 disabled:opacity-50 disabled:cursor-not-allowed"
                    >
                      Cerrar
                    </button>
                  </td>
                )}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}