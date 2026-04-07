import json
from fastapi import APIRouter, HTTPException
from db import get_conn
from models import RunSummary, RunDetail, TierMetric, TrialMetrics, TierSummary, TrialSummary

router = APIRouter(prefix="/api/runs", tags=["runs"])

SEVERITY_ORDER = {"failed": 3, "warning": 2, "success": 1, "missing": 0}
TRIAL_ORDER = ("trial_1", "trial_2", "trial_3")
TIER_ORDER = ("tier_1", "tier_2", "tier_3")


def _severity_from_metric(score, message: str | None) -> str:
    normalized = (message or "").strip().lower()
    if score is None and not normalized:
        return "missing"
    if any(token in normalized for token in ("fail", "failed", "error", "rejected", "invalid", "timeout")):
        return "failed"
    if any(token in normalized for token in ("partial", "warning", "degrad", "detected")):
        return "warning"
    if any(token in normalized for token in ("succeed", "successful", "validation succeeded", "scoring succeeded")):
        return "success"
    if score is None:
        return "missing"
    if score <= 0:
        return "failed"
    return "warning"


def _build_failure_hotspot(run_summary: dict[str, TrialSummary], verdict: str) -> str | None:
    if verdict == "missing":
        return None
    if verdict == "success":
        return "All trial tiers succeeded"

    worst_trial = None
    worst_tier = None
    worst_summary = None
    worst_rank = -1
    worst_score = float("inf")

    for trial in TRIAL_ORDER:
        trial_summary = run_summary.get(trial)
        if not trial_summary:
            continue
        for tier in TIER_ORDER:
            tier_summary = getattr(trial_summary, tier)
            if not tier_summary:
                continue
            rank = SEVERITY_ORDER[tier_summary.severity]
            score = tier_summary.score if tier_summary.score is not None else float("inf")
            if rank > worst_rank or (rank == worst_rank and score < worst_score):
                worst_trial = trial
                worst_tier = tier
                worst_summary = tier_summary
                worst_rank = rank
                worst_score = score

    if not worst_summary or not worst_trial or not worst_tier:
        return None

    if worst_summary.message:
        return f"{worst_summary.message} ({worst_trial}/{worst_tier})"
    if worst_summary.severity == "warning":
        return f"Needs attention in {worst_trial}/{worst_tier}"
    return f"Fails at {worst_trial}/{worst_tier}"


def _summaries_by_run(conn, run_ids: list[str]) -> dict[str, tuple[dict[str, TrialSummary], str, str | None]]:
    if not run_ids:
        return {}

    placeholders = ",".join("?" for _ in run_ids)
    rows = conn.execute(
        f"""SELECT run_id, trial, tier, score, message
            FROM run_metrics
            WHERE run_id IN ({placeholders})
            ORDER BY trial, tier""",
        run_ids,
    ).fetchall()

    per_run: dict[str, dict[str, TrialSummary]] = {}
    verdicts: dict[str, str] = {run_id: "missing" for run_id in run_ids}

    for row in rows:
        run_summary = per_run.setdefault(row["run_id"], {})
        trial_summary = run_summary.setdefault(row["trial"], TrialSummary())
        tier_summary = TierSummary(
            score=row["score"],
            message=row["message"],
            severity=_severity_from_metric(row["score"], row["message"]),
        )
        setattr(trial_summary, row["tier"], tier_summary)

        current_verdict = verdicts[row["run_id"]]
        if SEVERITY_ORDER[tier_summary.severity] > SEVERITY_ORDER[current_verdict]:
            verdicts[row["run_id"]] = tier_summary.severity

    result: dict[str, tuple[dict[str, TrialSummary], str, str | None]] = {}
    for run_id in run_ids:
        run_summary = per_run.get(run_id, {})
        verdict = verdicts[run_id]
        hotspot = _build_failure_hotspot(run_summary, verdict)
        result[run_id] = (run_summary, verdict, hotspot)
    return result


