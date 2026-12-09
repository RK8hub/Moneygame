import { useCallback, useEffect, useRef, useState } from "react";
import {
  closeTrade,
  demoTopUp,
  fetchDecisions,
  fetchResolutions,
  fetchTrades,
  fetchTradingAccount,
  fetchTradingConfig,
  fetchTradingStatus,
  runTradingCycle,
  saveTradingConfig,
  setPaperBalance,
  setTradingEnabled,
  setTradingPaused,
} from "../api";
import { fmtTime, resolutionLabel } from "../format";
import type {
  Decision,
  ResolutionConfig,
  TradeRow,
  TradingAccount,
  TradingConfig,
  TradingStatus,
} from "../types";
import { PredictionStatsPanel } from "../components/PredictionStatsPanel";
import { ResolutionPanel } from "../components/ResolutionPanel";
import { TradeTable } from "../components/TradeTable";
import { Icon } from "../components/Icon";

const money = (value: number | null): string => {
  if (value == null) return "—";
  return `${value >= 0 ? "+" : ""}${value.toFixed(2)}`;
};

const pnlColor = (value: number | null): string => {
  if (value == null || value === 0) return "text-slate-300";
  return value > 0 ? "text-emerald-400" : "text-rose-400";
};

const Stat = ({ label, value, tone }: { label: string; value: string; tone?: string }) => (
  <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-3">
    <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-500">
      {label}
    </p>
    <p className={`mt-1 text-lg font-semibold ${tone ?? "text-slate-100"}`}>
      {value}
    </p>
  </div>
);

const THRESHOLD_FIELDS: { key: string; label: string; step: string; suffix?: string }[] = [
  { key: "risk_per_trade_pct", label: "Riesgo por trade", step: "0.1", suffix: "%" },
  { key: "max_open_trades", label: "Máx. operaciones abiertas", step: "1" },
  { key: "max_daily_loss_pct", label: "Pérdida diaria máx.", step: "0.1", suffix: "%" },
  { key: "max_notional_pct", label: "Tamaño máx. posición", step: "1", suffix: "% balance" },
  { key: "min_flag_quality", label: "Calidad mínima", step: "0.01" },
  { key: "min_reward_risk", label: "R/R mínimo", step: "0.1" },
  { key: "min_expected_r", label: "Ventaja esperada mín. (R)", step: "0.01" },
  { key: "signal_max_age_bars", label: "Edad máx. señal (velas)", step: "1" },
  { key: "max_hold_bars", label: "Máx. velas en posición", step: "1" },
  { key: "explore_rate", label: "Exploración", step: "0.01" },
];

