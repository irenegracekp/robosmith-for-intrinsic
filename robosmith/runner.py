"""
Manages the lifecycle of an eval run:
  1. Start engine inside aic_eval Docker container
  2. Start policy on host via pixi
  3. Stream stdout of both to run_logs table
  4. On engine exit, parse scoring.yaml and update run record
"""

import asyncio
import json
import os
import re
import subprocess
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import yaml

from db import get_conn

ROBOSMITH_DIR = Path(__file__).resolve().parent
AIC_REPO = ROBOSMITH_DIR.parent
AIC_RESULTS_BASE = Path.home() / "aic_results"
RUN_ENGINE_SH = ROBOSMITH_DIR / "run_engine.sh"
RUN_POLICY_SH = ROBOSMITH_DIR / "run_policy.sh"
DOCKER_BIN = "/usr/bin/docker"
HOST_PROCESS_PATTERN = (
    "/ws_aic/install|gz sim|rmw_zenohd|ros2 launch aic_bringup|ros2 run rmw_zenoh|rviz2"
)

# Strip ANSI escape codes from log lines
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[mK]")


def _strip_ansi(text: str) -> str:
    return _ANSI_RE.sub("", text)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _git_info() -> tuple[Optional[str], Optional[str]]:
    try:
        hash_ = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], cwd=AIC_REPO, text=True
        ).strip()
        branch = subprocess.check_output(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=AIC_REPO, text=True
        ).strip()
        return hash_, branch
    except Exception:
        return None, None


def _insert_log(run_id: str, source: str, line: str):
    clean = _strip_ansi(line).rstrip()
    if not clean:
        return
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO run_logs (run_id, source, ts, line) VALUES (?, ?, ?, ?)",
            (run_id, source, _now(), clean),
        )


def _parse_scoring_yaml(results_dir: str) -> Optional[dict]:
    path = Path(results_dir) / "scoring.yaml"
    if not path.exists():
        return None
    with open(path) as f:
        return yaml.safe_load(f)


