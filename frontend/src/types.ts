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
  operable?: boolean | null;
  skip_reason?: string | null;
}

export interface CandlePrediction {
  direction: Direction;
  probability: number;
  rationale: string;
  components: Record<string, string | number | boolean | null>;
}

export interface CandlePredictionHit {
  candle_ts: number;
  direction: Direction;
  probability: number;
  actual_direction: Direction | null;
  correct: boolean | null;
}

export interface CandlePredictionStats {
  n: number;
  hits: number;
  hit_rate: number | null;
  pending: number;
  recent: CandlePredictionHit[];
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
  resolution: string;
  candle_prediction?: CandlePrediction | null;
  candle_prediction_stats?: CandlePredictionStats | null;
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
  resolution: string;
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
  resolution: string;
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

// --------------------------------------------------------------------------- #
// Trading
// --------------------------------------------------------------------------- #

export type TradeDirection = "buy" | "sell";
export type TradeMode = "paper" | "demo";
export type TradeStatus = "open" | "closed";

export interface TradeRow {
  id: number;
  epic: string;
  symbol: string;
  direction: TradeDirection;
  mode: TradeMode;
  resolution: string;
  status: TradeStatus;
  size: number;
  entry_price: number;
  stop: number;
  target: number;
  opened_at: number;
  closed_at: number | null;
  exit_price: number | null;
  exit_reason: string | null;
  pnl: number | null;
  r_multiple: number | null;
  p_win: number | null;
  deal_id: string | null;
  last_price: number | null;
  unrealized_pnl: number | null;
  stop_distance_pct: number | null;
  target_distance_pct: number | null;
}

export interface SupervisorStatus {
  connected: boolean;
  last_heartbeat_at: number | null;
  age_seconds: number | null;
  ttl_seconds: number;
  interval_seconds: number;
  next_run_at: number | null;
  required: boolean;
}

export interface TradingConfig {
  mode: TradeMode;
  interval_seconds: number;
  min_interval_seconds: number;
  max_interval_seconds: number;
  supervisor_ttl_seconds: number;
  thresholds: Record<string, number>;
  supervisor: SupervisorStatus;
}

export interface TradingAccount {
  mode: TradeMode;
  source: string;
  currency?: string;
  balance: number;
  available?: number;
  deposit?: number;
  profit_loss?: number;
  account_id?: string;
  account_name?: string;
  account_type?: string;
  status?: string;
}

export interface Decision {
  at: number;
  epic: string;
  action: string;
  reason: string;
  resolution: string | null;
}

export interface TradingStatus {
  enabled: boolean;
  mode: TradeMode;
  paused: boolean;
  config_error: string | null;
  warning: string | null;
  paper_balance: number | null;
  open_trades: number;
  closed_trades: number;
  wins: number;
  win_rate: number | null;
  total_pnl: number;
  avg_r: number | null;
  profit_factor: number | null;
  learner: Record<string, any>;
  learner_resolution: string;
  learners: Record<string, any>;
  limits: Record<string, any>;
  cycle: Record<string, any>;
  supervisor: SupervisorStatus;
  interval_seconds: number;
  thresholds: Record<string, number>;
}

export interface ResolutionOption {
  key: string;
  label: string;
  seconds: number;
}

export interface ResolutionStat {
  resolution: string;
  label: string;
  seconds: number;
  active: boolean;
  open: number;
  closed: number;
  wins: number;
  win_rate: number | null;
  avg_r: number | null;
  total_pnl: number;
  profit_factor: number | null;
  phase: string;
  samples: number;
  min_trades_to_learn: number;
  reliable: boolean;
}

export interface ResolutionConfig {
  main: string;
  trading: string[];
  daily: string;
  available: ResolutionOption[];
  stats: ResolutionStat[];
  refresh_seconds: number;
  refreshing: boolean;
  min_trades_to_learn: number;
}
