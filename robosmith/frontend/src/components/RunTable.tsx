import { useState } from "react";
import { Run, TrialSummary, TierSummary, SummarySeverity, deleteRun } from "../api";

interface Props {
  runs: Run[];
  selectedId: string | null;
  onSelect: (id: string) => void;
  onCompare: (a: string, b: string) => void;
  onDelete: () => void;
}

const TRIAL_ORDER = ["trial_1", "trial_2", "trial_3"] as const;

function scoreBadge(score: number | null) {
  if (score === null) return <span className="score-badge score-none">—</span>;
  const cls = score >= 60 ? "score-high" : score >= 20 ? "score-mid" : "score-low";
  return <span className={`score-badge ${cls}`}>{score.toFixed(1)}</span>;
}

function statusBadge(status: string) {
  return (
    <span className={`status-${status}`} style={{ display: "flex", alignItems: "center", gap: 4 }}>
      <span className="status-dot" />
      {status}
    </span>
  );
}

function shortHash(hash: string | null) {
  return hash ? hash.slice(0, 7) : "—";
}

function relTime(iso: string) {
  const diff = (Date.now() - new Date(iso).getTime()) / 1000;
  if (diff < 60) return `${Math.round(diff)}s ago`;
  if (diff < 3600) return `${Math.round(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.round(diff / 3600)}h ago`;
  return `${Math.round(diff / 86400)}d ago`;
}

function verdictTone(verdict: SummarySeverity | null | undefined) {
  switch (verdict) {
    case "success":
      return "severity-success";
    case "warning":
      return "severity-warning";
    case "failed":
      return "severity-failed";
    default:
      return "severity-missing";
  }
}

function verdictLabel(verdict: SummarySeverity | null | undefined) {
  switch (verdict) {
    case "success":
      return "Healthy";
    case "warning":
      return "Needs attention";
    case "failed":
      return "Failure detected";
    default:
      return "No score yet";
  }
}

function tierChip(label: string, tier: TierSummary | null | undefined) {
  const tone = verdictTone(tier?.severity);
  return (
    <div className={`tier-chip ${tone}`} title={tier?.message || `${label} has no message`}>
      <span className="tier-chip-label">{label}</span>
      <span className="tier-chip-score">{tier?.score !== null && tier?.score !== undefined ? tier.score.toFixed(1) : "—"}</span>
    </div>
  );
}

function trialCard(trialKey: string, trial: TrialSummary | null | undefined) {
  return (
    <div key={trialKey} className="trial-card">
      <div className="trial-card-title">{trialKey.replace("_", " ").replace("trial", "Trial")}</div>
      <div className="trial-chip-row">
        {tierChip("T1", trial?.tier_1)}
        {tierChip("T2", trial?.tier_2)}
        {tierChip("T3", trial?.tier_3)}
      </div>
    </div>
  );
}

export default function RunTable({ runs, selectedId, onSelect, onCompare, onDelete }: Props) {
  const [checked, setChecked] = useState<Set<string>>(new Set());
  const [sortKey, setSortKey] = useState<"created_at" | "total_score">("created_at");
  const [sortDir, setSortDir] = useState<1 | -1>(-1);

  const toggle = (id: string) => {
    setChecked((prev) => {
      const next = new Set(prev);
      next.has(id) ? next.delete(id) : next.add(id);
      return next;
    });
  };

  const sorted = [...runs].sort((a, b) => {
    const av = sortKey === "total_score" ? a.total_score ?? -999 : a.created_at;
    const bv = sortKey === "total_score" ? b.total_score ?? -999 : b.created_at;
    return av < bv ? sortDir : -sortDir;
  });

  const handleSort = (key: typeof sortKey) => {
    if (key === sortKey) setSortDir((d) => (d === 1 ? -1 : 1));
    else {
      setSortKey(key);
      setSortDir(-1);
    }
  };

  const checkedArr = [...checked];

  return (
    <div className="run-table-shell">
      <div className="run-table-toolbar">
        <span className="run-count">
          {runs.length} run{runs.length !== 1 ? "s" : ""}
        </span>
        <div className="run-toolbar-actions">
          <button className="btn-secondary btn-sm" onClick={() => handleSort("created_at")}>
            Time {sortKey === "created_at" ? (sortDir === -1 ? "↓" : "↑") : ""}
          </button>
          <button className="btn-secondary btn-sm" onClick={() => handleSort("total_score")}>
            Score {sortKey === "total_score" ? (sortDir === -1 ? "↓" : "↑") : ""}
          </button>
          {checkedArr.length === 2 && (
            <button className="btn-primary btn-sm" onClick={() => onCompare(checkedArr[0], checkedArr[1])}>
              Compare selected
            </button>
          )}
        </div>
      </div>

      <div className="run-list-grid">
        {sorted.map((run) => (
          <div
            key={run.id}
            className={`run-card ${selectedId === run.id ? "run-card-selected" : ""}`}
            onClick={() => onSelect(run.id)}
          >
            <div className="run-card-topline">
              <div className="run-topline-left">
                <label className="run-select" onClick={(e) => e.stopPropagation()}>
                  <input type="checkbox" checked={checked.has(run.id)} onChange={() => toggle(run.id)} />
                </label>
                {statusBadge(run.status)}
                <span className={`verdict-pill ${verdictTone(run.summary_verdict)}`}>{verdictLabel(run.summary_verdict)}</span>
              </div>
              <button
                className="btn-danger btn-sm"
                onClick={async (e) => {
                  e.stopPropagation();
                  await deleteRun(run.id);
                  onDelete();
                }}
              >
                ×
              </button>
            </div>

            <div className="run-card-main">
              <div className="run-summary-column">
                <div className="run-policy-name">{run.policy.split(".").pop()}</div>
                <div className="run-meta-line">
                  <span className="run-meta-item">{shortHash(run.git_hash)}</span>
                  <span className="run-meta-item">{run.triggered_by}</span>
                  <span className="run-meta-item">{relTime(run.created_at)}</span>
                </div>
                <div className="run-note">{run.note || "No note"}</div>
              </div>

              <div className="run-hotspot-column">
                <div className="run-total-label">Total score</div>
                <div className="run-total-score">{scoreBadge(run.total_score)}</div>
                <div className="run-hotspot-title">Failure hotspot</div>
                <div className={`run-hotspot-text ${verdictTone(run.summary_verdict)}`}>{run.failure_hotspot || "No failure hotspot recorded"}</div>
              </div>

              <div className="run-trial-grid">
                {TRIAL_ORDER.map((trialKey) => trialCard(trialKey, run.metrics_summary?.[trialKey]))}
              </div>
            </div>
          </div>
        ))}
      </div>

      {runs.length === 0 && (
        <div className="run-table-empty">No runs yet. Click <strong>▶ Start</strong> to start.</div>
      )}
    </div>
  );
}
