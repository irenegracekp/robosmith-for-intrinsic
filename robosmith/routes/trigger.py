from fastapi import APIRouter
from models import TriggerRequest
from runner import create_run

router = APIRouter(prefix="/api", tags=["trigger"])


@router.post("/trigger")
async def trigger_run(req: TriggerRequest):
    run_id = create_run(
        policy=req.policy,
        params=req.params,
        note=req.note,
        triggered_by=req.triggered_by,
    )
    return {"run_id": run_id}
