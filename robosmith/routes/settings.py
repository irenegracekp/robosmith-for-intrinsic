from fastapi import APIRouter
from db import get_conn

router = APIRouter(prefix="/api/settings", tags=["settings"])


def get_settings() -> dict:
    with get_conn() as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
    return {r["key"]: r["value"] == "true" for r in rows}


@router.get("")
def read_settings():
    return get_settings()


@router.put("")
def write_settings(body: dict):
    with get_conn() as conn:
        for key, value in body.items():
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                (key, "true" if value else "false"),
            )
    return get_settings()
