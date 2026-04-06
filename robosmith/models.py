from pydantic import BaseModel
from typing import Optional


class TriggerRequest(BaseModel):
    policy: str = "aic_example_policies.ros.WaveArm"
    params: dict[str, str] = {}
    note: Optional[str] = None
    triggered_by: str = "anonymous"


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
