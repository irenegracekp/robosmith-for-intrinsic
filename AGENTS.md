# Repository Guidelines

## Project Structure & Module Organization
This repository is a ROS 2 workspace for the AI for Industry Challenge. Core runtime packages live in `aic_bringup/`, `aic_controller/`, `aic_engine/`, `aic_adapter/`, `aic_gazebo/`, and `aic_scoring/`. Participant-facing Python code lives in `aic_model/` and `aic_example_policies/`. Shared ROS interfaces are grouped under `aic_interfaces/`. Simulation assets, URDFs, and worlds are in `aic_assets/` and `aic_description/`. Additional tooling lives in `aic_utils/`, Docker files in `docker/`, and end-user docs in `docs/`.

## Build, Test, and Development Commands
Use Pixi for the default local workflow:

- `pixi install`: install the workspace environment and ROS 2 Python dependencies.
- `pixi run ros2 run aic_model aic_model --ros-args -p use_sim_time:=true -p policy:=aic_example_policies.ros.WaveArm`: run the sample participant model.
- `pixi run ros2 run aic_teleoperation joint_keyboard_teleop`: launch a utility node from the Pixi environment.

Use `colcon` when building the evaluation stack from source:

- `GZ_BUILD_FROM_SOURCE=1 colcon build --cmake-args -DCMAKE_BUILD_TYPE=Release --merge-install --symlink-install --packages-ignore lerobot_robot_aic`
- `ros2 launch aic_bringup aic_gz_bringup.launch.py ground_truth:=false start_aic_engine:=true`

## Coding Style & Naming Conventions
Python uses 4-space indentation and is formatted with `black`; import order is enforced with `isort`. Type checking runs through `pyright` for `aic_utils/lerobot_robot_aic`. C and C++ follow the repo `.clang-format` file, which is based on Google style. Match existing naming: `snake_case` for C++ files and ROS package paths, `PascalCase` for Python policy classes such as `WaveArm`, and `*.launch.py` for launch files.

## Testing Guidelines
There is no repo-wide coverage threshold configured. Validate changes with the same checks used in CI:

- `black --check .`
- `isort -c aic_utils/lerobot_robot_aic`
- `pyright`

For runtime changes, run the relevant launch flow and the integration scripts in `aic_model/test/` (for example `cycle_through_lifecycle.py`). CMake packages also declare `ament_lint_auto`, so keep package manifests and CMake targets lint-clean.

## Commit & Pull Request Guidelines
Recent history uses short, imperative commit subjects such as `Fix task board TF lookup failure (#405)`. Follow that pattern: start with a verb, describe one logical change, and append the PR number when applicable. PRs should explain affected packages, list validation commands, link the issue or discussion, and include screenshots or logs when Gazebo, RViz, or policy behavior changes.

## Security & Configuration Tips
Develop against ROS 2 Kilted and keep `RMW_IMPLEMENTATION=rmw_zenoh_cpp` in your shell when running nodes outside Pixi activation. Do not commit build outputs, local datasets, or machine-specific secrets.
