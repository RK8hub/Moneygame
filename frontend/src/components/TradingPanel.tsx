import { useCallback, useEffect, useState } from "react";
import {
  closeTrade,
  fetchDecisions,
  fetchResolutions,
  fetchTrades,
  fetchTradingStatus,
  runTradingCycle,
  setTradingPaused,
} from "../api";
import { fmtPrice, fmtTime, resolutionLabel } from "../format";
import type { Decision, ResolutionConfig, TradeRow, TradingStatus } from "../types";
import { ResolutionPanel } from "./ResolutionPanel";

const WEIGHT_LABELS: Record<string, string> = {
  bias: "Base",
  quality: "Calidad de la bandera",
  reward_risk: "Ganancia/riesgo",
  momentum: "Secuencia de banderas",
  sentiment: "Noticias",
  daily_agree: "Tendencia diaria",
  pred_agree: "Coincide el predictor",
  pred_conf: "Confianza del predictor",
};

function money(value: number | null): string {
  if (value == null) return "—";
  return `${value >= 0 ? "+" : ""}${value.toFixed(2)}`;
}

function pnlColor(value: number | null): string {
  if (value == null || value === 0) return "text-slate-300";
  return value > 0 ? "text-emerald-400" : "text-rose-400";
}

function Stat({ label, value, tone }: { label: string; value: string; tone?: string }) {
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/60 px-4 py-3">
      <p className="text-[10px] uppercase tracking-wide text-slate-500">{label}</p>
      <p className={`text-lg font-semibold ${tone ?? "text-slate-100"}`}>{value}</p>
    </div>
  );
}

