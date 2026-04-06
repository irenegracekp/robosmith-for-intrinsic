import json
from fastapi import APIRouter, HTTPException
from db import get_conn
from models import RunSummary, RunDetail, TierMetric, TrialMetrics

router = APIRouter(prefix="/api/runs", tags=["runs"])


def _row_to_summary(row, params: dict) -> RunSummary:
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
    )


def _get_params(conn, run_id: str) -> dict:
    rows = conn.execute(
        "SELECT key, value FROM run_params WHERE run_id=?", (run_id,)
    ).fetchall()
    return {r["key"]: r["value"] for r in rows}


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
        result = []
        for row in rows:
            params = _get_params(conn, row["id"])
            result.append(_row_to_summary(row, params))
        return result


@router.get("/{run_id}", response_model=RunDetail)
def get_run(run_id: str):
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Run not found")
        params = _get_params(conn, run_id)
        metrics = _get_metrics(conn, run_id)
        return RunDetail(
            run=_row_to_summary(row, params),
            metrics=metrics,
            engine_cmd=row["engine_cmd"],
            policy_cmd=row["policy_cmd"],
        )


@router.delete("/{run_id}")
def delete_run(run_id: str):
    with get_conn() as conn:
        conn.execute("DELETE FROM runs WHERE id=?", (run_id,))
    return {"ok": True}
