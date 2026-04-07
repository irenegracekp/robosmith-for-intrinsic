import { useEffect, useRef, useState } from "react";
import { getRun, RunDetail as RunDetailType, SummarySeverity, TierMetric, TrialSummary } from "../api";

interface Props {
  runId: string;
  onClose: () => void;
}

function severityFor(run: RunDetailType["run"], trial: string, tier: string): SummarySeverity {
  const trialSummary = run.metrics_summary?.[trial] as TrialSummary | undefined;
  const tierSummary = trialSummary?.[tier as keyof TrialSummary];
  return tierSummary?.severity ?? "missing";
}

function TierRow({
  label,
  trial,
  tierKey,
  tier,
  severity,
}: {
  label: string;
  trial: string;
  tierKey: "tier_1" | "tier_2" | "tier_3";
  tier: TierMetric | null;
  severity: SummarySeverity;
}) {
  if (!tier) return null;
  return (
    <div className="detail-tier-card">
      <div className="detail-tier-header">
        <span style={{ fontWeight: 500 }}>{label}</span>
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <span className={`verdict-pill severity-${severity}`}>{severity}</span>
          <span style={{ fontFamily: "monospace" }}>{tier.score !== null ? tier.score.toFixed(2) : "—"}</span>
        </div>
      </div>
      {tier.message && <div className="detail-tier-message">{tier.message}</div>}
      {tier.categories && (
        <div className="detail-category-list">
          {Object.entries(tier.categories).map(([name, cat]) => (
            <div key={`${trial}-${tierKey}-${name}`} className="detail-category-row">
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

  useEffect(() => {
    if (!detail || detail.run.status === "complete" || detail.run.status === "failed") return;
    const id = setInterval(() => getRun(runId).then(setDetail), 3000);
    return () => clearInterval(id);
  }, [detail, runId]);

  useEffect(() => {
    setLogs([]);
    if (esRef.current) {
      esRef.current.close();
      esRef.current = null;
    }

    const es = new EventSource(`/api/runs/${runId}/logs/stream`);
    esRef.current = es;

    es.onmessage = (e) => {
      const data = JSON.parse(e.data);
      if (data.done) {
        es.close();
        return;
      }
      setLogs((prev) => [...prev, { id: data.id, source: data.source, line: data.line }]);
      setTimeout(() => logRef.current?.scrollTo(0, logRef.current.scrollHeight), 50);
    };

    return () => {
      es.close();
      esRef.current = null;
    };
  }, [runId]);

  if (!detail) return <div style={{ color: "#64748b" }}>Loading…</div>;

  const { run, metrics, engine_cmd, policy_cmd } = detail;
  const filteredLogs = logs.filter((l) => l.source === logSource);

  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", marginBottom: 16 }}>
        <div>
          <div style={{ fontWeight: 600, fontSize: 16, marginBottom: 4 }}>{run.policy.split(".").pop()}</div>
          <div style={{ fontSize: 12, color: "#64748b" }}>
            {run.git_branch} @ {run.git_hash?.slice(0, 7)} · {run.triggered_by} ·{" "}
            {run.created_at.slice(0, 16).replace("T", " ")}
          </div>
          {run.note && <div style={{ marginTop: 6, color: "#94a3b8", fontStyle: "italic" }}>{run.note}</div>}
        </div>
        <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
          <span className={`verdict-pill severity-${run.summary_verdict}`}>{run.summary_verdict}</span>
          <span style={{ fontSize: 24, fontWeight: 700, color: run.total_score !== null ? "#6366f1" : "#475569" }}>
            {run.total_score !== null ? run.total_score.toFixed(1) : "—"}
          </span>
          <button className="btn-secondary btn-sm" onClick={onClose}>
            ✕
          </button>
        </div>
      </div>

      <div className="detail-hotspot-card">
        <div className="detail-hotspot-label">Failure hotspot</div>
        <div className="detail-hotspot-text">{run.failure_hotspot ?? "No failure hotspot recorded."}</div>
      </div>

      {Object.keys(run.params).length > 0 && (
        <div className="detail-section-card">
          <div className="detail-section-title">Parameters</div>
          {Object.entries(run.params).map(([k, v]) => (
            <div key={k} style={{ display: "flex", gap: 12, fontSize: 12 }}>
              <span style={{ color: "#94a3b8", minWidth: 120 }}>{k}</span>
              <span style={{ fontFamily: "monospace", color: "#e2e8f0" }}>{v}</span>
            </div>
          ))}
        </div>
      )}

      {Object.keys(metrics).length > 0 && (
        <div style={{ marginBottom: 16 }}>
          <div className="detail-section-title">Score Breakdown</div>
          {Object.entries(metrics).map(([trial, tiers]) => (
            <div key={trial} className="detail-section-card">
              <div className="trial-card-header" style={{ marginBottom: 10 }}>
                <span>{trial.replace("trial_", "Trial ")}</span>
              </div>
              <div className="detail-tier-grid">
                <TierRow
                  label="Tier 1 — Model validity"
                  trial={trial}
                  tierKey="tier_1"
                  tier={tiers.tier_1}
                  severity={severityFor(run, trial, "tier_1")}
                />
                <TierRow
                  label="Tier 2 — Performance metrics"
                  trial={trial}
                  tierKey="tier_2"
                  tier={tiers.tier_2}
                  severity={severityFor(run, trial, "tier_2")}
                />
                <TierRow
                  label="Tier 3 — Insertion success"
                  trial={trial}
                  tierKey="tier_3"
                  tier={tiers.tier_3}
                  severity={severityFor(run, trial, "tier_3")}
                />
              </div>
            </div>
          ))}
        </div>
      )}

      <div>
        <div style={{ display: "flex", gap: 8, marginBottom: 8 }}>
          {(["engine", "policy"] as const).map((src) => (
            <button
              key={src}
              className={logSource === src ? "btn-primary btn-sm" : "btn-secondary btn-sm"}
              onClick={() => setLogSource(src)}
            >
              {src}
            </button>
          ))}
        </div>
        <div className="log-terminal" ref={logRef}>
          {filteredLogs.length === 0 ? (
            <span style={{ color: "#475569" }}>No logs yet…</span>
          ) : (
            filteredLogs.map((l) => (
              <div key={l.id} className={`log-${l.source}`}>
                {l.line}
              </div>
            ))
          )}
        </div>
      </div>

      {(engine_cmd || policy_cmd) && (
        <div style={{ marginTop: 16, fontSize: 11, color: "#475569" }}>
          <div style={{ marginBottom: 4 }}>
            Engine: <code>{engine_cmd}</code>
          </div>
          <div>
            Policy: <code>{policy_cmd}</code>
          </div>
        </div>
      )}
    </div>
  );
}