def _save_metrics(run_id: str, scoring: dict):
    with get_conn() as conn:
        for trial_key, trial_data in scoring.items():
            if trial_key == "total":
                continue
            for tier_key in ("tier_1", "tier_2", "tier_3"):
                tier = trial_data.get(tier_key, {}) or {}
                categories = tier.get("categories")
                conn.execute(
                    """INSERT INTO run_metrics (run_id, trial, tier, score, message, categories)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (
                        run_id,
                        trial_key,
                        tier_key,
                        tier.get("score"),
                        tier.get("message"),
                        json.dumps(categories) if categories else None,
                    ),
                )
        conn.execute(
            "UPDATE runs SET total_score=?, status='complete' WHERE id=?",
            (scoring.get("total"), run_id),
        )


def _set_status(run_id: str, status: str):
    with get_conn() as conn:
        conn.execute("UPDATE runs SET status=? WHERE id=?", (status, run_id))


async def _stream_process(proc: asyncio.subprocess.Process, run_id: str, source: str):
    while True:
        line = await proc.stdout.readline()
        if not line:
            break
        _insert_log(run_id, source, line.decode("utf-8", errors="replace"))


def _cleanup_container():
    """Kill any leftover ROS2/Gazebo/Zenoh processes from previous sessions."""
    _cleanup_container_processes()
    _cleanup_host_processes(wait_seconds=15)


def _cleanup_container_processes():
    """Kill leftover container-side processes from previous sessions."""
    # Kill aic_model inside the container — killing 'docker exec' does NOT kill
    # the process it spawned inside the container; it keeps running as an orphan.
    subprocess.run(
        [DOCKER_BIN, "exec", "aic_eval", "pkill", "-9", "-f", "aic_model"],
        capture_output=True,
    )
    subprocess.run(
        [DOCKER_BIN, "exec", "aic_eval", "pkill", "-9", "-f", "pixi"],
        capture_output=True,
    )


def _cleanup_host_processes(wait_seconds: int = 0):
    """Kill leftover host-side processes, falling back to non-interactive sudo if needed."""
    host_pkill_cmd = ["pkill", "-9", "-f", HOST_PROCESS_PATTERN]
    result = subprocess.run(host_pkill_cmd, capture_output=True)
    if result.returncode not in (0, 1):
        subprocess.run(["sudo", "-n", *host_pkill_cmd], capture_output=True)
    if wait_seconds:
        import time

        time.sleep(wait_seconds)


def _stop_container():
    subprocess.run([DOCKER_BIN, "stop", "aic_eval"], capture_output=True)


def _active_run_ids() -> list[str]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id FROM runs WHERE status IN ('running', 'pending') ORDER BY created_at DESC"
        ).fetchall()
    return [row["id"] for row in rows]


def _mark_runs_failed(run_ids: list[str], message: str):
    if not run_ids:
        return

    with get_conn() as conn:
        conn.executemany(
            "UPDATE runs SET status='failed' WHERE id=? AND status IN ('running', 'pending')",
            [(run_id,) for run_id in run_ids],
        )

    for run_id in run_ids:
        _insert_log(run_id, "engine", message)


def stop_active_runs() -> list[str]:
    run_ids = _active_run_ids()
    _mark_runs_failed(run_ids, "[robosmith] Stop requested by user.")
    _stop_container()
    _cleanup_host_processes()
    return run_ids


def cleanup_runtime() -> list[str]:
    run_ids = _active_run_ids()
    _mark_runs_failed(run_ids, "[robosmith] Cleanup requested by user.")
    _stop_container()
    _cleanup_container_processes()
    _cleanup_host_processes()
    return run_ids


async def _run_eval(run_id: str, policy: str, params: dict[str, str], results_dir: str):
    _set_status(run_id, "running")

    _insert_log(run_id, "engine", "[robosmith] Cleaning up previous session...")
    await asyncio.get_event_loop().run_in_executor(None, _cleanup_container)
    _insert_log(run_id, "engine", "[robosmith] Cleanup done.")

    os.makedirs(results_dir, exist_ok=True)

    # Build extra ROS args for policy params
    extra_ros_args = []
    for k, v in params.items():
        extra_ros_args += ["-p", f"{k}:={v}"]

    # Read display settings
    from routes.settings import get_settings
    s = get_settings()
    engine_env = {
        **os.environ,
        "SHOW_GAZEBO": "true" if s.get("show_gazebo") else "false",
        "SHOW_RVIZ":   "true" if s.get("show_rviz")   else "false",
        "GROUND_TRUTH": "true" if s.get("ground_truth", True) else "false",
    }

    try:
        # Use shell scripts so the commands run in the same environment as a manual terminal
        engine_cmd = [str(RUN_ENGINE_SH), results_dir]
        policy_cmd = [str(RUN_POLICY_SH), policy, *extra_ros_args]

        engine_cmd_str = " ".join(engine_cmd)
        policy_cmd_str = " ".join(policy_cmd)

        with get_conn() as conn:
            conn.execute(
                "UPDATE runs SET engine_cmd=?, policy_cmd=? WHERE id=?",
                (engine_cmd_str, policy_cmd_str, run_id),
            )

        _insert_log(run_id, "engine", f"[robosmith] Starting engine: {engine_cmd_str}")
        _insert_log(run_id, "policy", f"[robosmith] Starting policy: {policy_cmd_str}")

        engine_proc = await asyncio.create_subprocess_exec(
            *engine_cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            env=engine_env,
        )
        # Wait for engine's Zenoh router and simulation to be ready
        await asyncio.sleep(10)

        policy_proc = await asyncio.create_subprocess_exec(
            *policy_cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )

        # Stream both in background; wait only for engine to finish
        engine_stream = asyncio.create_task(_stream_process(engine_proc, run_id, "engine"))
        policy_stream = asyncio.create_task(_stream_process(policy_proc, run_id, "policy"))

        await engine_proc.wait()
        await engine_stream  # drain any remaining engine log lines

        # Engine is done — kill policy and cancel its stream
        policy_stream.cancel()
        try:
            policy_proc.terminate()
            await asyncio.wait_for(policy_proc.wait(), timeout=5)
        except Exception:
            policy_proc.kill()

        _insert_log(run_id, "engine", "[robosmith] Run finished. Shutting down simulation...")
        await asyncio.get_event_loop().run_in_executor(None, _cleanup_container)
        _insert_log(run_id, "engine", "[robosmith] Shutdown complete.")

        scoring = _parse_scoring_yaml(results_dir)
        if scoring:
            _save_metrics(run_id, scoring)
        else:
            _set_status(run_id, "failed")
            _insert_log(run_id, "engine", "[robosmith] No scoring.yaml found — run failed.")

    except Exception as e:
        _set_status(run_id, "failed")
        _insert_log(run_id, "engine", f"[robosmith] Error: {e}")
        await asyncio.get_event_loop().run_in_executor(None, _cleanup_container)


def create_run(policy: str, params: dict, note: Optional[str], triggered_by: str) -> str:
    run_id = str(uuid.uuid4())
    git_hash, git_branch = _git_info()
    results_dir = str(AIC_RESULTS_BASE / run_id)

    with get_conn() as conn:
        conn.execute(
            """INSERT INTO runs (id, created_at, triggered_by, status, policy,
               git_hash, git_branch, note, results_dir)
               VALUES (?, ?, ?, 'pending', ?, ?, ?, ?, ?)""",
            (run_id, _now(), triggered_by, policy, git_hash, git_branch, note, results_dir),
        )
        for k, v in params.items():
            conn.execute(
                "INSERT INTO run_params (run_id, key, value) VALUES (?, ?, ?)",
                (run_id, k, v),
            )

    asyncio.create_task(_run_eval(run_id, policy, params, results_dir))
    return run_id
