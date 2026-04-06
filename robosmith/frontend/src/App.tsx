import { useState, useEffect, useCallback } from "react";
import { Run, listRuns, getUsername, setUsername } from "./api";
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
          <button className="btn-primary" onClick={() => setShowTrigger(true)}>+ New Run</button>
        </div>
      </header>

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
              <p>Select a run to view details, or click <strong>+ New Run</strong> to start an experiment.</p>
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
