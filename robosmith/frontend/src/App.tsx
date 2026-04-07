import { useState, useEffect, useCallback } from "react";
import { Run, listRuns, getUsername, setUsername, stopRuns, cleanupRuntime } from "./api";
import RunTable from "./components/RunTable";
import TriggerForm from "./components/TriggerForm";
import RunDetail from "./components/RunDetail";
import CompareView from "./components/CompareView";
import SettingsPanel from "./components/SettingsPanel";
import "./App.css";

export default function App() {
  const [runs, setRuns] = useState<Run[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [compareIds, setCompareIds] = useState<[string, string] | null>(null);
  const [showTrigger, setShowTrigger] = useState(false);
  const [showSettings, setShowSettings] = useState(false);
  const [username, setUsernameState] = useState(getUsername);
  const [busyAction, setBusyAction] = useState<"stop" | "cleanup" | null>(null);
  const [banner, setBanner] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    const data = await listRuns();
    setRuns(data);
  }, []);

  useEffect(() => {
    refresh();
    const id = setInterval(refresh, 3000);
    return () => clearInterval(id);
  }, [refresh]);

  useEffect(() => {
    if (!username) {
      const name = prompt("Enter your name for RoboSmith:") || "anonymous";
      setUsername(name);
      setUsernameState(name);
    }
  }, [username]);

  const handleRunTriggered = (runId: string) => {
    setShowTrigger(false);
    setSelectedId(runId);
    refresh();
  };

  const hasActiveRuns = runs.some((run) => run.status === "pending" || run.status === "running");

  const handleStop = async () => {
    setBusyAction("stop");
    try {
      const result = await stopRuns();
      setBanner(result.message);
      await refresh();
    } finally {
      setBusyAction(null);
    }
  };

  const handleCleanup = async () => {
    setBusyAction("cleanup");
    try {
      const result = await cleanupRuntime();
      setBanner(result.message);
      await refresh();
    } finally {
      setBusyAction(null);
    }
  };

  return (
    <div className="app">
      <header className="header">
        <div className="header-left">
          <span className="logo">⚙ RoboSmith</span>
          <span className="subtitle">Robot Policy Experiment Tracker</span>
        </div>
        <div className="header-right">
          <span className="username">👤 {username}</span>
          <button className="btn-secondary" onClick={() => setShowSettings(true)}>⚙ Display</button>
          <button className="btn-primary" onClick={() => setShowTrigger(true)}>▶ Start</button>
          <button className="btn-danger" onClick={handleStop} disabled={!hasActiveRuns || busyAction !== null}>
            {busyAction === "stop" ? "Stopping…" : "■ Stop"}
          </button>
          <button className="btn-warning" onClick={handleCleanup} disabled={busyAction !== null}>
            {busyAction === "cleanup" ? "Cleaning…" : "🧹 Cleanup"}
          </button>
        </div>
      </header>

      {banner && (
        <div className="banner">
          <span>{banner}</span>
          <button className="modal-close" onClick={() => setBanner(null)}>×</button>
        </div>
      )}

      <main className="main">
        <div className="left-panel">
          <RunTable
            runs={runs}
            selectedId={selectedId}
            onSelect={setSelectedId}
            onCompare={(a, b) => { setCompareIds([a, b]); setSelectedId(null); }}
            onDelete={refresh}
          />
        </div>

        <div className="right-panel">
          {compareIds ? (
            <CompareView
              runIdA={compareIds[0]}
              runIdB={compareIds[1]}
              onClose={() => setCompareIds(null)}
            />
          ) : selectedId ? (
            <RunDetail runId={selectedId} onClose={() => setSelectedId(null)} />
          ) : (
            <div className="empty-state">
              <p>Select a run to view details, or click <strong>▶ Start</strong> to start an experiment.</p>
            </div>
          )}
        </div>
      </main>

      {showSettings && <SettingsPanel onClose={() => setShowSettings(false)} />}

      {showTrigger && (
        <TriggerForm
          username={username}
          onTriggered={handleRunTriggered}
          onClose={() => setShowTrigger(false)}
        />
      )}
    </div>
  );
}
