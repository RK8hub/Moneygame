import { useCallback, useEffect, useRef, useState } from "react";
import {
  addInstrument,
  fetchAccount,
  fetchInstrument,
  fetchInstruments,
  refreshData,
  removeInstrument,
} from "./api";
import { AccountBar } from "./components/AccountBar";
import { InstrumentDetail } from "./components/InstrumentDetail";
import { InstrumentList } from "./components/InstrumentList";
import { SearchBox } from "./components/SearchBox";
import type { Account, InstrumentDetail as Detail, InstrumentSummary } from "./types";

export default function App() {
  const [instruments, setInstruments] = useState<InstrumentSummary[]>([]);
  const [account, setAccount] = useState<Account | null>(null);
  const [selectedEpic, setSelectedEpic] = useState<string | null>(null);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [loading, setLoading] = useState(true);
  const [accountLoading, setAccountLoading] = useState(true);
  const [detailLoading, setDetailLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const selectedRef = useRef<string | null>(null);

  selectedRef.current = selectedEpic;

  const loadInstruments = useCallback(async (selectFirst = false) => {
    const data = await fetchInstruments(5);
    setInstruments(data);
    if (selectFirst && data.length > 0) {
      setSelectedEpic((current) => (current && data.some((i) => i.epic === current) ? current : data[0].epic));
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

  const loadDetail = useCallback(async (epic: string) => {
    setDetailLoading(true);
    try {
      const data = await fetchInstrument(epic, 8);
      setDetail(data);
      return data;
    } finally {
      setDetailLoading(false);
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
    if (!selectedEpic) {
      setDetail(null);
      return;
    }
    let active = true;
    setDetailLoading(true);
    (async () => {
      try {
        const data = await fetchInstrument(selectedEpic, 8);
        if (active) setDetail(data);
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : String(err));
      } finally {
        if (active) setDetailLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [selectedEpic]);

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
        await loadDetail(selectedRef.current);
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
        if (!next) setDetail(null);
      }
      loadAccount().catch(() => undefined);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  return (
    <div className="flex h-full flex-col bg-slate-950">
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 px-6 py-3">
        <div>
          <h1 className="text-lg font-bold text-slate-100">
            Moneygame <span className="text-slate-500">· watchlist · banderas · noticias</span>
          </h1>
          <p className="text-xs text-slate-500">
            Watchlist dinámica · últimas banderas · predicción determinista
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <AccountBar account={account} loading={accountLoading} />
          {error && (
            <span className="max-w-xs truncate text-xs text-rose-400" title={error}>
              {error}
            </span>
          )}
          <button
            onClick={handleRefresh}
            disabled={refreshing}
            className="rounded-lg bg-emerald-600 px-4 py-2 text-sm font-medium text-white transition hover:bg-emerald-500 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {refreshing ? "Actualizando…" : "Actualizar"}
          </button>
        </div>
      </header>

      <div className="grid min-h-0 flex-1 grid-cols-1 md:grid-cols-[320px_1fr]">
        <aside className="flex min-h-0 flex-col border-b border-slate-800 md:border-b-0 md:border-r">
          <SearchBox watchedEpics={instruments.map((i) => i.epic)} onAdd={handleAdd} />
          <div className="min-h-0 flex-1">
            {loading ? (
              <p className="p-4 text-sm text-slate-500">Cargando instrumentos…</p>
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

        <main className="min-h-0">
          {detailLoading && !detail ? (
            <p className="p-6 text-sm text-slate-500">Cargando análisis…</p>
          ) : detail ? (
            <InstrumentDetail detail={detail} />
          ) : (
            <p className="p-6 text-sm text-slate-500">Busca un instrumento para empezar.</p>
          )}
        </main>
      </div>
    </div>
  );
}
