import asyncio
from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from db import get_conn

router = APIRouter(prefix="/api/runs", tags=["logs"])


@router.get("/{run_id}/logs/stream")
async def stream_logs(run_id: str, after: int = 0):
    async def event_generator():
        import json as _json
        cursor = after
        try:
            while True:
                with get_conn() as conn:
                    rows = conn.execute(
                        "SELECT id, source, ts, line FROM run_logs WHERE run_id=? AND id>? ORDER BY id",
                        (run_id, cursor),
                    ).fetchall()
                    run_status = conn.execute(
                        "SELECT status FROM runs WHERE id=?", (run_id,)
                    ).fetchone()

                for row in rows:
                    cursor = row["id"]
                    data = _json.dumps({"id": row["id"], "source": row["source"],
                                        "ts": row["ts"], "line": row["line"]})
                    yield f"data: {data}\n\n"

                if run_status and run_status["status"] in ("complete", "failed"):
                    yield 'data: {"done":true}\n\n'
                    break

                await asyncio.sleep(0.5)
        except asyncio.CancelledError:
            pass  # Client disconnected — stop silently

    return StreamingResponse(event_generator(), media_type="text/event-stream")
