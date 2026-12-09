import { useEffect, useState } from "react";
import { fetchDecisions, fetchTradingStatus } from "../api";
import { fmtTime, resolutionLabel } from "../format";
import type { Decision, TradingStatus } from "../types";

export function PruebaPage() {
  const [decisions, setDecisions] = useState<Decision[]>([]);
  const [status, setStatus] = useState<TradingStatus | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const load = async () => {
      try {
        const [d, s] = await Promise.all([fetchDecisions(), fetchTradingStatus()]);
        setDecisions(d);
        setStatus(s);
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
      }
    };
    load();
    const id = setInterval(load, 5000);
    return () => clearInterval(id);
  }, []);

  return (
    <div style={{ padding: "20px", fontFamily: "monospace", background: "#0a0e13", color: "#e2e8f0", minHeight: "100vh" }}>
      <h1 style={{ marginBottom: "16px" }}>PRUEBA — Decisiones del bot ({decisions.length})</h1>
      <div style={{ marginBottom: "16px", padding: "12px", background: "#111822", border: "1px solid #202936", borderRadius: "8px" }}>
        <strong>Status:</strong> {status?.enabled ? "ENABLED" : "DISABLED"} |{" "}
        Mode: {status?.mode} |{" "}
        Supervisor: {status?.supervisor?.connected ? "CONNECTED" : "DISCONNECTED"} |{" "}
        Open trades: {status?.open_trades ?? 0}
      </div>

      {error && <div style={{ color: "red", marginBottom: "16px" }}>Error: {error}</div>}

      <div style={{ border: "2px solid #22c55e", padding: "16px", borderRadius: "8px", marginBottom: "16px" }}>
        <strong>RAW DECISIONS JSON:</strong>
        <pre style={{ whiteSpace: "pre-wrap", wordBreak: "break-word", marginTop: "8px", fontSize: "12px" }}>
          {JSON.stringify(decisions, null, 2)}
        </pre>
      </div>

      <h2 style={{ marginTop: "24px", marginBottom: "12px" }}>LISTA VISUAL</h2>

      {decisions.length === 0 ? (
        <p style={{ color: "#64748b" }}>Sin decisiones aún.</p>
      ) : (
        <ul style={{ listStyle: "none", padding: 0, margin: 0 }}>
          {decisions.map((d, i) => (
            <li
              key={i}
              style={{
                padding: "12px",
                marginBottom: "8px",
                background: "#111822",
                border: "1px solid #202936",
                borderRadius: "6px",
                fontSize: "13px",
                lineHeight: "1.5",
              }}
            >
              <div style={{ display: "flex", alignItems: "center", gap: "8px", marginBottom: "4px" }}>
                <span style={{ color: "#64748b", fontSize: "11px" }}>{fmtTime(d.at)}</span>
                <span style={{ fontWeight: 600 }}>{d.epic}</span>
                {d.resolution && (
                  <span style={{ fontSize: "10px", padding: "2px 6px", background: "#1e293b", borderRadius: "4px" }}>
                    {resolutionLabel(d.resolution)}
                  </span>
                )}
                <span
                  style={{
                    marginLeft: "auto",
                    padding: "2px 8px",
                    borderRadius: "4px",
                    fontSize: "10px",
                    fontWeight: 700,
                    background: d.action === "apertura" ? "#065f46" : "#7f1d1d",
                    color: d.action === "apertura" ? "#6ee7b7" : "#fca5a5",
                  }}
                >
                  {d.action.toUpperCase()}
                </span>
              </div>
              <div style={{ color: "#94a3b8", fontSize: "12px" }}>{d.reason}</div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}