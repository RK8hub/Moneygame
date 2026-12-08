export function fmtPrice(value: number | null): string {
  if (value == null) return "—";
  return value.toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

export function fmtPct(value: number | null): string {
  if (value == null) return "—";
  return `${value >= 0 ? "+" : ""}${value.toFixed(2)}%`;
}

export function fmtProb(value: number): string {
  return `${Math.round(value * 100)}%`;
}

export function fmtTime(ts: number): string {
  return new Date(ts * 1000).toLocaleString("es-ES", {
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function fmtDate(ts: number): string {
  return new Date(ts * 1000).toLocaleDateString("es-ES", {
    month: "short",
    day: "2-digit",
  });
}

export function sentimentLabel(value: number): string {
  if (value > 0.2) return "positivo";
  if (value < -0.2) return "negativo";
  return "neutral";
}

export function fmtMoney(value: number | null, currency: string): string {
  if (value == null) return "—";
  try {
    return new Intl.NumberFormat("en-US", {
      style: "currency",
      currency,
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(value);
  } catch {
    return `${value.toLocaleString("en-US", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    })} ${currency}`;
  }
}

export function resolutionLabel(key: string): string {
  const labels: Record<string, string> = {
    MINUTE: "1m",
    MINUTE_5: "5m",
    MINUTE_15: "15m",
    MINUTE_30: "30m",
    HOUR: "1h",
    HOUR_4: "4h",
    DAY: "1d",
  };
  return labels[key] ?? key;
}