def _row_to_summary(
    row,
    params: dict,
    metrics_summary: dict[str, TrialSummary] | None = None,
    summary_verdict: str = "missing",
    failure_hotspot: str | None = None,
) -> RunSummary:
    return RunSummary(
        id=row["id"],
        created_at=row["created_at"],
        triggered_by=row["triggered_by"],
        status=row["status"],
        policy=row["policy"],
        git_hash=row["git_hash"],
        git_branch=row["git_branch"],
        note=row["note"],
        total_score=row["total_score"],
        params=params,
        metrics_summary=metrics_summary or {},
        failure_hotspot=failure_hotspot,
        summary_verdict=summary_verdict,
    )


def _get_params(conn, run_id: str) -> dict:
    rows = conn.execute(
        "SELECT key, value FROM run_params WHERE run_id=?", (run_id,)
    ).fetchall()
    return {r["key"]: r["value"] for r in rows}


def _params_by_run(conn, run_ids: list[str]) -> dict[str, dict[str, str]]:
    if not run_ids:
        return {}

    placeholders = ",".join("?" for _ in run_ids)
    rows = conn.execute(
        f"""SELECT run_id, key, value
            FROM run_params
            WHERE run_id IN ({placeholders})""",
        run_ids,
    ).fetchall()
    params: dict[str, dict[str, str]] = {run_id: {} for run_id in run_ids}
    for row in rows:
        params[row["run_id"]][row["key"]] = row["value"]
    return params


def _get_metrics(conn, run_id: str) -> dict[str, TrialMetrics]:
    rows = conn.execute(
        "SELECT trial, tier, score, message, categories FROM run_metrics WHERE run_id=?",
        (run_id,),
    ).fetchall()
    by_trial: dict[str, dict] = {}
    for r in rows:
        t = by_trial.setdefault(r["trial"], {})
        t[r["tier"]] = TierMetric(
            score=r["score"],
            message=r["message"],
            categories=json.loads(r["categories"]) if r["categories"] else None,
        )
    return {
        trial: TrialMetrics(
            tier_1=tiers.get("tier_1"),
            tier_2=tiers.get("tier_2"),
            tier_3=tiers.get("tier_3"),
        )
        for trial, tiers in by_trial.items()
    }


@router.get("", response_model=list[RunSummary])
def list_runs():
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM runs ORDER BY created_at DESC"
        ).fetchall()
        run_ids = [row["id"] for row in rows]
        params_by_run = _params_by_run(conn, run_ids)
        summaries = _summaries_by_run(conn, run_ids)
        result = []
        for row in rows:
            metrics_summary, summary_verdict, failure_hotspot = summaries.get(
                row["id"], ({}, "missing", None)
            )
            result.append(
                _row_to_summary(
                    row,
                    params_by_run.get(row["id"], {}),
                    metrics_summary=metrics_summary,
                    summary_verdict=summary_verdict,
                    failure_hotspot=failure_hotspot,
                )
            )
        return result


@router.get("/{run_id}", response_model=RunDetail)
def get_run(run_id: str):
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Run not found")
        params = _get_params(conn, run_id)
        metrics = _get_metrics(conn, run_id)
        metrics_summary, summary_verdict, failure_hotspot = _summaries_by_run(conn, [run_id]).get(
            run_id, ({}, "missing", None)
        )
        return RunDetail(
            run=_row_to_summary(
                row,
                params,
                metrics_summary=metrics_summary,
                summary_verdict=summary_verdict,
                failure_hotspot=failure_hotspot,
            ),
            metrics=metrics,
            engine_cmd=row["engine_cmd"],
            policy_cmd=row["policy_cmd"],
        )


@router.delete("/{run_id}")
def delete_run(run_id: str):
    with get_conn() as conn:
        conn.execute("DELETE FROM runs WHERE id=?", (run_id,))
    return {"ok": True}
