import { useState } from "react";
import { Run, deleteRun } from "../api";

interface Props {
  runs: Run[];
  selectedId: string | null;
  onSelect: (id: string) => void;
  onCompare: (a: string, b: string) => void;
  onDelete: () => void;
}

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

export default function RunTable({ runs, selectedId, onSelect, onCompare, onDelete }: Props) {
  const [checked, setChecked] = useState<Set<string>>(new Set());
  const [sortKey, setSortKey] = useState<"created_at" | "total_score">("created_at");
  const [sortDir, setSortDir] = useState<1 | -1>(-1);

  const toggle = (id: string) => {
    setChecked(prev => {
      const next = new Set(prev);
      next.has(id) ? next.delete(id) : next.add(id);
      return next;
    });
  };

  const sorted = [...runs].sort((a, b) => {
    const av = sortKey === "total_score" ? (a.total_score ?? -999) : a.created_at;
    const bv = sortKey === "total_score" ? (b.total_score ?? -999) : b.created_at;
    return av < bv ? sortDir : -sortDir;
  });

  const handleSort = (key: typeof sortKey) => {
    if (key === sortKey) setSortDir(d => (d === 1 ? -1 : 1));
    else { setSortKey(key); setSortDir(-1); }
  };

  const checkedArr = [...checked];

  return (
    <div style={{ padding: "16px" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
        <span style={{ fontWeight: 600, color: "#94a3b8" }}>
          {runs.length} run{runs.length !== 1 ? "s" : ""}
        </span>
        {checkedArr.length === 2 && (
          <button className="btn-primary btn-sm" onClick={() => onCompare(checkedArr[0], checkedArr[1])}>
            Compare selected
          </button>
        )}
      </div>

      <table style={{ width: "100%", borderCollapse: "collapse" }}>
        <thead>
          <tr style={{ borderBottom: "1px solid #1e2130", color: "#64748b", fontSize: 12 }}>
            <th style={{ width: 24, padding: "6px 4px" }} />
            <th style={{ textAlign: "left", padding: "6px 8px" }}>Status</th>
            <th style={{ textAlign: "right", padding: "6px 8px", cursor: "pointer" }}
                onClick={() => handleSort("total_score")}>
              Score {sortKey === "total_score" ? (sortDir === -1 ? "↓" : "↑") : ""}
            </th>
            <th style={{ textAlign: "left", padding: "6px 8px" }}>Policy</th>
            <th style={{ textAlign: "left", padding: "6px 8px" }}>Version</th>
            <th style={{ textAlign: "left", padding: "6px 8px" }}>By</th>
            <th style={{ textAlign: "left", padding: "6px 8px", cursor: "pointer" }}
                onClick={() => handleSort("created_at")}>
              Time {sortKey === "created_at" ? (sortDir === -1 ? "↓" : "↑") : ""}
            </th>
            <th style={{ textAlign: "left", padding: "6px 8px" }}>Note</th>
            <th style={{ width: 32, padding: "6px 4px" }} />
          </tr>
        </thead>
        <tbody>
          {sorted.map(run => (
            <tr
              key={run.id}
              onClick={() => onSelect(run.id)}
              style={{
                borderBottom: "1px solid #1a1d27",
                cursor: "pointer",
                background: selectedId === run.id ? "#1a1d27" : "transparent",
              }}
            >
              <td style={{ padding: "8px 4px" }} onClick={e => { e.stopPropagation(); toggle(run.id); }}>
                <input type="checkbox" checked={checked.has(run.id)} readOnly
                       style={{ width: 14, height: 14, accentColor: "#6366f1" }} />
              </td>
              <td style={{ padding: "8px" }}>{statusBadge(run.status)}</td>
              <td style={{ padding: "8px", textAlign: "right" }}>{scoreBadge(run.total_score)}</td>
              <td style={{ padding: "8px", color: "#cbd5e1", maxWidth: 160, overflow: "hidden",
                           textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                {run.policy.split(".").pop()}
              </td>
              <td style={{ padding: "8px", fontFamily: "monospace", color: "#64748b", fontSize: 12 }}>
                {shortHash(run.git_hash)}
              </td>
              <td style={{ padding: "8px", color: "#64748b" }}>{run.triggered_by}</td>
              <td style={{ padding: "8px", color: "#64748b", whiteSpace: "nowrap" }}>
                {relTime(run.created_at)}
              </td>
              <td style={{ padding: "8px", color: "#64748b", maxWidth: 120, overflow: "hidden",
                           textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                {run.note || ""}
              </td>
              <td style={{ padding: "8px 4px" }}>
                <button className="btn-danger btn-sm"
                  onClick={async e => { e.stopPropagation(); await deleteRun(run.id); onDelete(); }}>
                  ×
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      {runs.length === 0 && (
        <div style={{ textAlign: "center", color: "#475569", padding: "40px 0" }}>
          No runs yet. Click <strong>+ New Run</strong> to start.
        </div>
      )}
    </div>
  );
}
