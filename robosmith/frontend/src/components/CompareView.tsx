import { useState, useEffect } from "react";
import { compareRuns, CompareResponse } from "../api";

interface Props {
  runIdA: string;
  runIdB: string;
  onClose: () => void;
}

export default function CompareView({ runIdA, runIdB, onClose }: Props) {
  const [data, setData] = useState<CompareResponse | null>(null);

  useEffect(() => {
    compareRuns(runIdA, runIdB).then(setData);
  }, [runIdA, runIdB]);

  if (!data) return <div style={{ color: "#64748b" }}>Loading comparison…</div>;

  const { run_a, run_b, params_diff, score_delta, git_diff, metrics_a, metrics_b } = data;

  const delta = score_delta !== null
    ? (score_delta >= 0 ? `▲ +${score_delta.toFixed(1)}` : `▼ ${score_delta.toFixed(1)}`)
    : null;

  const deltaColor = score_delta !== null
    ? (score_delta > 0 ? "#22c55e" : score_delta < 0 ? "#ef4444" : "#94a3b8")
    : "#94a3b8";

  const allTrials = new Set([...Object.keys(metrics_a), ...Object.keys(metrics_b)]);

  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 20 }}>
        <span style={{ fontWeight: 600, fontSize: 16 }}>Compare Runs</span>
        <button className="btn-secondary btn-sm" onClick={onClose}>✕</button>
      </div>

      {/* Header row */}
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12, marginBottom: 20 }}>
        {[run_a, run_b].map((run, i) => (
          <div key={i} style={{ background: "#1a1d27", borderRadius: 8, padding: 12 }}>
            <div style={{ fontWeight: 500, marginBottom: 4 }}>{run.policy.split(".").pop()}</div>
            <div style={{ fontSize: 11, color: "#64748b" }}>
              {run.git_hash?.slice(0, 7)} · {run.triggered_by}
            </div>
            <div style={{ fontSize: 24, fontWeight: 700, color: "#6366f1", marginTop: 8 }}>
              {run.total_score !== null ? run.total_score.toFixed(1) : "—"}
            </div>
          </div>
        ))}
      </div>

      {/* Score delta */}
      {delta && (
        <div style={{ textAlign: "center", fontSize: 18, fontWeight: 700, color: deltaColor, marginBottom: 20 }}>
          {delta} from A to B
        </div>
      )}

      {/* Git diff */}
      {git_diff && (
        <div style={{ background: "#1a1d27", borderRadius: 8, padding: 12, marginBottom: 16, fontSize: 12, color: "#64748b" }}>
          Git diff: <code style={{ color: "#94a3b8" }}>{git_diff}</code>
        </div>
      )}

      {/* Params diff */}
      {Object.keys(params_diff).length > 0 ? (
        <div style={{ marginBottom: 20 }}>
          <div style={{ fontSize: 12, color: "#64748b", marginBottom: 8 }}>Changed Parameters</div>
          <table style={{ width: "100%", borderCollapse: "collapse" }}>
            <thead>
              <tr style={{ color: "#64748b", fontSize: 12 }}>
                <th style={{ textAlign: "left", padding: "4px 8px" }}>Key</th>
                <th style={{ textAlign: "left", padding: "4px 8px" }}>Run A</th>
                <th style={{ textAlign: "left", padding: "4px 8px" }}>Run B</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(params_diff).map(([key, [va, vb]]) => (
                <tr key={key} style={{ borderTop: "1px solid #1e2130" }}>
                  <td style={{ padding: "6px 8px", fontFamily: "monospace", color: "#94a3b8" }}>{key}</td>
                  <td style={{ padding: "6px 8px", fontFamily: "monospace", color: "#7dd3fc" }}>{va ?? "—"}</td>
                  <td style={{ padding: "6px 8px", fontFamily: "monospace", color: "#86efac" }}>{vb ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div style={{ color: "#475569", fontSize: 12, marginBottom: 16 }}>No parameter differences.</div>
      )}

      {/* Score breakdown comparison */}
      {allTrials.size > 0 && (
        <div>
          <div style={{ fontSize: 12, color: "#64748b", marginBottom: 8 }}>Score Breakdown</div>
          {[...allTrials].map(trial => (
            <div key={trial} style={{ background: "#1a1d27", borderRadius: 8, padding: 12, marginBottom: 8 }}>
              <div style={{ fontWeight: 500, color: "#6366f1", marginBottom: 10 }}>{trial}</div>
              <div style={{ display: "grid", gridTemplateColumns: "120px 1fr 1fr", gap: 8, fontSize: 12 }}>
                <div style={{ color: "#64748b" }} />
                <div style={{ color: "#7dd3fc", fontWeight: 500 }}>Run A</div>
                <div style={{ color: "#86efac", fontWeight: 500 }}>Run B</div>
                {(["tier_1", "tier_2", "tier_3"] as const).map(tier => {
                  const a = metrics_a[trial]?.[tier];
                  const b = metrics_b[trial]?.[tier];
                  return (
                    <>
                      <div key={`${tier}-label`} style={{ color: "#94a3b8" }}>{tier}</div>
                      <div key={`${tier}-a`} style={{ fontFamily: "monospace", color: "#7dd3fc" }}>
                        {a?.score !== null && a?.score !== undefined ? a.score.toFixed(2) : "—"}
                      </div>
                      <div key={`${tier}-b`} style={{ fontFamily: "monospace", color: "#86efac" }}>
                        {b?.score !== null && b?.score !== undefined ? b.score.toFixed(2) : "—"}
                      </div>
                    </>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
