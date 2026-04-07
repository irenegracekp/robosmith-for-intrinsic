export interface Run {
  id: string;
  created_at: string;
  triggered_by: string;
  status: "pending" | "running" | "complete" | "failed";
  policy: string;
  git_hash: string | null;
  git_branch: string | null;
  note: string | null;
  total_score: number | null;
  params: Record<string, string>;
  metrics_summary: Record<string, TrialSummary>;
  failure_hotspot: string | null;
  summary_verdict: SummarySeverity;
}

export type SummarySeverity = "missing" | "success" | "warning" | "failed";

export interface TierSummary {
  score: number | null;
  message: string | null;
  severity: SummarySeverity;
}

export interface TrialSummary {
  tier_1: TierSummary | null;
  tier_2: TierSummary | null;
  tier_3: TierSummary | null;
}

export interface TierMetric {
  score: number | null;
  message: string | null;
  categories: Record<string, { score: number; message?: string }> | null;
}

export interface TrialMetrics {
  tier_1: TierMetric | null;
  tier_2: TierMetric | null;
  tier_3: TierMetric | null;
}

export interface RunDetail {
  run: Run;
  metrics: Record<string, TrialMetrics>;
  engine_cmd: string | null;
  policy_cmd: string | null;
}

export interface CompareResponse {
  run_a: Run;
  run_b: Run;
  params_diff: Record<string, [string | null, string | null]>;
  score_delta: number | null;
  git_diff: string | null;
  metrics_a: Record<string, TrialMetrics>;
  metrics_b: Record<string, TrialMetrics>;
}

export interface TriggerRequest {
  policy: string;
  params: Record<string, string>;
  note?: string;
  triggered_by: string;
}

const BASE = "/api";

export async function listRuns(): Promise<Run[]> {
  const r = await fetch(`${BASE}/runs`);
  return r.json();
}

export async function getRun(id: string): Promise<RunDetail> {
  const r = await fetch(`${BASE}/runs/${id}`);
  return r.json();
}

export async function deleteRun(id: string): Promise<void> {
  await fetch(`${BASE}/runs/${id}`, { method: "DELETE" });
}

export async function triggerRun(req: TriggerRequest): Promise<{ run_id: string }> {
  const r = await fetch(`${BASE}/trigger`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(req),
  });
  return r.json();
}

export interface Settings {
  show_gazebo: boolean;
  show_rviz: boolean;
  ground_truth: boolean;
}

export interface ControlResponse {
  ok: boolean;
  affected_run_ids: string[];
  message: string;
}

export async function getSettings(): Promise<Settings> {
  const r = await fetch(`${BASE}/settings`);
  return r.json();
}

export async function updateSettings(s: Partial<Settings>): Promise<Settings> {
  const r = await fetch(`${BASE}/settings`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(s),
  });
  return r.json();
}

export async function stopRuns(): Promise<ControlResponse> {
  const r = await fetch(`${BASE}/control/stop`, { method: "POST" });
  return r.json();
}

export async function cleanupRuntime(): Promise<ControlResponse> {
  const r = await fetch(`${BASE}/control/cleanup`, { method: "POST" });
  return r.json();
}

export async function compareRuns(a: string, b: string): Promise<CompareResponse> {
  const r = await fetch(`${BASE}/compare?a=${a}&b=${b}`);
  return r.json();
}

export function getUsername(): string {
  const match = document.cookie.match(/robosmith_user=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : "";
}

export function setUsername(name: string) {
  document.cookie = `robosmith_user=${encodeURIComponent(name)}; path=/; max-age=31536000`;
}
