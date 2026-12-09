import { useCallback, useEffect, useState } from "react";
import { fetchInstrument, liveUrl, toggleLive as fetchLiveToggle } from "../api";
import type {
  Candle,
  InstrumentDetail,
  LiveMessage,
  LivePhase,
  LiveUpdate,
} from "../types";

export interface LiveConnection {
  detail: InstrumentDetail | null;
  phase: LivePhase;
  source: string | null;
  lastUpdate: number | null;
  resetKey: number;
  reload: () => Promise<void>;
  toggleLive: () => Promise<void>;
}

function mergeCandle(list: Candle[], candle: Candle, maxBars: number): Candle[] {
  if (list.length === 0) return [candle];
  const last = list[list.length - 1];
  if (candle.ts === last.ts) {
    return [...list.slice(0, -1), candle];
  }
  if (candle.ts > last.ts) {
    const next = [...list, candle];
    return next.length > maxBars ? next.slice(next.length - maxBars) : next;
  }
  const index = list.findIndex((item) => item.ts === candle.ts);
  if (index < 0) return list;
  const next = [...list];
  next[index] = candle;
  return next;
}

function applyUpdate(detail: InstrumentDetail, update: LiveUpdate): InstrumentDetail {
  return {
    ...detail,
    resolution: update.resolution ?? detail.resolution,
    last_price: update.last_price ?? detail.last_price,
    change_pct: update.change_pct ?? detail.change_pct,
    sentiment: update.sentiment ?? detail.sentiment,
    flags: update.flags ?? detail.flags,
    prediction: update.prediction ?? detail.prediction,
    candles_15m: update.candle_15m
      ? mergeCandle(detail.candles_15m, update.candle_15m, 260)
      : detail.candles_15m,
    candles_daily: update.candle_daily
      ? mergeCandle(detail.candles_daily, update.candle_daily, 160)
      : detail.candles_daily,
  };
}

