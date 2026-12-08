import { useEffect, useState } from "react";
import { saveResolutions, waitForRefresh } from "../api";
import type { ResolutionConfig, ResolutionStat } from "../types";

function money(value: number | null): string {
  if (value == null) return "—";
  return `${value >= 0 ? "+" : ""}${value.toFixed(2)}`;
}

function tone(value: number | null): string {
  if (value == null || value === 0) return "text-slate-300";
  return value > 0 ? "text-emerald-400" : "text-rose-400";
}

interface Props {
  config: ResolutionConfig;
  onChanged: (config: ResolutionConfig) => void;
}

/** Elegir en qué resoluciones opera el bot y comparar cómo le va en cada una. */
export function ResolutionPanel({ config, onChanged }: Props) {
  const [selected, setSelected] = useState<string[]>(config.trading);
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const tradingKey = config.trading.join(",");
  useEffect(() => {
    if (!dirty) setSelected(config.trading);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tradingKey]);

  function toggle(key: string) {
    setDirty(true);
    setSelected((cur) => (cur.includes(key) ? cur.filter((k) => k !== key) : [...cur, key]));
  }

  async function apply() {
    setSaving(true);
    setError(null);
    try {
      await saveResolutions({ trading: selected });
      setDirty(false);
      onChanged(await waitForRefresh());
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSaving(false);
    }
  }

  // "Mejor hasta ahora" solo si hay al menos dos resoluciones con datos suficientes para comparar.
  const reliable = config.stats.filter((s) => s.reliable && s.avg_r != null);
  const best: ResolutionStat | null =
    reliable.length >= 2
      ? reliable.reduce((a, b) => ((b.avg_r ?? 0) > (a.avg_r ?? 0) ? b : a))
      : null;

  const every =
    config.refresh_seconds >= 120
      ? `${Math.round(config.refresh_seconds / 60)} min`
      : `${config.refresh_seconds} s`;

  return (
    <section className="rounded-xl border border-slate-800 bg-slate-900/40 p-4">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-semibold text-slate-100">Resolución del bot</h2>
        {(config.refreshing || saving) && <span className="text-xs text-amber-300">Descargando velas…</span>}
      </div>
      <p className="mb-3 text-xs text-slate-500">
        Elige en qué resoluciones opera el bot. Con varias activas opera en todas a la vez y{" "}
        <span className="text-slate-300">aprende por separado en cada una</span>, así puedes ver en cuál acierta más.
        Una resolución corta da más señales pero con más ruido, y el coste por operación pesa más.
      </p>

      <div className="flex flex-wrap items-center gap-2">
        {config.available.map((o) => {
          const on = selected.includes(o.key);
          return (
            <button
              key={o.key}
              type="button"
              disabled={saving}
              onClick={() => toggle(o.key)}
              aria-pressed={on}
              className={`rounded-lg border px-3 py-1.5 text-xs font-medium transition disabled:opacity-50 ${
                on
                  ? "border-emerald-600 bg-emerald-600/20 text-emerald-300"
                  : "border-slate-700 text-slate-400 hover:bg-slate-800"
              }`}
            >
              {o.label}
            </button>
          );
        })}
        <button
          type="button"
          disabled={!dirty || selected.length === 0 || saving}
          onClick={apply}
          className="ml-1 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-500 disabled:cursor-not-allowed disabled:opacity-40"
        >
          Aplicar
        </button>
        {dirty && selected.length === 0 && (
          <span className="text-xs text-amber-300">Elige al menos una</span>
        )}
        {error && <span className="text-xs text-rose-400">{error}</span>}
      </div>
      <p className="mt-2 text-[11px] text-slate-600">
        El bot revisa el mercado cada {every} (se ajusta solo a la vela más corta activa). Cada resolución extra suma
        peticiones a Capital.com en cada revisión.
      </p>

      <div className="mt-4 overflow-x-auto rounded-xl border border-slate-800">
        <table className="w-full text-left text-xs">
          <thead className="bg-slate-900 text-slate-500">
            <tr>
              <th className="px-3 py-2">Resolución</th>
              <th className="px-3 py-2">Cerradas</th>
              <th className="px-3 py-2">Abiertas</th>
              <th className="px-3 py-2">% acierto</th>
              <th className="px-3 py-2">R medio</th>
              <th className="px-3 py-2">P/L</th>
              <th className="px-3 py-2">Profit factor</th>
              <th className="px-3 py-2">Aprendizaje</th>
            </tr>
          </thead>
          <tbody>
            {config.stats.map((s) => (
              <tr key={s.resolution} className="border-t border-slate-800 text-slate-300">
                <td className="px-3 py-2 font-medium text-slate-100">
                  {s.label}
                  {!s.active && <span className="ml-2 text-[10px] font-normal text-slate-500">(inactiva)</span>}
                  {best?.resolution === s.resolution && (
                    <span className="ml-2 rounded-full bg-emerald-600/20 px-2 py-0.5 text-[10px] font-semibold text-emerald-300">
                      mejor hasta ahora
                    </span>
                  )}
                </td>
                <td className="px-3 py-2">
                  {s.closed}
                  {s.closed > 0 && !s.reliable && (
                    <span className="ml-1 text-[10px] text-amber-400" title={`Menos de ${s.min_trades_to_learn} operaciones: casi todo es azar`}>
                      pocos datos
                    </span>
                  )}
                </td>
                <td className="px-3 py-2">{s.open}</td>
                <td className="px-3 py-2">
                  {s.win_rate == null ? "—" : `${Math.round(s.win_rate * 100)}%`}
                </td>
                <td className={`px-3 py-2 ${tone(s.avg_r)}`}>
                  {s.avg_r == null ? "—" : s.avg_r.toFixed(2)}
                </td>
                <td className={`px-3 py-2 font-medium ${tone(s.total_pnl)}`}>
                  {s.closed ? money(s.total_pnl) : "—"}
                </td>
                <td className="px-3 py-2">
                  {s.profit_factor == null ? "—" : s.profit_factor.toFixed(2)}
                </td>
                <td className="px-3 py-2 text-slate-400">
                  {s.phase === "aprendido" ? "filtra" : "explora"} · {s.samples}/{s.min_trades_to_learn}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-2 text-[11px] text-slate-600">
        No saques conclusiones hasta tener al menos {config.min_trades_to_learn} operaciones cerradas en cada
        resolución; con menos, la diferencia entre una y otra es casi siempre suerte.
      </p>
    </section>
  );
}
