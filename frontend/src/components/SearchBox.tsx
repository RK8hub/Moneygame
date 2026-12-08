import { useEffect, useRef, useState } from "react";
import { searchMarkets } from "../api";
import { fmtPct, fmtPrice } from "../format";
import type { MarketSearchResult } from "../types";

interface Props {
  watchedEpics: string[];
  onAdd: (epic: string) => Promise<void> | void;
}

export function SearchBox({ watchedEpics, onAdd }: Props) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<MarketSearchResult[]>([]);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [addingEpic, setAddingEpic] = useState<string | null>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const requestId = useRef(0);

  useEffect(() => {
    const trimmed = query.trim();
    if (trimmed.length < 1) {
      setResults([]);
      setOpen(false);
      setLoading(false);
      setError(null);
      return;
    }

    const id = ++requestId.current;
    setLoading(true);
    setError(null);
    const timer = window.setTimeout(async () => {
      try {
        const data = await searchMarkets(trimmed, 10);
        if (requestId.current !== id) return;
        setResults(data);
        setOpen(true);
      } catch (err) {
        if (requestId.current !== id) return;
        setError(err instanceof Error ? err.message : String(err));
        setResults([]);
        setOpen(true);
      } finally {
        if (requestId.current === id) setLoading(false);
      }
    }, 300);

    return () => {
      window.clearTimeout(timer);
    };
  }, [query]);

  useEffect(() => {
    function onPointerDown(event: MouseEvent) {
      if (!containerRef.current?.contains(event.target as Node)) {
        setOpen(false);
      }
    }
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") setOpen(false);
    }
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, []);

  async function handleAdd(epic: string) {
    setAddingEpic(epic);
    setError(null);
    try {
      await onAdd(epic);
      if (requestId.current >= 0) {
        setQuery("");
        setResults([]);
        setOpen(false);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setAddingEpic(null);
    }
  }

  const watched = new Set(watchedEpics);

  return (
    <div ref={containerRef} className="relative border-b border-slate-800 p-3">
      <label className="mb-1 block text-[11px] font-medium uppercase tracking-wide text-slate-500">
        Buscar instrumento
      </label>
      <input
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        onFocus={() => {
          if (results.length > 0 || error) setOpen(true);
        }}
        placeholder="Ej: AAPL, S&P, gold…"
        className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder:text-slate-600 outline-none focus:border-emerald-600"
      />
      {loading && <p className="mt-1 text-xs text-slate-500">Buscando…</p>}

      {open && (query.trim().length >= 1) && (
        <div className="absolute left-3 right-3 top-full z-20 mt-1 max-h-80 overflow-y-auto rounded-xl border border-slate-700 bg-slate-900 shadow-xl">
          {error && <p className="px-3 py-2 text-xs text-rose-400">{error}</p>}
          {!error && !loading && results.length === 0 && (
            <p className="px-3 py-2 text-xs text-slate-500">Sin resultados.</p>
          )}
          {results.map((r) => {
            const already = watched.has(r.epic);
            const adding = addingEpic === r.epic;
            const change = r.change_pct;
            const changeColor =
              change == null ? "text-slate-500" : change >= 0 ? "text-emerald-400" : "text-rose-400";
            return (
              <div
                key={r.epic}
                className="flex items-center gap-2 border-b border-slate-800/70 px-3 py-2 last:border-b-0"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span className="text-sm font-semibold text-slate-100">{r.symbol || r.epic}</span>
                    <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] uppercase text-slate-400">
                      {r.kind}
                    </span>
                  </div>
                  <p className="truncate text-xs text-slate-500" title={r.name}>
                    {r.name}
                  </p>
                  <div className="mt-0.5 flex items-center gap-2 text-[11px] text-slate-400">
                    <span>{fmtPrice(r.bid ?? null)}</span>
                    <span className={changeColor}>{fmtPct(change ?? null)}</span>
                  </div>
                </div>
                <button
                  onClick={() => handleAdd(r.epic)}
                  disabled={already || addingEpic !== null}
                  className="shrink-0 rounded-md bg-emerald-600 px-2.5 py-1.5 text-xs font-medium text-white transition hover:bg-emerald-500 disabled:cursor-not-allowed disabled:opacity-50"
                  title={already ? "Ya está en la watchlist" : "Agregar a watchlist"}
                >
                  {adding ? "…" : already ? "Agregado" : "Agregar"}
                </button>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