export function TradingPage({ onBack }: { onBack: () => void }) {
  const [status, setStatus] = useState<TradingStatus | null>(null);
  const [open, setOpen] = useState<TradeRow[]>([]);
  const [closed, setClosed] = useState<TradeRow[]>([]);
  const [decisions, setDecisions] = useState<Decision[]>([]);
  const [resCfg, setResCfg] = useState<ResolutionConfig | null>(null);
  const [config, setConfig] = useState<TradingConfig | null>(null);
  const [account, setAccount] = useState<TradingAccount | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [intervalInput, setIntervalInput] = useState<number>(30);
  const [balanceInput, setBalanceInput] = useState<string>("");
  const [thresholdDraft, setThresholdDraft] = useState<Record<string, string>>({});
  const [now, setNow] = useState<number>(() => Date.now() / 1000);
  const intervalLoaded = useRef(false);
  const thresholdsLoaded = useRef(false);

  const load = useCallback(async () => {
    try {
      const [s, o, c, d, r, cfg, acc] = await Promise.all([
        fetchTradingStatus(),
        fetchTrades("open"),
        fetchTrades("closed", 50),
        fetchDecisions(),
        fetchResolutions(),
        fetchTradingConfig().catch(() => null),
        fetchTradingAccount().catch(() => null),
      ]);
      setStatus(s);
      setOpen(o);
      setClosed(c);
      setDecisions(d);
      setResCfg(r);
      if (cfg) {
        setConfig(cfg);
        if (!intervalLoaded.current) {
          setIntervalInput(cfg.interval_seconds);
          intervalLoaded.current = true;
        }
        if (!thresholdsLoaded.current) {
          const draft: Record<string, string> = {};
          for (const f of THRESHOLD_FIELDS) draft[f.key] = String(cfg.thresholds[f.key] ?? "");
          setThresholdDraft(draft);
          thresholdsLoaded.current = true;
        }
      }
      setAccount(acc);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, []);

  useEffect(() => {
    const id = setInterval(() => setNow(Date.now() / 1000), 1_000);
    return () => clearInterval(id);
  }, []);

  useEffect(() => {
    load();
    const id = setInterval(load, status?.enabled ? 5_000 : 15_000);
    return () => clearInterval(id);
  }, [load, status?.enabled]);

  const act = async (fn: () => Promise<unknown>, successMessage?: string) => {
    setBusy(true);
    setNotice(null);
    try {
      const result = await fn();
      await load();
      if (successMessage) {
        setNotice(successMessage);
      } else if (result && typeof result === "object" && "opened" in (result as any)) {
        const r = result as any;
        setNotice(`Ciclo ejecutado: ${r.opened ?? 0} abiertas, ${r.closed ?? 0} cerradas`);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const saveInterval = async () => {
    const value = Math.round(Number(intervalInput));
    if (!Number.isFinite(value)) {
      setError("Intervalo no válido");
      return;
    }
    await act(async () => {
      const cfg = await saveTradingConfig({ interval_seconds: value });
      setConfig(cfg);
      setIntervalInput(cfg.interval_seconds);
    }, `Intervalo de revisión: ${value}s`);
  };

  const saveThresholds = async () => {
    const thresholds: Record<string, number> = {};
    for (const f of THRESHOLD_FIELDS) {
      const n = Number(thresholdDraft[f.key]);
      if (!Number.isFinite(n)) {
        setError(`Valor no válido para ${f.label}`);
        return;
      }
      thresholds[f.key] = n;
    }
    await act(async () => {
      const cfg = await saveTradingConfig({ thresholds });
      setConfig(cfg);
      const draft: Record<string, string> = {};
      for (const f of THRESHOLD_FIELDS) draft[f.key] = String(cfg.thresholds[f.key] ?? "");
      setThresholdDraft(draft);
    }, "Parámetros de riesgo/entrada guardados");
  };

  const applyBalance = async (reset = false) => {
    if (status?.mode === "demo") {
      const amount = Number(balanceInput);
      if (!Number.isFinite(amount) || amount <= 0) {
        setError("Introduce un importe válido para el topUp demo");
        return;
      }
      await act(() => demoTopUp(amount), `TopUp demo aplicado: +${amount}`);
      setBalanceInput("");
      return;
    }
    if (reset) {
      await act(() => setPaperBalance({ reset: true }), "Balance paper reiniciado");
      return;
    }
    const amount = Number(balanceInput);
    if (!Number.isFinite(amount) || amount < 0) {
      setError("Introduce un balance paper válido");
      return;
    }
    await act(() => setPaperBalance({ amount }), `Balance paper fijado en ${amount}`);
    setBalanceInput("");
  };

  const switchMode = async (mode: "paper" | "demo") => {
    if (mode === status?.mode) return;
    if (
      mode === "demo" &&
      !window.confirm(
        "Cambiar a CUENTA DEMO de Capital.com: se enviarán órdenes reales (dinero ficticio) mientras la supervisión esté activa. ¿Continuar?",
      )
    ) {
      return;
    }
    await act(async () => {
      const cfg = await saveTradingConfig({ mode });
      setConfig(cfg);
    }, `Modo cambiado a ${mode.toUpperCase()}`);
  };

  if (!status) {
    return (
      <div className="flex h-full items-center justify-center text-sm text-slate-500">
        {error ?? "Cargando trading…"}
      </div>
    );
  }

  const supervisor = status.supervisor;
  const countdown =
    supervisor?.next_run_at != null
      ? Math.max(0, Math.round(supervisor.next_run_at - now))
      : null;
  const phase = !status.enabled
    ? "DESACTIVADO"
    : status.paused
    ? "PAUSA ENTRADAS"
    : status.cycle?.running
    ? "TRABAJANDO"
    : "ESPERANDO";
  const badge = !status.enabled
    ? { text: "DESACTIVADO", cls: "bg-slate-700 text-slate-200" }
    : status.paused
    ? { text: "EN PAUSA", cls: "bg-amber-600/80 text-white" }
    : { text: "ACTIVO", cls: "bg-emerald-600 text-white" };

  return (
    <div className="flex h-full flex-col bg-[#0a0e13] text-slate-200">
      <header className="flex shrink-0 items-center justify-between gap-3 border-b border-[#202936] bg-[#0d1219] px-4 py-3">
        <div className="flex items-center gap-3">
          <button
            onClick={onBack}
            className="flex items-center gap-1.5 rounded-md border border-slate-700 px-3 py-1.5 text-xs text-slate-300 hover:bg-slate-800 transition"
          >
            <Icon name="chevron-down" size={14} className="mr-1 rotate-90" /> Volver al dashboard
          </button>
          <div className="flex items-center gap-3">
            <div className="flex h-8 w-8 items-center justify-center rounded-md border border-emerald-500/30 bg-emerald-500/10 text-emerald-400">
              <Icon name="candles" size={18} />
            </div>
            <div className="leading-none">
              <h1 className="text-lg font-bold text-slate-100">Trading</h1>
              <p className="text-xs text-slate-500">Bot de trading de banderas chartistas</p>
            </div>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          {status.enabled && (
            <span className="rounded-full border border-slate-700 px-3 py-1 text-xs text-slate-300">
              Próxima revisión: {countdown != null ? `${countdown}s` : "—"}
            </span>
          )}
          <span className={`rounded-full px-3 py-1 text-xs font-semibold ${badge.cls}`}>
            {badge.text}
          </span>
          <div className="flex overflow-hidden rounded-full border border-slate-700 text-xs">
            <button
              disabled={busy}
              onClick={() => switchMode("paper")}
              className={`px-3 py-1 disabled:opacity-50 ${
                status.mode === "paper"
                  ? "bg-slate-700 text-white"
                  : "text-slate-400 hover:bg-slate-800"
              }`}
            >
              PAPER
            </button>
            <button
              disabled={busy}
              onClick={() => switchMode("demo")}
              className={`px-3 py-1 disabled:opacity-50 ${
                status.mode === "demo"
                  ? "bg-sky-700 text-white"
                  : "text-slate-400 hover:bg-slate-800"
              }`}
            >
              DEMO REAL
            </button>
          </div>
          <button
            disabled={busy}
            onClick={() => act(() => setTradingEnabled(!status.enabled))}
            className={`rounded-lg border px-3 py-1.5 text-xs font-semibold disabled:opacity-50 disabled:cursor-not-allowed ${
              status.enabled
                ? "border-rose-700/60 bg-rose-900/30 text-rose-200 hover:bg-rose-900/50"
                : "border-emerald-700/60 bg-emerald-900/30 text-emerald-200 hover:bg-emerald-900/50"
            }`}
          >
            {status.enabled ? "Desactivar bot" : "Activar bot"}
          </button>
          {status.enabled && (
            <>
              <button
                disabled={busy}
                onClick={() => act(() => setTradingPaused(!status.paused))}
                className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-800 disabled:opacity-50 disabled:cursor-not-allowed"
              >
                {status.paused ? "Reanudar entradas" : "Pausar nuevas entradas"}
              </button>
              <button
                disabled={busy}
                onClick={() => act(runTradingCycle)}
                className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-800 disabled:opacity-50 disabled:cursor-not-allowed"
              >
                Ejecutar ciclo ahora
              </button>
            </>
          )}
          {notice && <span className="text-xs text-emerald-400">{notice}</span>}
          {error && <span className="text-xs text-rose-400">{error}</span>}
        </div>
      </header>

      {(status.config_error || status.cycle?.last_error) && (
        <div className="rounded-xl border border-rose-800 bg-rose-950/40 p-3 text-sm text-rose-300">
          {status.config_error ?? status.cycle.last_error}
        </div>
      )}

      <div className="flex h-full min-h-0 flex-col overflow-y-auto p-4">
        {/* Estado del proceso + control de intervalo y balance */}
        <div className="mb-4 grid grid-cols-1 gap-3 lg:grid-cols-3">
          <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-3">
            <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-500">
              Proceso del bot
            </p>
            <div className="mt-1 flex items-center gap-2">
              <span
                className={`h-2 w-2 rounded-full ${
                  phase === "TRABAJANDO"
                    ? "bg-emerald-400 animate-pulse"
                    : phase === "DESACTIVADO"
                    ? "bg-rose-400"
                    : phase === "PAUSA ENTRADAS"
                    ? "bg-amber-400"
                    : "bg-sky-400 animate-pulse"
                }`}
              />
              <span className="text-sm font-semibold text-slate-100">{phase}</span>
            </div>
            <p className="mt-1 text-[11px] text-slate-400">
              {status.enabled
                ? "Ejecutándose en segundo plano (sin depender de esta pantalla)."
                : "Bot desactivado."}
            </p>
            <p className="mt-0.5 text-[11px] text-slate-500">
              Último ciclo:{" "}
              {status.cycle?.last_run_at ? fmtTime(status.cycle.last_run_at) : "—"}
              {status.cycle?.last_duration_ms != null && ` (${status.cycle.last_duration_ms} ms)`}
            </p>
            {status.cycle?.blocked_reason && (
              <p className="mt-0.5 text-[11px] text-amber-400">
                En espera: {status.cycle.blocked_reason}
              </p>
            )}
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-3">
            <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-500">
              Revisión alineada a vela 1m
            </p>
            <div className="mt-1 flex items-center gap-2">
              <input
                type="number"
                min={config?.min_interval_seconds ?? 5}
                max={config?.max_interval_seconds ?? 60}
                step={5}
                value={intervalInput}
                onChange={(e) => setIntervalInput(Number(e.target.value))}
                className="w-24 rounded border border-slate-700 bg-slate-950 px-2 py-1 text-sm text-slate-100"
              />
              <span className="text-xs text-slate-400">segundos</span>
              <button
                disabled={busy}
                onClick={saveInterval}
                className="rounded border border-slate-700 px-2 py-1 text-xs text-slate-200 hover:bg-slate-800 disabled:opacity-50"
              >
                Guardar
              </button>
            </div>
            <p className="mt-1 text-[11px] text-slate-500">
              Corre en :{String(config?.interval_seconds ?? status.interval_seconds).padStart(2, "0")}, :{String(((config?.interval_seconds ?? status.interval_seconds) * 2) % 60).padStart(2, "0")}… y al cierre (:00) de cada vela 1m.
            </p>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-3">
            <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-500">
              Balance {status.mode === "paper" ? "paper (simulado)" : "cuenta DEMO"}
            </p>
            <p className="mt-1 text-lg font-semibold text-slate-100">
              {account ? account.balance.toFixed(2) : "—"}{" "}
              <span className="text-xs font-normal text-slate-400">
                {account?.currency ?? ""}
              </span>
            </p>
            <div className="mt-1 flex items-center gap-2">
              <input
                type="number"
                min={0}
                value={balanceInput}
                onChange={(e) => setBalanceInput(e.target.value)}
                placeholder={status.mode === "paper" ? "nuevo balance" : "topUp demo"}
                className="w-28 rounded border border-slate-700 bg-slate-950 px-2 py-1 text-sm text-slate-100"
              />
              <button
                disabled={busy}
                onClick={() => applyBalance(false)}
                className="rounded border border-emerald-700/60 bg-emerald-900/30 px-2 py-1 text-xs text-emerald-200 hover:bg-emerald-900/50 disabled:opacity-50"
              >
                {status.mode === "paper" ? "Fijar" : "Añadir"}
              </button>
              {status.mode === "paper" && (
                <button
                  disabled={busy}
                  onClick={() => applyBalance(true)}
                  className="rounded border border-slate-700 px-2 py-1 text-xs text-slate-200 hover:bg-slate-800 disabled:opacity-50"
                >
                  Reset
                </button>
              )}
            </div>
          </div>
        </div>

        {resCfg && <div className="mb-4"><ResolutionPanel config={resCfg} onChanged={setResCfg} /></div>}

        <div className="mb-4 rounded-xl border border-slate-800 bg-slate-900/60 p-3">
          <div className="flex items-center justify-between gap-2">
            <div>
              <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-500">
                Parámetros del bot (riesgo y entrada)
              </p>
              <p className="mt-0.5 text-[11px] text-slate-500">
                Ajustables en caliente. “Riesgo por trade” es el % del balance que se pierde si toca el stop.
              </p>
            </div>
            <button
              disabled={busy}
              onClick={saveThresholds}
              className="rounded border border-emerald-700/60 bg-emerald-900/30 px-3 py-1.5 text-xs text-emerald-200 hover:bg-emerald-900/50 disabled:opacity-50"
            >
              Guardar parámetros
            </button>
          </div>
          <div className="mt-3 grid grid-cols-2 gap-2 md:grid-cols-3 xl:grid-cols-5">
            {THRESHOLD_FIELDS.map((f) => (
              <label key={f.key} className="text-[10px] text-slate-400">
                <span className="mb-1 block">{f.label}{f.suffix ? ` (${f.suffix})` : ""}</span>
                <input
                  type="number"
                  step={f.step}
                  value={thresholdDraft[f.key] ?? ""}
                  onChange={(e) => setThresholdDraft((d) => ({ ...d, [f.key]: e.target.value }))}
                  className="w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-sm text-slate-100"
                />
              </label>
            ))}
          </div>
          <p className="mt-2 text-[11px] text-slate-600">
            Riesgo actual: {status.thresholds.risk_per_trade_pct}% del balance (~
            {account ? ((account.balance * (Number(thresholdDraft.risk_per_trade_pct ?? status.thresholds.risk_per_trade_pct)) ) / 100).toFixed(2) : "—"} {account?.currency ?? "USD"} por trade)
            · máx. {status.thresholds.max_open_trades} abiertas · pérdida diaria {status.thresholds.max_daily_loss_pct}%.
          </p>
        </div>

        {/* Decisiones del bot - movido arriba para visibilidad inmediata */}
        <div className="mb-4 flex flex-col" style={{ minHeight: "220px", maxHeight: "420px" }}>
          <h2 className="mb-2 text-sm font-semibold uppercase tracking-[0.16em] text-slate-400">
            Decisiones del bot ({decisions.length})
          </h2>
          <div className="flex-1 overflow-y-auto space-y-1">
            {decisions.length === 0 ? (
              <p className="p-4 text-xs text-slate-500 text-center">Sin decisiones aún.</p>
            ) : (
              <ul className="space-y-1 text-xs">
                {decisions.map((d, i) => (
                  <li key={i} className="px-3 py-1.5 text-slate-300 border-b border-slate-800/50 last:border-b-0">
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-2">
                        <span className="text-[10px] text-slate-500">{fmtTime(d.at)}</span>
                        <span className="font-medium text-slate-200">{d.epic}</span>
                        {d.resolution && (
                          <span className="rounded border border-slate-700 px-1.5 py-0.5 text-[9px] text-slate-400">
                            {resolutionLabel(d.resolution)}
                          </span>
                        )}
                      </div>
                      <span className={`text-[10px] font-semibold ${d.action === "apertura" ? "text-emerald-400" : "text-rose-400"}`}>
                        {d.action}
                      </span>
                    </div>
                    <div className="mt-0.5 flex items-center gap-2">
                      <span className="text-[10px] text-slate-500">{d.reason}</span>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>

        {/* Métricas principales */}
        <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5 mb-4">
          {status.paper_balance != null && (
            <Stat label="Balance simulado" value={status.paper_balance.toFixed(2)} />
          )}
          <Stat label="P/L acumulado" value={money(status.total_pnl)} tone={pnlColor(status.total_pnl)} />
          <Stat label="Operaciones cerradas" value={`${status.closed_trades}`} />
          <Stat label="% Acierto" value={status.win_rate == null ? "—" : `${Math.round(status.win_rate * 100)}%`} />
          <Stat label="R medio" value={status.avg_r == null ? "—" : status.avg_r.toFixed(2)} tone={pnlColor(status.avg_r)} />
          <Stat label="Profit factor" value={status.profit_factor == null ? "—" : status.profit_factor.toFixed(2)} />
        </div>

        {/* Panel de aprendizaje */}
        {status.learners ? (
          <div className="mb-4">
            <PredictionStatsPanel prediction={null} phase={status.enabled ? "live" : "offline"} learners={status.learners} />
          </div>
        ) : null}

        {/* Operaciones abiertas */}
        <div className="flex-1 flex flex-col overflow-hidden">
          <div className="flex items-center justify-between mb-2">
            <h2 className="text-sm font-semibold uppercase tracking-[0.16em] text-slate-400">
              Operaciones abiertas ({open.length})
            </h2>
          </div>
          <TradeTable rows={open} showClose onClose={(id: number) => act(() => closeTrade(id))} busy={busy} />
        </div>

        {/* Últimas cerradas */}
        <div className="mt-4 flex-1 flex flex-col overflow-hidden">
          <h2 className="mb-2 text-sm font-semibold uppercase tracking-[0.16em] text-slate-400">
            Últimas cerradas ({closed.length})
          </h2>
          <TradeTable rows={closed} />
        </div>


      </div>
    </div>
  );
}