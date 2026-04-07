from __future__ import annotations

from typing import Optional

from pydantic import BaseModel


class TriggerRequest(BaseModel):
    policy: str = "aic_example_policies.ros.WaveArm"
    params: dict[str, str] = {}
    note: Optional[str] = None
    triggered_by: str = "anonymous"


class TierSummary(BaseModel):
    score: Optional[float]
    message: Optional[str]
    severity: str = "missing"


class TrialSummary(BaseModel):
    tier_1: Optional[TierSummary] = None
    tier_2: Optional[TierSummary] = None
    tier_3: Optional[TierSummary] = None


class RunSummary(BaseModel):
    id: str
    created_at: str
    triggered_by: str
    status: str
    policy: str
    git_hash: Optional[str]
    git_branch: Optional[str]
    note: Optional[str]
    total_score: Optional[float]
    params: dict[str, str] = {}
    metrics_summary: dict[str, TrialSummary] = {}
    failure_hotspot: Optional[str] = None
    summary_verdict: str = "missing"


class TierMetric(BaseModel):
    score: Optional[float]
    message: Optional[str]
    categories: Optional[dict]


class TrialMetrics(BaseModel):
    tier_1: Optional[TierMetric]
    tier_2: Optional[TierMetric]
    tier_3: Optional[TierMetric]


class RunDetail(BaseModel):
    run: RunSummary
    metrics: dict[str, TrialMetrics]
    engine_cmd: Optional[str]
    policy_cmd: Optional[str]


class CompareResponse(BaseModel):
    run_a: RunSummary
    run_b: RunSummary
    params_diff: dict[str, list]
    score_delta: Optional[float]
    git_diff: Optional[str]
    metrics_a: dict[str, TrialMetrics]
    metrics_b: dict[str, TrialMetrics]


class ControlResponse(BaseModel):
    ok: bool = True
    affected_run_ids: list[str] = []
    message: str
