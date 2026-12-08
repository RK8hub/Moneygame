export type Direction = "bull" | "bear";

export interface Flag {
  id: number;
  resolution: string;
  direction: Direction;
  status: "forming" | "completed";
  pole_start_ts: number;
  pole_end_ts: number;
  flag_start_ts: number;
  flag_end_ts: number;
  breakout_ts: number | null;
  pole_height: number;
  flag_range: number;
  retracement: number;
  quality: number;
  target: number | null;
  stop: number | null;
}

export interface NewsItem {
  id: number;
  title: string;
  url: string;
  source: string;
  published_at: number;
  summary: string;
  sentiment: number;
}

export interface Prediction {
  direction: Direction;
  probability: number;
  rationale: string;
  components: Record<string, string | number | boolean | null>;
}

export interface Candle {
  ts: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

export interface InstrumentSummary {
  epic: string;
  name: string;
  symbol: string;
  kind: string;
  currency: string;
  last_price: number | null;
  change_pct: number | null;
  sentiment: number;
  flags: Flag[];
  prediction: Prediction | null;
}

export interface InstrumentDetail extends InstrumentSummary {
  candles_15m: Candle[];
  candles_daily: Candle[];
  news: NewsItem[];
}

export interface RefreshResult {
  instruments: number;
  flags: number;
  news: number;
  source: string;
}

export interface Account {
  account_id: string;
  account_name: string;
  account_type: string;
  currency: string;
  balance: number;
  available: number;
  deposit: number;
  profit_loss: number;
  status: string;
}

export interface MarketSearchResult {
  epic: string;
  symbol: string;
  name: string;
  kind: string;
  market_status?: string;
  currency?: string;
  bid?: number;
  offer?: number;
  change_pct?: number;
  high?: number;
  low?: number;
}

export interface LiveMeta {
  connected: boolean;
  source: string;
  last_update: number;
}

export interface LiveSnapshot {
  type: "snapshot";
  epic: string;
  detail: InstrumentDetail;
  live?: LiveMeta;
}

export interface LiveUpdate {
  type: "update";
  epic: string;
  last_price: number | null;
  change_pct: number | null;
  bid: number | null;
  offer: number | null;
  candle_15m: Candle | null;
  candle_daily: Candle | null;
  flags: Flag[];
  prediction: Prediction | null;
  sentiment: number;
  last_update: number;
  source: string;
}

export interface LiveStatusMessage {
  type: "status";
  epic?: string;
  connected: boolean;
  source: string;
  message?: string;
}

export type LiveMessage =
  | LiveSnapshot
  | LiveUpdate
  | LiveStatusMessage
  | { type: "pong" };

export type LivePhase = "connecting" | "live" | "polling" | "offline";
