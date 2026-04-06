import { useState, useEffect, useRef } from "react";
import { getRun, RunDetail as RunDetailType, TrialMetrics } from "../api";

interface Props {
  runId: string;
  onClose: () => void;
}

function TierRow({ label, tier }: { label: string; tier: TrialMetrics[keyof TrialMetrics] }) {
  if (!tier) return null;
  return (
    <div style={{ marginBottom: 12 }}>
      <div style={{ display: "flex", justifyContent: "space-between", color: "#94a3b8", marginBottom: 4 }}>
        <span style={{ fontWeight: 500 }}>{label}</span>
        <span style={{ fontFamily: "monospace" }}>
          {tier.score !== null ? tier.score?.toFixed(2) : "—"}
        </span>
      </div>
      {tier.message && (
        <div style={{ fontSize: 12, color: "#64748b", marginBottom: 4 }}>{tier.message}</div>
      )}
      {tier.categories && (
        <div style={{ paddingLeft: 12, borderLeft: "2px solid #1e2130" }}>
          {Object.entries(tier.categories).map(([name, cat]) => (
            <div key={name} style={{ display: "flex", justifyContent: "space-between",
                                     fontSize: 12, color: "#64748b", padding: "2px 0" }}>
              <span>{name}</span>
              <span style={{ fontFamily: "monospace" }}>
                {typeof cat.score === "number" ? cat.score.toFixed(2) : "—"}
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export default function RunDetailView({ runId, onClose }: Props) {
  const [detail, setDetail] = useState<RunDetailType | null>(null);
  const [logSource, setLogSource] = useState<"engine" | "policy">("engine");
  const [logs, setLogs] = useState<{ id: number; source: string; line: string }[]>([]);
  const logRef = useRef<HTMLDivElement>(null);
  const esRef = useRef<EventSource | null>(null);

  useEffect(() => {
    getRun(runId).then(setDetail);
  }, [runId]);

  // Poll detail for status updates
  useEffect(() => {
    if (!detail || detail.run.status === "complete" || detail.run.status === "failed") return;
    const id = setInterval(() => getRun(runId).then(setDetail), 3000);
    return () => clearInterval(id);
  }, [detail, runId]);

  // SSE log stream
  useEffect(() => {
    setLogs([]);
    if (esRef.current) { esRef.current.close(); esRef.current = null; }

    const es = new EventSource(`/api/runs/${runId}/logs/stream`);
    esRef.current = es;

    es.onmessage = (e) => {
      const data = JSON.parse(e.data);
      if (data.done) { es.close(); return; }
      setLogs(prev => [...prev, { id: data.id, source: data.source, line: data.line }]);
      setTimeout(() => logRef.current?.scrollTo(0, logRef.current.scrollHeight), 50);
    };

    return () => { es.close(); esRef.current = null; };
  }, [runId]);

  if (!detail) return <div style={{ color: "#64748b" }}>Loading…</div>;

  const { run, metrics, engine_cmd, policy_cmd } = detail;

  const filteredLogs = logs.filter(l => l.source === logSource);

  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", marginBottom: 16 }}>
        <div>
          <div style={{ fontWeight: 600, fontSize: 16, marginBottom: 4 }}>
            {run.policy.split(".").pop()}
          </div>
          <div style={{ fontSize: 12, color: "#64748b" }}>
            {run.git_branch} @ {run.git_hash?.slice(0, 7)} · {run.triggered_by} · {run.created_at.slice(0, 16).replace("T", " ")}
          </div>
          {run.note && <div style={{ marginTop: 6, color: "#94a3b8", fontStyle: "italic" }}>{run.note}</div>}
        </div>
        <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
          <span style={{ fontSize: 24, fontWeight: 700, color: run.total_score !== null ? "#6366f1" : "#475569" }}>
            {run.total_score !== null ? run.total_score.toFixed(1) : "—"}
          </span>
          <button className="btn-secondary btn-sm" onClick={onClose}>✕</button>
        </div>
      </div>

      {/* Params */}
      {Object.keys(run.params).length > 0 && (
        <div style={{ marginBottom: 16, background: "#1a1d27", borderRadius: 8, padding: 12 }}>
          <div style={{ fontSize: 12, color: "#64748b", marginBottom: 8 }}>Parameters</div>
          {Object.entries(run.params).map(([k, v]) => (
            <div key={k} style={{ display: "flex", gap: 12, fontSize: 12 }}>
              <span style={{ color: "#94a3b8", minWidth: 120 }}>{k}</span>
              <span style={{ fontFamily: "monospace", color: "#e2e8f0" }}>{v}</span>
            </div>
          ))}
        </div>
      )}

      {/* Score breakdown */}
      {Object.keys(metrics).length > 0 && (
        <div style={{ marginBottom: 16 }}>
          <div style={{ fontSize: 12, color: "#64748b", marginBottom: 8 }}>Score Breakdown</div>
          {Object.entries(metrics).map(([trial, tiers]) => (
            <div key={trial} style={{ background: "#1a1d27", borderRadius: 8, padding: 12, marginBottom: 8 }}>
              <div style={{ fontWeight: 500, marginBottom: 10, color: "#6366f1" }}>{trial}</div>
              <TierRow label="Tier 1 — Model validity" tier={tiers.tier_1} />
              <TierRow label="Tier 2 — Performance metrics" tier={tiers.tier_2} />
              <TierRow label="Tier 3 — Insertion success" tier={tiers.tier_3} />
            </div>
          ))}
        </div>
      )}

      {/* Logs */}
      <div>
        <div style={{ display: "flex", gap: 8, marginBottom: 8 }}>
          {(["engine", "policy"] as const).map(src => (
            <button key={src}
              className={logSource === src ? "btn-primary btn-sm" : "btn-secondary btn-sm"}
              onClick={() => setLogSource(src)}>
              {src}
            </button>
          ))}
        </div>
        <div className="log-terminal" ref={logRef}>
          {filteredLogs.length === 0
            ? <span style={{ color: "#475569" }}>No logs yet…</span>
            : filteredLogs.map(l => (
              <div key={l.id} className={`log-${l.source}`}>{l.line}</div>
            ))
          }
        </div>
      </div>

      {/* Commands */}
      {(engine_cmd || policy_cmd) && (
        <div style={{ marginTop: 16, fontSize: 11, color: "#475569" }}>
          <div style={{ marginBottom: 4 }}>Engine: <code>{engine_cmd}</code></div>
          <div>Policy: <code>{policy_cmd}</code></div>
        </div>
      )}
    </div>
  );
}