export function TradingPanel() {
  const [status, setStatus] = useState<TradingStatus | null>(null);
  const [open, setOpen] = useState<TradeRow[]>([]);
  const [closed, setClosed] = useState<TradeRow[]>([]);
  const [decisions, setDecisions] = useState<Decision[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [resCfg, setResCfg] = useState<ResolutionConfig | null>(null);
  const [learnerRes, setLearnerRes] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [s, o, c, d, r] = await Promise.all([
        fetchTradingStatus(),
        fetchTrades("open"),
        fetchTrades("closed", 30),
        fetchDecisions(),
        fetchResolutions(),
      ]);
      setStatus(s);
      setResCfg(r);
      setOpen(o);
      setClosed(c);
      setDecisions(d.slice(0, 15));
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, []);

  useEffect(() => {
    load();
    const id = setInterval(load, 15_000);
    return () => clearInterval(id);
  }, [load]);

  async function act(fn: () => Promise<unknown>) {
    setBusy(true);
    try {
      await fn();
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  if (!status) {
    return <p className="p-6 text-sm text-slate-500">{error ?? "Cargando trading…"}</p>;
  }

  const badge = !status.enabled
    ? { text: "Desactivado", cls: "bg-slate-700 text-slate-200" }
    : status.paused
      ? { text: "En pausa", cls: "bg-amber-600/80 text-white" }
      : { text: "Activo", cls: "bg-emerald-600 text-white" };

  const learnerKeys = Object.keys(status.learners ?? {});
  const shownRes =
    learnerRes && status.learners?.[learnerRes] ? learnerRes : status.learner_resolution;
  const learner = status.learners?.[shownRes] ?? status.learner;
  const maxAbs = Math.max(
    0.1,
    ...Object.values(learner.weights).map((w) => Math.abs(Number(w))),
  );

  return (
    <div className="h-full space-y-5 overflow-y-auto p-6">
      <div className="flex flex-wrap items-center gap-3">
        <span className={`rounded-full px-3 py-1 text-xs font-semibold ${badge.cls}`}>
          {badge.text}
        </span>
        <span className="rounded-full border border-slate-700 px-3 py-1 text-xs text-slate-300">
          modo {status.mode === "paper" ? "simulado (paper)" : "cuenta DEMO"}
        </span>
        {status.enabled && (
          <>
            <button
              disabled={busy}
              onClick={() => act(() => setTradingPaused(!status.paused))}
              className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-800 disabled:opacity-50"
            >
              {status.paused ? "Reanudar" : "Pausar nuevas entradas"}
            </button>
            <button
              disabled={busy}
              onClick={() => act(runTradingCycle)}
              className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-800 disabled:opacity-50"
            >
              Ejecutar ciclo ahora
            </button>
          </>
        )}
        {error && <span className="text-xs text-rose-400">{error}</span>}
      </div>

      {!status.enabled && (
        <div className="rounded-xl border border-slate-700 bg-slate-900/60 p-4 text-sm text-slate-300">
          El bot de trading está apagado. Para activarlo pon{" "}
          <code className="text-emerald-300">TRADING_ENABLED=true</code> en{" "}
          <code className="text-emerald-300">backend/.env</code> y reinicia. Empieza con{" "}
          <code className="text-emerald-300">TRADING_MODE=paper</code>.
        </div>
      )}
      {status.warning && (
        <div className="rounded-xl border border-amber-700 bg-amber-950/40 p-3 text-sm text-amber-300">
          {status.warning}
        </div>
      )}
      {(status.config_error || status.cycle.last_error) && (
        <div className="rounded-xl border border-rose-800 bg-rose-950/40 p-3 text-sm text-rose-300">
          {status.config_error ?? status.cycle.last_error}
        </div>
      )}

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        {status.paper_balance != null && (
          <Stat label="Balance simulado" value={status.paper_balance.toFixed(2)} />
        )}
        <Stat
          label="P/L acumulado"
          value={money(status.total_pnl)}
          tone={pnlColor(status.total_pnl)}
        />
        <Stat label="Operaciones cerradas" value={`${status.closed_trades}`} />
        <Stat
          label="% acierto"
          value={status.win_rate == null ? "—" : `${Math.round(status.win_rate * 100)}%`}
        />
        <Stat
          label="R medio"
          value={status.avg_r == null ? "—" : status.avg_r.toFixed(2)}
          tone={pnlColor(status.avg_r)}
        />
        <Stat
          label="Profit factor"
          value={status.profit_factor == null ? "—" : status.profit_factor.toFixed(2)}
        />
      </div>

      {resCfg && <ResolutionPanel config={resCfg} onChanged={() => load()} />}

      <section className="rounded-xl border border-slate-800 bg-slate-900/40 p-4">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-slate-100">
            Lo que está aprendiendo
          </h2>
          {learnerKeys.length > 1 ? (
            <select
              value={shownRes}
              onChange={(e) => setLearnerRes(e.target.value)}
              className="ml-3 rounded border border-slate-700 bg-slate-900 px-2 py-0.5 text-xs font-normal text-slate-200"
              aria-label="Resolución del modelo"
            >
              {learnerKeys.map((k) => (
                <option key={k} value={k}>
                  {resolutionLabel(k)}
                </option>
              ))}
            </select>
          ) : (
            <span className="ml-2 text-xs font-normal text-slate-500">
              ({resolutionLabel(shownRes)})
            </span>
          )}
        </div>
        <p className="mb-3 text-xs text-slate-500">
          Cada operación cerrada ajusta estos pesos. Positivo = ese factor suele acompañar a las
          ganadoras; negativo = a las perdedoras. Con pocas operaciones los valores casi no se mueven
          a propósito (evita sacar conclusiones de la suerte).
        </p>
        <div className="space-y-1.5">
          {Object.entries(learner.weights)
            .filter(([k]) => k !== "bias")
            .map(([name, w]) => {
              const weight = Number(w);
              return (
                <div key={name} className="flex items-center gap-3 text-xs">
                  <span className="w-44 shrink-0 text-slate-400">
                    {WEIGHT_LABELS[name] ?? name}
                  </span>
                  <div className="relative h-2 flex-1 rounded bg-slate-800">
                    <div className="absolute left-1/2 top-0 h-2 w-px bg-slate-600" />
                    <div
                      className={`absolute top-0 h-2 rounded ${weight >= 0 ? "bg-emerald-500" : "bg-rose-500"}`}
                      style={{
                        left: weight >= 0 ? "50%" : `${50 - (Math.abs(weight) / maxAbs) * 50}%`,
                        width: `${(Math.abs(weight) / maxAbs) * 50}%`,
                      }}
                    />
                  </div>
                  <span className="w-12 text-right tabular-nums text-slate-300">
                    {weight.toFixed(2)}
                  </span>
                </div>
              );
            })}
        </div>
      </section>

      <section>
        <h2 className="mb-2 text-sm font-semibold text-slate-100">
          Operaciones abiertas ({open.length})
        </h2>
        <TradeTable rows={open} showClose onClose={(id) => act(() => closeTrade(id))} busy={busy} />
      </section>

      <section>
        <h2 className="mb-2 text-sm font-semibold text-slate-100">Últimas cerradas</h2>
        <TradeTable rows={closed} />
      </section>

      <section>
        <h2 className="mb-2 text-sm font-semibold text-slate-100">Qué ha decidido el bot</h2>
        {decisions.length === 0 ? (
          <p className="text-xs text-slate-500">Todavía no hay decisiones.</p>
        ) : (
          <ul className="space-y-1 text-xs text-slate-400">
            {decisions.map((d, i) => (
              <li key={i}>
                <span className="text-slate-500">{fmtTime(d.at)}</span>{" "}
                <span className="font-medium text-slate-200">{d.epic}</span>{" "}
                {d.resolution && (
                  <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-300">
                    {resolutionLabel(d.resolution)}
                  </span>
                )}{" "}
                <span className="text-emerald-400">{d.action}</span> — {d.reason}
              </li>
            ))}
          </ul>
        )}
      </section>

      <p className="text-[11px] text-slate-600">
        Límites: riesgo {status.limits.risk_per_trade_pct}% por operación · máx.{" "}
        {status.limits.max_open_trades} abiertas · pérdida diaria máx.{" "}
        {status.limits.max_daily_loss_pct}% · calidad mín.{" "}
        {status.limits.min_flag_quality} · ganancia/riesgo mín.{" "}
        {status.limits.min_reward_risk}
      </p>
    </div>
  );
}

function TradeTable({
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
  if (rows.length === 0) return <p className="text-xs text-slate-500">Sin operaciones.</p>;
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
                <td className={`px-3 py-2 ${t.direction === "buy" ? "text-emerald-400" : "text-rose-400"}`}>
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
                      className="rounded border border-slate-700 px-2 py-1 text-slate-200 hover:bg-slate-800 disabled:opacity-50"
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
