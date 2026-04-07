#!/usr/bin/env bash
# Runs the AIC eval engine inside the aic_eval container.
# Usage: run_engine.sh <AIC_RESULTS_DIR>
set -e
export AIC_RESULTS_DIR="$1"
export DBX_CONTAINER_MANAGER=docker

# Start the container if it's not running (e.g. after a reboot)
if [ "$(/usr/bin/docker inspect -f '{{.State.Running}}' aic_eval 2>/dev/null)" != "true" ]; then
    echo "[robosmith] Starting aic_eval container..."
    /usr/bin/docker start aic_eval
    sleep 2
fi

# Display flags from RoboSmith settings
GAZEBO_GUI_ARG="gazebo_gui:=${SHOW_GAZEBO:-false}"
RVIZ_ARG="launch_rviz:=${SHOW_RVIZ:-false}"
GROUND_TRUTH_ARG="ground_truth:=${GROUND_TRUTH:-true}"

exec /usr/bin/docker exec \
    -e "AIC_RESULTS_DIR=$AIC_RESULTS_DIR" \
    -e "DISPLAY=${DISPLAY:-:0}" \
    -e "ROS_DOMAIN_ID=${ROS_DOMAIN_ID:-0}" \
    aic_eval \
    /entrypoint.sh \
    "$GAZEBO_GUI_ARG" \
    "$RVIZ_ARG" \
    "$GROUND_TRUTH_ARG" \
    start_aic_engine:=true \
    shutdown_on_aic_engine_exit:=true