export function useLiveDetail(
  epic: string | null,
  resolution: string | null = null,
): LiveConnection {
  const [detail, setDetail] = useState<InstrumentDetail | null>(null);
  const [phase, setPhase] = useState<LivePhase>("offline");
  const [source, setSource] = useState<string | null>(null);
  const [lastUpdate, setLastUpdate] = useState<number | null>(null);
  const [resetKey, setResetKey] = useState(0);

  useEffect(() => {
    if (!epic) {
      setDetail(null);
      setPhase("offline");
      setSource(null);
      setLastUpdate(null);
      return;
    }

    let stopped = false;
    let ws: WebSocket | null = null;
    let reconnectTimer: number | null = null;
    let pollTimer: number | null = null;
    let heartbeatTimer: number | null = null;
    let retries = 0;
    let gotSnapshot = false;
    let hasData = false;

    setDetail(null);
    setPhase("connecting");
    setSource(null);
    setLastUpdate(null);

    const stopPolling = () => {
      if (pollTimer !== null) {
        window.clearInterval(pollTimer);
        pollTimer = null;
      }
    };

    const startPolling = () => {
      if (stopped || pollTimer !== null) return;
      setPhase("polling");
      const tick = async () => {
        try {
          const data = await fetchInstrument(epic, 8, resolution ?? undefined);
          if (stopped) return;
          gotSnapshot = true;
          setDetail(data);
          setPhase("polling");
          setLastUpdate(Math.floor(Date.now() / 1000));
          if (!hasData) {
            hasData = true;
            setResetKey((value) => value + 1);
          }
        } catch {
          // keep the last snapshot while the backend is unavailable
        }
      };
      void tick();
      pollTimer = window.setInterval(tick, 5_000);
    };


    const stopHeartbeat = () => {
      if (heartbeatTimer !== null) {
        window.clearInterval(heartbeatTimer);
        heartbeatTimer = null;
      }
    };

    const send = (payload: unknown) => {
      if (ws?.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify(payload));
      }
    };

    const scheduleReconnect = () => {
      if (stopped) return;
      retries += 1;
      if (retries >= 2) startPolling();
      const delay =
        Math.min(30_000, 1_000 * 2 ** Math.min(retries, 5)) + Math.random() * 500;
      reconnectTimer = window.setTimeout(connect, delay);
    };

    const connect = () => {
      if (stopped) return;
      setPhase((current) => (current === "live" ? current : "connecting"));
      try {
        ws = new WebSocket(liveUrl());
      } catch {
        startPolling();
        scheduleReconnect();
        return;
      }

      ws.onopen = () => {
        retries = 0;
        send({ type: "subscribe", epic, resolution });
        stopHeartbeat();
        heartbeatTimer = window.setInterval(
          () => send({ type: "ping" }),
          15_000,
        );
      };

      ws.onmessage = (event) => {
        let message: LiveMessage;
        try {
          message = JSON.parse(event.data) as LiveMessage;
        } catch {
          return;
        }

        if (message.type === "snapshot") {
          if (message.epic !== epic) return;
          gotSnapshot = true;
          hasData = true;
          setDetail(message.detail);
          setPhase(message.live?.source === "poll" ? "polling" : "live");
          setSource(message.live?.source ?? "stream");
          setLastUpdate(
            message.live?.last_update ?? Math.floor(Date.now() / 1000),
          );
          setResetKey((value) => value + 1);
          stopPolling();
          return;
        }

        if (message.type === "update") {
          if (message.epic !== epic) return;
          gotSnapshot = true;
          setDetail((current) => (current ? applyUpdate(current, message) : current));
          setPhase(message.source === "poll" ? "polling" : "live");
          setSource(message.source);
          setLastUpdate(message.last_update);
          if (message.source !== "poll") stopPolling();
          return;
        }

        if (message.type === "status") {
          if (message.epic && message.epic !== epic) return;
          setSource(message.source ?? null);
          if (message.connected) {
            setPhase(message.source === "poll" ? "polling" : "live");
            stopPolling();
          } else {
            setPhase((current) => (current === "live" ? "connecting" : current));
            if (ws?.readyState !== WebSocket.OPEN) startPolling();
          }
        }
      };

      ws.onerror = () => {
        // onclose handles retries and fallback
      };

      ws.onclose = () => {
        stopHeartbeat();
        if (stopped) return;
        setPhase((current) => (current === "live" ? "connecting" : current));
        scheduleReconnect();
      };
    };

    // Refresco lento: evalúa aciertos de predicción de vela (el WS no trae stats).
    const refreshTimer = window.setInterval(async () => {
      if (stopped) return;
      try {
        const data = await fetchInstrument(epic, 8, resolution ?? undefined);
        if (stopped) return;
        setDetail((current) =>
          current
            ? {
                ...current,
                prediction: data.prediction ?? current.prediction,
                candle_prediction: data.candle_prediction ?? current.candle_prediction,
                candle_prediction_stats: data.candle_prediction_stats ?? current.candle_prediction_stats,
              }
            : data,
        );
      } catch {
        // ignore
      }
    }, 20_000);

    fetchInstrument(epic, 8, resolution ?? undefined)
      .then((data) => {
        if (stopped || gotSnapshot) return;
        hasData = true;
        setDetail(data);
        setLastUpdate(Math.floor(Date.now() / 1000));
        setResetKey((value) => value + 1);
      })
      .catch(() => undefined);

    connect();

    return () => {
      stopped = true;
      stopPolling();
      stopHeartbeat();
      window.clearInterval(refreshTimer);
      if (reconnectTimer !== null) window.clearTimeout(reconnectTimer);
      ws?.close();
      ws = null;
    };
  }, [epic, resolution]);

  const reload = useCallback(async () => {
    if (!epic) return;
    try {
      const data = await fetchInstrument(epic, 8, resolution ?? undefined);
      setDetail(data);
      setLastUpdate(Math.floor(Date.now() / 1000));
      setResetKey((value) => value + 1);
    } catch {
      // keep the live state if the REST request fails
    }
  }, [epic, resolution]);

    const toggleLive = useCallback(async () => {
    if (!epic) return;
    try {
      const result = await fetchLiveToggle();
      setPhase(result.enabled ? "live" : "offline");
      setSource(result.source);
    } catch {
      // keep existing state if toggle fails
    }
  }, [epic]);

  return { detail, phase, source, lastUpdate, resetKey, reload, toggleLive };
}
