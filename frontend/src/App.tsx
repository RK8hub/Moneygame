import { useCallback, useEffect, useRef, useState } from "react";
import {
  addInstrument,
  fetchAccount,
  fetchInstruments,
  refreshData,
  removeInstrument,
} from "./api";
import { AccountBar } from "./components/AccountBar";
import { AnalysisRail } from "./components/AnalysisRail";
import { Icon } from "./components/Icon";
import { InstrumentDetail } from "./components/InstrumentDetail";
import { InstrumentList } from "./components/InstrumentList";
import { ResolutionSwitcher } from "./components/ResolutionSwitcher";
import { SearchBox } from "./components/SearchBox";
import { TradingPage } from "./pages/TradingPage";
import { PruebaPage } from "./pages/PruebaPage";
import { useLiveDetail } from "./hooks/useLiveDetail";
import type { Account, InstrumentSummary } from "./types";

export default function App() {
  const [instruments, setInstruments] = useState<InstrumentSummary[]>([]);
  const [account, setAccount] = useState<Account | null>(null);
  const [selectedEpic, setSelectedEpic] = useState<string | null>(null);
  const [view, setView] = useState<"dashboard" | "trading" | "prueba">("dashboard");
  const [resolution, setResolution] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [accountLoading, setAccountLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const selectedRef = useRef<string | null>(null);
  const {
    detail,
    phase,
    source,
    lastUpdate,
    resetKey,
    reload: reloadDetail,
    toggleLive,
  } = useLiveDetail(selectedEpic, resolution);

  selectedRef.current = selectedEpic;

  useEffect(() => {
    const path = window.location.pathname;
    if (path === "/trading") setView("trading");
    else if (path === "/prueba") setView("prueba");
  }, []);

  const loadInstruments = useCallback(async (selectFirst = false) => {
    const data = await fetchInstruments(5);
    setInstruments(data);
    if (selectFirst && data.length > 0) {
      setSelectedEpic((current) =>
        current && data.some((i) => i.epic === current) ? current : data[0].epic,
      );
    }
    return data;
  }, []);

  const loadAccount = useCallback(async () => {
    setAccountLoading(true);
    try {
      const data = await fetchAccount();
      setAccount(data);
      return data;
    } finally {
      setAccountLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const data = await loadInstruments(true);
        if (active && data.length > 0 && !selectedRef.current) {
          setSelectedEpic(data[0].epic);
        }
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : String(err));
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [loadInstruments]);

  useEffect(() => {
    let active = true;
    loadAccount().catch((err) => {
      if (active) setError(err instanceof Error ? err.message : String(err));
    });
    return () => {
      active = false;
    };
  }, [loadAccount]);

  useEffect(() => {
    const id = setInterval(() => {
      loadInstruments(false).catch(() => undefined);
      loadAccount().catch(() => undefined);
    }, 60_000);
    return () => clearInterval(id);
  }, [loadInstruments, loadAccount]);

  async function handleRefresh() {
    setRefreshing(true);
    setError(null);
    try {
      await refreshData();
      await loadInstruments(true);
      await loadAccount();
      if (selectedRef.current) {
        await reloadDetail();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setRefreshing(false);
    }
  }

  async function handleAdd(epic: string) {
    setError(null);
    await addInstrument(epic);
    await loadInstruments(false);
    setSelectedEpic(epic);
    loadAccount().catch(() => undefined);
  }

  async function handleRemove(epic: string) {
    setError(null);
    try {
      await removeInstrument(epic);
      const data = await loadInstruments(false);
      if (selectedRef.current === epic) {
        const next = data[0]?.epic ?? null;
        setSelectedEpic(next);
      }
      loadAccount().catch(() => undefined);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  const goToTrading = () => setView("trading");
  const goToDashboard = () => setView("dashboard");

  if (view === "trading") {
    return <TradingPage onBack={goToDashboard} />;
  }
  if (view === "prueba") {
    return <PruebaPage />;
  }

  return (
    <div className="flex h-full flex-col bg-[#0a0e13] text-slate-200">
      <header className="flex h-14 shrink-0 items-center gap-3 border-b border-[#202936] bg-[#0d1219] px-3 sm:px-4">
        <div className="flex shrink-0 items-center gap-2.5">
          <div className="relative flex h-8 w-8 items-center justify-center rounded-md border border-emerald-500/30 bg-emerald-500/10 text-emerald-400">
            <Icon name="candles" size={18} />
            <span className="absolute -right-0.5 -top-0.5 h-2 w-2 rounded-full bg-emerald-400 ring-2 ring-[#0d1219]" />
          </div>
          <div className="leading-none">
            <p className="text-[13px] font-semibold tracking-[0.14em] text-slate-100">MONEYGAME</p>
            <p className="mt-1 hidden text-[10px] uppercase tracking-[0.18em] text-slate-500 sm:block">
              Trading terminal
            </p>
          </div>
        </div>

        <div className="ml-2 hidden h-5 w-px bg-[#202936] sm:block" />
        <div className="hidden items-center gap-1.5 rounded-md border border-[#202936] bg-[#10161f] px-2 py-1 text-[11px] text-slate-400 sm:flex">
          <Icon name="trend" size={13} className="text-emerald-400" />
          Análisis de banderas
        </div>

        <div className="ml-auto flex min-w-0 items-center gap-2">
          <AccountBar account={account} loading={accountLoading} />
          <ResolutionSwitcher
            options={[
              { key: "MINUTE", label: "1m", seconds: 60 },
              { key: "MINUTE_5", label: "5m", seconds: 300 },
              { key: "MINUTE_15", label: "15m", seconds: 900 },
              { key: "MINUTE_30", label: "30m", seconds: 1800 },
              { key: "HOUR", label: "1h", seconds: 3600 },
              { key: "HOUR_4", label: "4h", seconds: 14400 },
              { key: "DAY", label: "1d", seconds: 86400 },
            ]}
            value={resolution ?? "MINUTE_15"}
            onChange={(key: string) => setResolution(key)}
          />
          <button
            onClick={handleRefresh}
            disabled={refreshing}
            className="flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2.5 text-xs font-semibold text-emerald-300 transition hover:border-emerald-400/50 hover:bg-emerald-500/15 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Icon name="refresh" size={14} className={refreshing ? "animate-spin" : ""} />
            <span className="hidden sm:inline">{refreshing ? "Actualizando…" : "Actualizar"}</span>
          </button>
          <button
            onClick={goToTrading}
            className="flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-slate-700 px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-800 transition"
          >
            <Icon name="trend" size={14} /> Trading
          </button>
        </div>
      </header>

      {error && (
        <div className="flex shrink-0 items-center gap-2 border-b border-rose-500/20 bg-rose-500/10 px-4 py-1.5 text-[11px] text-rose-300">
          <Icon name="x" size={12} className="shrink-0" />
          <span className="truncate" title={error}>
            {error}
          </span>
        </div>
      )}

      <div className="grid min-h-0 flex-1 grid-cols-1 overflow-y-auto md:grid-cols-[280px_minmax(0,1fr)] lg:grid-cols-[260px_minmax(0,1fr)_310px] lg:overflow-hidden xl:grid-cols-[280px_minmax(0,1fr)_340px]">
        <aside className="flex min-h-[360px] flex-col border-b border-[#202936] bg-[#0d1219] md:min-h-0 md:border-b-0 md:border-r">
          <SearchBox watchedEpics={instruments.map((i) => i.epic)} onAdd={handleAdd} />
          <div className="min-h-0 flex-1">
            {loading ? (
              <div className="space-y-2 p-3">
                {[0, 1, 2, 3].map((item) => (
                  <div key={item} className="h-14 animate-pulse rounded-md bg-[#131a23]" />
                ))}
              </div>
            ) : (
              <InstrumentList
                instruments={instruments}
                selectedEpic={selectedEpic}
                onSelect={setSelectedEpic}
                onRemove={handleRemove}
              />
            )}
          </div>
        </aside>

        <main className="min-h-[560px] min-w-0 bg-[#0a0e13] lg:min-h-0">
          {selectedEpic && !detail ? (
            <div className="flex h-full min-h-[420px] items-center justify-center">
              <div className="flex items-center gap-2 text-sm text-slate-500">
                <Icon name="pulse" size={16} className="animate-pulse text-emerald-400" />
                Cargando análisis…
              </div>
            </div>
          ) : detail ? (
            <InstrumentDetail
              detail={detail}
              live={{ phase, source, lastUpdate, resetKey }}
              resolution={resolution ?? undefined}
              toggleLive={toggleLive}
            />
          ) : (
            <div className="flex h-full min-h-[420px] flex-col items-center justify-center px-6 text-center">
              <div className="flex h-12 w-12 items-center justify-center rounded-full border border-[#243041] bg-[#10161f] text-slate-500">
                <Icon name="search" size={22} />
              </div>
              <p className="mt-3 text-sm font-medium text-slate-300">
                Busca un instrumento para empezar
              </p>
              <p className="mt-1 max-w-xs text-xs text-slate-500">
                Usa el buscador de la watchlist para añadir acciones, índices, cripto o materias
                primas.
              </p>
            </div>
          )}
        </main>

        <aside className="min-h-0 border-t border-[#202936] bg-[#0d1219] md:col-span-2 lg:col-span-1 lg:border-l lg:border-t-0 overflow-y-auto">
          {detail ? (
            <AnalysisRail detail={detail} live={{ phase, source, lastUpdate }} />
          ) : (
            <div className="flex h-full min-h-[240px] items-center justify-center p-6 text-center text-xs text-slate-500">
              La predicción, banderas y noticias aparecerán aquí.
            </div>
          )}
        </aside>
      </div>
    </div>
  );
}