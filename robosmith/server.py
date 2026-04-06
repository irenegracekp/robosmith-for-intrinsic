"""
RoboSmith — Robot Policy Experiment Tracker
Run with: python robosmith/server.py
"""

import os
import subprocess
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from db import init_db
from routes.runs import router as runs_router
from routes.trigger import router as trigger_router
from routes.logs import router as logs_router
from routes.compare import router as compare_router
from routes.settings import router as settings_router
from routes.control import router as control_router

FRONTEND_DIST = Path(__file__).parent / "frontend" / "dist"


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="RoboSmith", lifespan=lifespan)

app.include_router(runs_router)
app.include_router(trigger_router)
app.include_router(logs_router)
app.include_router(compare_router)
app.include_router(settings_router)
app.include_router(control_router)

# Serve built frontend if it exists
if FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIST / "assets")), name="assets")

    @app.get("/", include_in_schema=False)
    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_frontend(full_path: str = ""):
        index = FRONTEND_DIST / "index.html"
        return FileResponse(str(index))


if __name__ == "__main__":
    here = Path(__file__).parent

    # Build frontend if dist doesn't exist yet
    if not FRONTEND_DIST.exists():
        print("Building frontend...")
        subprocess.run(["npm", "install"], cwd=str(here / "frontend"), check=True)
        subprocess.run(["npm", "run", "build"], cwd=str(here / "frontend"), check=True)

    uvicorn.run(
        "server:app",
        host="0.0.0.0",
        port=8000,
        reload=False,
        log_level="info",
    )
