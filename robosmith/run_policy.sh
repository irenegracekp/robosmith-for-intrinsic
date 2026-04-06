#!/usr/bin/env bash
# Runs the policy node inside the aic_eval container via docker exec.
# The home directory is mounted in distrobox containers, so pixi is accessible.
# Running inside the container guarantees the same Zenoh network as the engine.
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
AIC_REPO="$(cd -- "$SCRIPT_DIR/.." && pwd)"

POLICY="$1"
shift

EXTRA_ARGS=""
for arg in "$@"; do
    EXTRA_ARGS="$EXTRA_ARGS $arg"
done

exec /usr/bin/docker exec \
    -e "AIC_REPO=$AIC_REPO" \
    -e "RMW_IMPLEMENTATION=rmw_zenoh_cpp" \
    -e "ZENOH_CONFIG_OVERRIDE=transport/shared_memory/enabled=false" \
    -e "ROS_DOMAIN_ID=${ROS_DOMAIN_ID:-0}" \
    aic_eval \
    bash -c "cd \"$AIC_REPO\" && \
             ~/.pixi/bin/pixi run ros2 run aic_model aic_model \
             --ros-args -p use_sim_time:=true -p 'policy:=$POLICY'$EXTRA_ARGS"
