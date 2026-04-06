import { useState } from "react";
import { triggerRun } from "../api";

interface Props {
  username: string;
  onTriggered: (runId: string) => void;
  onClose: () => void;
}

export default function TriggerForm({ username, onTriggered, onClose }: Props) {
  const [policy, setPolicy] = useState("aic_example_policies.ros.WaveArm");
  const [params, setParams] = useState<{ key: string; value: string }[]>([]);
  const [note, setNote] = useState("");
  const [loading, setLoading] = useState(false);

  const addParam = () => setParams(p => [...p, { key: "", value: "" }]);
  const removeParam = (i: number) => setParams(p => p.filter((_, j) => j !== i));
  const updateParam = (i: number, field: "key" | "value", val: string) =>
    setParams(p => p.map((row, j) => j === i ? { ...row, [field]: val } : row));

  const handleSubmit = async () => {
    setLoading(true);
    const paramsObj: Record<string, string> = {};
    for (const { key, value } of params) {
      if (key.trim()) paramsObj[key.trim()] = value;
    }
    const result = await triggerRun({
      policy,
      params: paramsObj,
      note: note || undefined,
      triggered_by: username,
    });
    setLoading(false);
    onTriggered(result.run_id);
  };

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" onClick={e => e.stopPropagation()}>
        <div className="modal-header">
          <span className="modal-title">New Eval Run</span>
          <button className="modal-close" onClick={onClose}>×</button>
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          <div>
            <label style={{ display: "block", marginBottom: 6, color: "#94a3b8", fontSize: 12 }}>
              Policy
            </label>
            <input
              value={policy}
              onChange={e => setPolicy(e.target.value)}
              placeholder="aic_example_policies.ros.WaveArm"
            />
          </div>

          <div>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 6 }}>
              <label style={{ color: "#94a3b8", fontSize: 12 }}>ROS Parameters</label>
              <button className="btn-secondary btn-sm" onClick={addParam}>+ Add param</button>
            </div>
            {params.map((row, i) => (
              <div key={i} style={{ display: "flex", gap: 6, marginBottom: 6 }}>
                <input
                  style={{ flex: 1 }}
                  placeholder="key"
                  value={row.key}
                  onChange={e => updateParam(i, "key", e.target.value)}
                />
                <input
                  style={{ flex: 1 }}
                  placeholder="value"
                  value={row.value}
                  onChange={e => updateParam(i, "value", e.target.value)}
                />
                <button className="btn-danger btn-sm" onClick={() => removeParam(i)}>×</button>
              </div>
            ))}
            {params.length === 0 && (
              <p style={{ color: "#475569", fontSize: 12 }}>No extra params — add any ROS params to pass to the policy node.</p>
            )}
          </div>

          <div>
            <label style={{ display: "block", marginBottom: 6, color: "#94a3b8", fontSize: 12 }}>
              Note (optional)
            </label>
            <input
              value={note}
              onChange={e => setNote(e.target.value)}
              placeholder="e.g. trying lower wave amplitude"
            />
          </div>

          <div style={{ display: "flex", gap: 8, justifyContent: "flex-end" }}>
            <button className="btn-secondary" onClick={onClose}>Cancel</button>
            <button className="btn-primary" onClick={handleSubmit} disabled={loading || !policy.trim()}>
              {loading ? "Starting…" : "▶ Run"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
