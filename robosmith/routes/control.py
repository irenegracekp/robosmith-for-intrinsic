from fastapi import APIRouter

from models import ControlResponse
from runner import cleanup_runtime, stop_active_runs

router = APIRouter(prefix="/api/control", tags=["control"])


@router.post("/stop", response_model=ControlResponse)
def stop_runs():
    run_ids = stop_active_runs()
    return ControlResponse(
        affected_run_ids=run_ids,
        message=(
            f"Stopped {len(run_ids)} active run(s)."
            if run_ids
            else "No active runs were running; container cleanup still executed."
        ),
    )


@router.post("/cleanup", response_model=ControlResponse)
def cleanup():
    run_ids = cleanup_runtime()
    return ControlResponse(
        affected_run_ids=run_ids,
        message=(
            f"Cleaned up runtime state and marked {len(run_ids)} active run(s) failed."
            if run_ids
            else "Cleaned up runtime state; no active runs needed updates."
        ),
    )
