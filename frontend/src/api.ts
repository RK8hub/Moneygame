import type {
  Account,
  InstrumentDetail,
  InstrumentSummary,
  MarketSearchResult,
  RefreshResult,
} from "./types";

const BASE = "/api";

async function getJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE}${path}`, init);
  if (!response.ok) {
    const message = await response.text();
    throw new Error(`${response.status} ${response.statusText}: ${message}`);
  }
  return (await response.json()) as T;
}

export function fetchInstruments(lookback = 5): Promise<InstrumentSummary[]> {
  return getJson<InstrumentSummary[]>(`/instruments?lookback=${lookback}`);
}

export function fetchInstrument(epic: string, lookback = 8): Promise<InstrumentDetail> {
  return getJson<InstrumentDetail>(`/instruments/${encodeURIComponent(epic)}?lookback=${lookback}`);
}

export function refreshData(): Promise<RefreshResult> {
  return getJson<RefreshResult>("/refresh", { method: "POST" });
}

export function fetchAccount(): Promise<Account> {
  return getJson<Account>("/account");
}

export function searchMarkets(q: string, limit = 10): Promise<MarketSearchResult[]> {
  const params = new URLSearchParams({ q, limit: String(limit) });
  return getJson<MarketSearchResult[]>(`/markets/search?${params.toString()}`);
}

export function addInstrument(epic: string): Promise<InstrumentSummary> {
  return getJson<InstrumentSummary>("/instruments", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ epic }),
  });
}

export function removeInstrument(epic: string): Promise<{ removed: boolean }> {
  return getJson<{ removed: boolean }>(`/instruments/${encodeURIComponent(epic)}`, {
    method: "DELETE",
  });
}

export function liveUrl(): string {
  const configured = import.meta.env.VITE_LIVE_URL as string | undefined;
  if (configured) return configured;
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${window.location.host}/api/live`;
}
