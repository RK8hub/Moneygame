import type {
  Account,
  Decision,
  InstrumentDetail,
  InstrumentSummary,
  MarketSearchResult,
  RefreshResult,
  ResolutionConfig,
  TradingStatus,
  TradeRow,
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

async function postJson<T>(path: string, body?: unknown): Promise<T> {
  return getJson<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
}

async function putJson<T>(path: string, body?: unknown): Promise<T> {
  return getJson<T>(path, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
}

export function fetchInstruments(lookback = 5): Promise<InstrumentSummary[]> {
  return getJson<InstrumentSummary[]>(`/instruments?lookback=${lookback}`);
}

export function fetchInstrument(
  epic: string,
  lookback = 8,
  resolution?: string,
): Promise<InstrumentDetail> {
  const params = new URLSearchParams({ lookback: String(lookback) });
  if (resolution) params.set("resolution", resolution);
  return getJson<InstrumentDetail>(
    `/instruments/${encodeURIComponent(epic)}?${params.toString()}`,
  );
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

// --------------------------------------------------------------------------- #
// Trading (bot de aprendizaje de banderas)
// --------------------------------------------------------------------------- #

export function fetchTradingStatus(): Promise<TradingStatus> {
  return getJson<TradingStatus>("/trading/status");
}

export function sendHeartbeat(): Promise<import("./types").SupervisorStatus> {
  return postJson<import("./types").SupervisorStatus>("/trading/heartbeat");
}

export function fetchTradingConfig(): Promise<import("./types").TradingConfig> {
  return getJson<import("./types").TradingConfig>("/trading/config");
}

export function saveTradingConfig(body: {
  mode?: "paper" | "demo";
  interval_seconds?: number;
  thresholds?: Record<string, number>;
}): Promise<import("./types").TradingConfig> {
  return putJson<import("./types").TradingConfig>("/trading/config", body);
}

export function fetchTradingAccount(): Promise<import("./types").TradingAccount> {
  return getJson<import("./types").TradingAccount>("/trading/account");
}

export function setPaperBalance(body: {
  amount?: number;
  reset?: boolean;
}): Promise<{ mode: string; balance: number }> {
  return postJson<{ mode: string; balance: number }>("/trading/balance", body);
}

export function demoTopUp(amount: number): Promise<{ mode: string; amount: number }> {
  return postJson<{ mode: string; amount: number }>("/trading/demo/topup", { amount });
}

export function fetchTrades(
  status: "open" | "closed" = "open",
  limit = 50,
): Promise<TradeRow[]> {
  const params = new URLSearchParams({ status, limit: String(limit) });
  return getJson<TradeRow[]>(`/trading/trades?${params.toString()}`);
}

export function fetchDecisions(): Promise<Decision[]> {
  return getJson<Decision[]>("/trading/decisions");
}

export function runTradingCycle(): Promise<Record<string, unknown>> {
  return postJson<Record<string, unknown>>("/trading/run");
}

export function closeTrade(tradeId: number): Promise<TradeRow> {
  return postJson<TradeRow>(`/trading/trades/${tradeId}/close`);
}

export function setTradingPaused(paused: boolean): Promise<{ paused: boolean }> {
  const path = paused ? "/trading/pause" : "/trading/resume";
  return postJson<{ paused: boolean }>(path);
}

export function setTradingEnabled(enabled: boolean): Promise<{ enabled: boolean; run?: unknown }> {
  const path = enabled ? "/trading/enable" : "/trading/disable";
  return postJson<{ enabled: boolean; run?: unknown }>(path);
}

export function fetchResolutions(): Promise<ResolutionConfig> {
  return getJson<ResolutionConfig>("/trading/resolutions");
}

export function saveResolutions(body: {
  main?: string;
  trading?: string[];
}): Promise<ResolutionConfig> {
  return putJson<ResolutionConfig>("/trading/resolutions", body);
}

export function waitForRefresh(maxSeconds = 30): Promise<ResolutionConfig> {
  const deadline = Date.now() + maxSeconds * 1000;
  const poll = async (): Promise<ResolutionConfig> => {
    const cfg = await fetchResolutions();
    if (!cfg.refreshing) return cfg;
    if (Date.now() > deadline) return cfg;
    await new Promise((r) => setTimeout(r, 1000));
    return poll();
  };
  return poll();
}

export function toggleLive(): Promise<{ enabled: boolean; source: string }> {
  return postJson<{ enabled: boolean; source: string }>("/live/toggle");
}
