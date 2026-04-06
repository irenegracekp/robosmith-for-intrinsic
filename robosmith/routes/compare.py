from fastapi import APIRouter, HTTPException
from models import CompareResponse
from routes.runs import _row_to_summary, _get_params, _get_metrics
from db import get_conn

router = APIRouter(prefix="/api", tags=["compare"])


@router.get("/compare", response_model=CompareResponse)
def compare_runs(a: str, b: str):
    with get_conn() as conn:
        row_a = conn.execute("SELECT * FROM runs WHERE id=?", (a,)).fetchone()
        row_b = conn.execute("SELECT * FROM runs WHERE id=?", (b,)).fetchone()
        if not row_a or not row_b:
            raise HTTPException(status_code=404, detail="One or both runs not found")

        params_a = _get_params(conn, a)
        params_b = _get_params(conn, b)
        metrics_a = _get_metrics(conn, a)
        metrics_b = _get_metrics(conn, b)

    # Diff params — only keys that differ
    all_keys = set(params_a) | set(params_b)
    params_diff = {
        k: [params_a.get(k), params_b.get(k)]
        for k in all_keys
        if params_a.get(k) != params_b.get(k)
    }

    score_a = row_a["total_score"]
    score_b = row_b["total_score"]
    score_delta = None
    if score_a is not None and score_b is not None:
        score_delta = score_b - score_a

    git_diff = None
    if row_a["git_hash"] and row_b["git_hash"] and row_a["git_hash"] != row_b["git_hash"]:
        git_diff = f"{row_a['git_hash']}...{row_b['git_hash']}"

    return CompareResponse(
        run_a=_row_to_summary(row_a, params_a),
        run_b=_row_to_summary(row_b, params_b),
        params_diff=params_diff,
        score_delta=score_delta,
        git_diff=git_diff,
        metrics_a=metrics_a,
        metrics_b=metrics_b,
    )
