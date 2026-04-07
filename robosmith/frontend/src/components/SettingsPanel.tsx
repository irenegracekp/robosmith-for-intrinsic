import { useState, useEffect } from "react";
import { getSettings, updateSettings, Settings } from "../api";

interface Props {
  onClose: () => void;
}

export default function SettingsPanel({ onClose }: Props) {
  const [settings, setSettings] = useState<Settings>({
    show_gazebo: false,
    show_rviz: false,
    ground_truth: true,
  });

  useEffect(() => {
    getSettings().then(setSettings);
  }, []);

  const toggle = async (key: keyof Settings) => {
    const updated = { ...settings, [key]: !settings[key] };
    setSettings(updated);
    await updateSettings({ [key]: updated[key] });
  };

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" style={{ width: 340 }} onClick={e => e.stopPropagation()}>
        <div className="modal-header">
          <span className="modal-title">Display Settings</span>
          <button className="modal-close" onClick={onClose}>×</button>
        </div>
        <p style={{ color: "#64748b", fontSize: 12, marginBottom: 20 }}>
          These settings apply to the next run. Turning on displays requires a desktop session with $DISPLAY set.
        </p>
        {([
          {
            key: "ground_truth" as const,
            label: "Ground truth",
            desc: "Launch the environment with ground_truth:=true",
          },
          { key: "show_gazebo" as const, label: "Gazebo GUI", desc: "Opens the 3D simulation window" },
          { key: "show_rviz"   as const, label: "RViz",       desc: "Opens the robot visualizer" },
        ]).map(({ key, label, desc }) => (
          <div key={key} style={{ display: "flex", justifyContent: "space-between",
                                  alignItems: "center", padding: "12px 0",
                                  borderBottom: "1px solid #1e2130" }}>
            <div>
              <div style={{ fontWeight: 500 }}>{label}</div>
              <div style={{ fontSize: 12, color: "#64748b" }}>{desc}</div>
            </div>
            <div onClick={() => toggle(key)} style={{
              width: 44, height: 24, borderRadius: 12, cursor: "pointer",
              background: settings[key] ? "#6366f1" : "#2d3148",
              position: "relative", transition: "background 0.2s",
              flexShrink: 0,
            }}>
              <div style={{
                width: 18, height: 18, borderRadius: "50%", background: "white",
                position: "absolute", top: 3,
                left: settings[key] ? 23 : 3,
                transition: "left 0.2s",
              }} />
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
