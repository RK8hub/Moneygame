import { useEffect, useRef, useState } from "react";
import { searchMarkets } from "../api";
import { fmtPct, fmtPrice } from "../format";
import type { MarketSearchResult } from "../types";
import { Icon } from "./Icon";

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
    <div ref={containerRef} className="relative border-b border-[#202936] p-2.5">
      <div className="relative">
        <Icon
          name="search"
          size={14}
          className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-500"
        />
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onFocus={() => {
            if (results.length > 0 || error) setOpen(true);
          }}
          placeholder="Buscar mercado o símbolo…"
          autoComplete="off"
          aria-label="Buscar instrumento"
          className="h-8 w-full rounded-md border border-[#253040] bg-[#0a0e13] pl-8 pr-16 text-xs text-slate-100 outline-none transition placeholder:text-slate-600 focus:border-emerald-500/60 focus:ring-1 focus:ring-emerald-500/20"
        />
        <div className="absolute right-1.5 top-1/2 flex -translate-y-1/2 items-center gap-1">
          {loading && (
            <span className="h-3 w-3 animate-spin rounded-full border border-slate-600 border-t-emerald-400" />
          )}
          {query && !loading && (
            <button
              type="button"
              onClick={() => {
                setQuery("");
                setOpen(false);
              }}
              className="flex h-5 w-5 items-center justify-center rounded text-slate-500 transition hover:bg-[#1a2230] hover:text-slate-300"
              aria-label="Limpiar búsqueda"
            >
              <Icon name="x" size={12} />
            </button>
          )}
        </div>
      </div>

      {open && query.trim().length >= 1 && (
        <div className="absolute left-2.5 right-2.5 top-full z-30 mt-1 max-h-80 overflow-y-auto rounded-md border border-[#2a3546] bg-[#111822] shadow-2xl shadow-black/50">
          <div className="flex items-center justify-between border-b border-[#202936] px-3 py-2">
            <span className="text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-500">
              Resultados
            </span>
            {loading && <span className="text-[10px] text-slate-500">Buscando…</span>}
          </div>
          {error && <p className="px-3 py-2 text-xs text-rose-400">{error}</p>}
          {!error && !loading && results.length === 0 && (
            <p className="px-3 py-3 text-xs text-slate-500">Sin resultados.</p>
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
                className="flex items-center gap-2 border-b border-[#202936]/70 px-3 py-2 transition last:border-b-0 hover:bg-[#151d28]"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-semibold text-slate-100">
                      {r.symbol || r.epic}
                    </span>
                    <span className="rounded border border-[#2a3546] bg-[#151d28] px-1.5 py-0.5 text-[9px] uppercase tracking-wide text-slate-500">
                      {r.kind}
                    </span>
                  </div>
                  <p className="truncate text-[11px] text-slate-500" title={r.name}>
                    {r.name}
                  </p>
                  <div className="mt-0.5 flex items-center gap-2 text-[10px] tabular-nums text-slate-400">
                    <span>{fmtPrice(r.bid ?? null)}</span>
                    <span className={changeColor}>{fmtPct(change ?? null)}</span>
                  </div>
                </div>
                <button
                  onClick={() => handleAdd(r.epic)}
                  disabled={already || addingEpic !== null}
                  className={`flex h-6 shrink-0 items-center gap-1 rounded border px-2 text-[10px] font-semibold transition ${
                    already
                      ? "cursor-default border-[#2a3546] bg-[#151d28] text-slate-500"
                      : "border-emerald-500/30 bg-emerald-500/10 text-emerald-300 hover:border-emerald-400/50 hover:bg-emerald-500/15 disabled:opacity-50"
                  }`}
                  title={already ? "Ya está en la watchlist" : "Agregar a watchlist"}
                >
                  {!already && <Icon name="plus" size={10} />}
                  {adding ? "…" : already ? "Agregado" : "Añadir"}
                </button>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
