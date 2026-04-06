# RoboSmith

A LangSmith-style experiment tracker for the [Intrinsic AI-for-Industry Challenge](https://www.intrinsic.ai/events/ai-for-industry-challenge). Wraps the AIC eval engine with a one-click web UI: trigger runs, watch live logs, compare scores across experiments.

---

## Prerequisites

These must already be set up on the host machine before RoboSmith will work.

### 1. AIC workspace

RoboSmith discovers the AIC repo root from its own location, so it can run from
any checkout path as long as the `robosmith/` directory lives inside the AIC
repository. Set `AIC_REPO` to your checkout root and install the pixi
environment:
```bash
export AIC_REPO="$(git rev-parse --show-toplevel)"
cd "$AIC_REPO"
~/.pixi/bin/pixi install
```

### 2. `aic_eval` Docker container

The AIC eval engine runs inside a Docker container named `aic_eval`. It must exist (though it does not need to be running — RoboSmith starts it automatically if it's stopped).

Verify it exists:
```bash
docker ps -a --filter name=aic_eval
```

### 3. `sudo pkill` without password

RoboSmith cleans up stale ROS/Gazebo processes between runs using `sudo pkill`. This must work without a password prompt. Add a rule for pkill:

```bash
sudo visudo
```
Add this line at the bottom (replace `irene` with your username):
```
irene ALL=(ALL) NOPASSWD: /usr/bin/pkill
```

### 4. Python dependencies

Install the Python packages RoboSmith needs:
```bash
pip install fastapi uvicorn pyyaml aiofiles
```

### 5. Node.js 18+

Required to build the frontend. Install via nvm:
```bash
curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.0/install.sh | bash
source ~/.nvm/nvm.sh
nvm install 20
nvm use 20
```

---

## Running RoboSmith

### Every time you start a session

```bash
# 1. Make sure the aic_eval container exists (start it if stopped)
docker start aic_eval

# 2. (Optional) If you want Gazebo GUI to display, allow Docker to connect to X
xhost +local:docker

# 3. Start RoboSmith
cd "$AIC_REPO/robosmith"
python server.py
```

Open **http://localhost:8000** in your browser.

> The first run of `python server.py` will build the frontend automatically if `frontend/dist/` doesn't exist yet. This takes ~30 seconds.

---

## Triggering a Run

1. Click **+ New Run** in the top-right corner.
2. Enter the policy class (e.g. `aic_example_policies.ros.WaveArm`).
3. Optionally add ROS params as key-value pairs (e.g. `wave_amplitude = 0.5`).
4. Optionally add a note to remind yourself what you changed.
5. Click **Run**.

The run will appear in the table with status `running`. Click it to watch live logs from both the engine and policy. When the run finishes, the score appears automatically.

---

## Display Settings (Gazebo GUI / RViz)

Click **⚙ Display** in the top-right header to toggle:

- **Gazebo GUI** — opens the 3D simulation window
- **RViz** — opens the robot visualizer

> **Requires a desktop session.** These only work if:
> 1. You have a display connected (`echo $DISPLAY` should print `:0` or similar).
> 2. You ran `xhost +local:docker` before starting the server (allows the container to connect to your X server).
>
> If neither display is toggled on, the simulation runs headlessly — scoring still works fine.

---

## Comparing Runs

Select two runs in the table using the checkboxes, then click **Compare**. You'll see:

- Side-by-side score breakdown by trial and tier
- Which params differed between the two runs
- Score delta (▲/▼)
- Git hash diff (if branches differ)

---

## Results Location

Each run's results (including `scoring.yaml` and ROS bags) are saved to:
```
~/aic_results/<run-id>/
```

---

## Rebuilding the Frontend

Only needed if you change any file under `frontend/src/`:

```bash
export AIC_REPO="${AIC_REPO:-$(git rev-parse --show-toplevel)}"
cd "$AIC_REPO/robosmith/frontend"
export NVM_DIR="$HOME/.nvm" && source "$NVM_DIR/nvm.sh"
npm run build
```

Then restart the server.

---

## Architecture Overview

```
robosmith/
├── server.py          # FastAPI server — serves API + built React frontend
├── db.py              # SQLite schema (robosmith.db)
├── runner.py          # Process lifecycle: engine → policy → score parsing
├── run_engine.sh      # Starts aic_eval engine inside Docker container
├── run_policy.sh      # Runs policy node inside aic_eval container via docker exec
├── routes/
│   ├── runs.py        # GET/DELETE /api/runs
│   ├── trigger.py     # POST /api/trigger
│   ├── logs.py        # GET /api/runs/{id}/logs/stream  (SSE)
│   ├── compare.py     # GET /api/compare?a=...&b=...
│   └── settings.py    # GET/PUT /api/settings
└── frontend/          # React + Vite + TypeScript
    └── dist/          # Built output served by FastAPI (git-ignored)
```

**Why both processes run inside `aic_eval`:** The AIC engine uses Zenoh (not standard DDS) as the ROS2 middleware. The policy node must share the same Zenoh network as the engine, which means running inside the same container or connecting through the Zenoh router on port 7447. Running via `docker exec` into `aic_eval` is the simplest way to guarantee this.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| Run stays `running` after server restart | Runs are automatically marked `failed` on next server start. Just restart the server. |
| `aic_model` node not found / wrong state | Stale process from previous run. The cleanup between runs kills it, but wait ~15s after the previous run ends before triggering a new one. |
| Gazebo GUI crash (`qt.qpa.xcb`) | Run `xhost +local:docker` first, and make sure `$DISPLAY` is set in the terminal where you run `python server.py`. |
| `npm: command not found` when building frontend | Run `source ~/.nvm/nvm.sh && nvm use 20` first. |
| `sudo pkill` asks for password during a run | Add `NOPASSWD: /usr/bin/pkill` to sudoers (see Prerequisites §3). |
| Container not running | `docker start aic_eval` — RoboSmith will also start it automatically at the beginning of each run. |
