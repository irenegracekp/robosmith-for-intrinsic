#
#  Copyright (C) 2026 Intrinsic Innovation LLC
#
#  Licensed under the Apache License, Version 2.0 (the "License");
#  you may not use this file except in compliance with the License.
#  You may obtain a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
#  Unless required by applicable law or agreed to in writing, software
#  distributed under the License is distributed on an "AS IS" BASIS,
#  WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
#  See the License for the specific language governing permissions and
#  limitations under the License.
#

import json
import math
import os
import threading
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from aic_control_interfaces.msg import MotionUpdate, TrajectoryGenerationMode
from aic_model.policy import (
    GetObservationCallback,
    MoveRobotCallback,
    Policy,
    SendFeedbackCallback,
)
from aic_model_interfaces.msg import Observation
from aic_task_interfaces.msg import Task
from geometry_msgs.msg import Point, Pose, Quaternion, Transform, Vector3, Wrench
from rclpy.duration import Duration
from rclpy.time import Time
from std_msgs.msg import Header, String
from tf2_ros import TransformException
from transforms3d._gohlketransforms import quaternion_multiply, quaternion_slerp

QuaternionTuple = tuple[float, float, float, float]


@dataclass
class VerificationResult:
    success: bool
    reason: str
    used_event: bool
    used_geometry: bool
    plug_port_distance_m: float | None = None
    port_namespace: str | None = None


class RolloutLogger:
    def __init__(self, root_dir: str | None):
        default_root = "/tmp/aic_teacher_rollouts"
        self._root_dir = Path(root_dir or os.environ.get("AIC_TEACHER_LOG_DIR", default_root))
        self._root_dir.mkdir(parents=True, exist_ok=True)
        self._session_dir: Path | None = None
        self._steps_fp = None
        self._steps_count = 0

    def start(self, task: Task, metadata: dict) -> None:
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
        safe_task_id = task.id or "task"
        safe_task_id = safe_task_id.replace("/", "_")
        self._session_dir = self._root_dir / f"{timestamp}_{safe_task_id}"
        self._session_dir.mkdir(parents=True, exist_ok=False)
        self._steps_fp = open(self._session_dir / "steps.jsonl", "w", encoding="utf-8")
        self._write_json("metadata.json", metadata)
        self._steps_count = 0

    def log_step(self, record: dict) -> None:
        if self._steps_fp is None:
            return
        self._steps_fp.write(json.dumps(record, sort_keys=True) + "\n")
        self._steps_fp.flush()
        self._steps_count += 1

    def finish(self, summary: dict) -> None:
        if self._session_dir is not None:
            summary = dict(summary)
            summary["steps_logged"] = self._steps_count
            self._write_json("summary.json", summary)
        if self._steps_fp is not None:
            self._steps_fp.close()
            self._steps_fp = None
        self._session_dir = None

    def _write_json(self, name: str, payload: dict) -> None:
        if self._session_dir is None:
            return
        with open(self._session_dir / name, "w", encoding="utf-8") as fp:
            json.dump(payload, fp, indent=2, sort_keys=True)
            fp.write("\n")


class TeacherPolicy(Policy):
    _WAIT_FOR_TF_TIMEOUT_SEC = 10.0
    _APPROACH_Z_OFFSET_M = 0.12
    _PRE_INSERT_Z_OFFSET_M = 0.03
    _MAX_INSERTION_DEPTH_M = -0.015
    _CONTROL_DT_SEC = 0.05
    _APPROACH_TIMEOUT_SEC = 8.0
    _PREALIGN_TIMEOUT_SEC = 5.0
    _INSERT_TIMEOUT_SEC = 7.0
    _SETTLE_SEC = 1.5
    _MAX_RETRIES = 4
    _MAX_INSERT_RECENTERS = 2
    _POSITION_GAIN = 0.7
    _INTEGRAL_GAIN = 0.12
    _MAX_INTEGRATOR_WINDUP = 0.05
    _TCP_ERROR_ABORT_M = 0.03
    _APPROACH_POSITION_TOLERANCE_M = 0.01
    _PREALIGN_POSITION_TOLERANCE_M = 0.004
    _ORIENTATION_TOLERANCE_RAD = 0.12
    _GEOMETRY_SUCCESS_DISTANCE_M = 0.008
    _INSERTION_STEP_M = 0.0005
    _INSERT_BACKOFF_Z_OFFSET_M = 0.05
    _INSERT_FORCE_ABORT_THRESHOLD_N = 26.0
    _SFP_MOUTH_STALL_WINDOW = 4
    _SFP_MOUTH_STALL_PROGRESS_M = 0.0002
    _SFP_MOUTH_STALL_AFTER_DESCENT_M = 0.0015
    _SFP_MOUTH_SEARCH_OFFSETS = (
        (0.00025, 0.0),
        (-0.00025, 0.0),
        (0.0, 0.00025),
        (0.0, -0.00025),
        (0.0005, 0.0),
        (-0.0005, 0.0),
        (0.0, 0.0005),
        (0.0, -0.0005),
    )
    _FORCE_ABORT_CONSECUTIVE_SAMPLES = 8
    _APPROACH_GATE_SAMPLES = 4
    _PREALIGN_GATE_SAMPLES = 6
    _LOG_IMAGES = os.environ.get("AIC_TEACHER_LOG_IMAGES", "0") == "1"

    _RETRY_OFFSETS = (
        (0.0, 0.0),
        (0.0015, 0.0),
        (-0.0015, 0.0),
        (0.0, 0.0015),
        (0.0, -0.0015),
    )

    def __init__(self, parent_node):
        super().__init__(parent_node)
        self._task = None
        self._tip_x_error_integrator = 0.0
        self._tip_y_error_integrator = 0.0
        self._event_lock = threading.Lock()
        self._latest_insertion_event = ""
        self._attempt_tcp_tip_start = None
        self._rollout_logger = RolloutLogger(
            os.environ.get("AIC_TEACHER_LOG_DIR", "/tmp/aic_teacher_rollouts")
        )
        self._insertion_event_sub = self._parent_node.create_subscription(
            String,
            "/scoring/insertion_event",
            self._insertion_event_callback,
            10,
        )
        self.get_logger().info("TeacherPolicy.__init__()")

    def _insertion_event_callback(self, msg: String) -> None:
        with self._event_lock:
            self._latest_insertion_event = msg.data

    def _clear_insertion_event(self) -> None:
        with self._event_lock:
            self._latest_insertion_event = ""

    def _get_insertion_event(self) -> str:
        with self._event_lock:
            return self._latest_insertion_event

    def _wait_for_tf(
        self, target_frame: str, source_frame: str, timeout_sec: float = _WAIT_FOR_TF_TIMEOUT_SEC
    ) -> bool:
        start = self.time_now()
        timeout = Duration(seconds=timeout_sec)
        attempt = 0
        while (self.time_now() - start) < timeout:
            try:
                self._parent_node._tf_buffer.lookup_transform(
                    target_frame,
                    source_frame,
                    Time(),
                )
                return True
            except TransformException:
                if attempt % 20 == 0:
                    self.get_logger().info(
                        f"Waiting for transform '{source_frame}' -> '{target_frame}'..."
                    )
                attempt += 1
                self.sleep_for(0.1)
        self.get_logger().error(
            f"Transform '{source_frame}' not available after {timeout_sec}s"
        )
        return False

    @staticmethod
    def _quat_to_tuple(rotation) -> QuaternionTuple:
        return (rotation.w, rotation.x, rotation.y, rotation.z)

    @staticmethod
    def _point_to_dict(point) -> dict:
        return {"x": point.x, "y": point.y, "z": point.z}

    @staticmethod
    def _quat_to_dict(quat) -> dict:
        return {"x": quat.x, "y": quat.y, "z": quat.z, "w": quat.w}

    @staticmethod
    def _twist_to_dict(twist) -> dict:
        return {
            "linear": TeacherPolicy._point_to_dict(twist.linear),
            "angular": TeacherPolicy._point_to_dict(twist.angular),
        }

    @staticmethod
    def _pose_to_dict(pose: Pose) -> dict:
        return {
            "position": TeacherPolicy._point_to_dict(pose.position),
            "orientation": TeacherPolicy._quat_to_dict(pose.orientation),
        }

    @staticmethod
    def _transform_to_dict(transform: Transform) -> dict:
        return {
            "translation": TeacherPolicy._point_to_dict(transform.translation),
            "rotation": TeacherPolicy._quat_to_dict(transform.rotation),
        }

    @staticmethod
    def _rotmat_to_quat(rot: np.ndarray) -> QuaternionTuple:
        trace = float(np.trace(rot))
        if trace > 0.0:
            s = math.sqrt(trace + 1.0) * 2.0
            quat = (
                0.25 * s,
                (rot[2, 1] - rot[1, 2]) / s,
                (rot[0, 2] - rot[2, 0]) / s,
                (rot[1, 0] - rot[0, 1]) / s,
            )
        elif rot[0, 0] > rot[1, 1] and rot[0, 0] > rot[2, 2]:
            s = math.sqrt(1.0 + rot[0, 0] - rot[1, 1] - rot[2, 2]) * 2.0
            quat = (
                (rot[2, 1] - rot[1, 2]) / s,
                0.25 * s,
                (rot[0, 1] + rot[1, 0]) / s,
                (rot[0, 2] + rot[2, 0]) / s,
            )
        elif rot[1, 1] > rot[2, 2]:
            s = math.sqrt(1.0 + rot[1, 1] - rot[0, 0] - rot[2, 2]) * 2.0
            quat = (
                (rot[0, 2] - rot[2, 0]) / s,
                (rot[0, 1] + rot[1, 0]) / s,
                0.25 * s,
                (rot[1, 2] + rot[2, 1]) / s,
            )
        else:
            s = math.sqrt(1.0 + rot[2, 2] - rot[0, 0] - rot[1, 1]) * 2.0
            quat = (
                (rot[1, 0] - rot[0, 1]) / s,
                (rot[0, 2] + rot[2, 0]) / s,
                (rot[1, 2] + rot[2, 1]) / s,
                0.25 * s,
            )
        quat_arr = np.array(quat, dtype=float)
        quat_arr /= np.linalg.norm(quat_arr)
        return tuple(float(v) for v in quat_arr)

    @classmethod
    def _transform_to_matrix(cls, transform: Transform) -> np.ndarray:
        mat = np.eye(4)
        mat[:3, :3] = cls._quat_to_rotmat(cls._quat_to_tuple(transform.rotation))
        mat[:3, 3] = [
            float(transform.translation.x),
            float(transform.translation.y),
            float(transform.translation.z),
        ]
        return mat

    @classmethod
    def _matrix_to_pose(cls, mat: np.ndarray) -> Pose:
        quat = cls._rotmat_to_quat(mat[:3, :3])
        return Pose(
            position=Point(
                x=float(mat[0, 3]),
                y=float(mat[1, 3]),
                z=float(mat[2, 3]),
            ),
            orientation=Quaternion(
                w=float(quat[0]),
                x=float(quat[1]),
                y=float(quat[2]),
                z=float(quat[3]),
            ),
        )

    @classmethod
    def _matrix_to_transform_dict(cls, mat: np.ndarray) -> dict:
        quat = cls._rotmat_to_quat(mat[:3, :3])
        return {
            "translation": {
                "x": float(mat[0, 3]),
                "y": float(mat[1, 3]),
                "z": float(mat[2, 3]),
            },
            "rotation": {
                "x": float(quat[1]),
                "y": float(quat[2]),
                "z": float(quat[3]),
                "w": float(quat[0]),
            },
        }

    def _lookup_transform(self, target_frame: str, source_frame: str):
        return self._parent_node._tf_buffer.lookup_transform(
            target_frame,
            source_frame,
            Time(),
        )

    def _try_lookup_transform(self, target_frame: str, source_frame: str):
        try:
            return self._lookup_transform(target_frame, source_frame)
        except TransformException:
            return None

    def _lookup_task_transforms(self) -> dict:
        port_frame = f"task_board/{self._task.target_module_name}/{self._task.port_name}_link"
        entrance_frame = f"{port_frame}_entrance"
        plug_frame = f"{self._task.cable_name}/{self._task.plug_name}_link"
        ati_tool = self._try_lookup_transform("base_link", "ati/tool_link")

        transforms = {
            "gripper": self._lookup_transform("base_link", "gripper/tcp"),
            "plug": self._lookup_transform("base_link", plug_frame),
            "port": self._lookup_transform("base_link", port_frame),
            "port_entrance": self._lookup_transform("base_link", entrance_frame),
            "plug_in_port": self._lookup_transform(port_frame, plug_frame),
            "plug_in_port_entrance": self._lookup_transform(entrance_frame, plug_frame),
        }
        transforms["ati_tool"] = ati_tool
        transforms["plug_in_ati_tool"] = (
            self._try_lookup_transform("ati/tool_link", plug_frame)
            if ati_tool is not None
            else None
        )
        return transforms

    @staticmethod
    def _quat_to_rotmat(quat: QuaternionTuple) -> np.ndarray:
        w, x, y, z = quat
        return np.array(
            [
                [1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - z * w), 2.0 * (x * z + y * w)],
                [2.0 * (x * y + z * w), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - x * w)],
                [2.0 * (x * z - y * w), 2.0 * (y * z + x * w), 1.0 - 2.0 * (x * x + y * y)],
            ]
        )

    def _xy_control_gains(self, phase: str) -> tuple[float, float]:
        if phase == "approach":
            return 0.30, 0.04
        if phase in {"pre_align", "insert_recenter"}:
            return 0.55, 0.08
        if phase in {"insert", "insert_backoff"}:
            return 0.45, 0.06
        return self._POSITION_GAIN, self._INTEGRAL_GAIN

    @staticmethod
    def _signed_tip_depth_offset(z_offset: float) -> float:
        # Positive approach offsets should move the tip out in front of the port,
        # which is along negative port-frame Z in this task geometry.
        return -z_offset

    def _is_sfp_task(self) -> bool:
        return self._task is not None and self._task.plug_type.lower() == "sfp"

    @staticmethod
    def _actual_tip_depth(metrics: dict) -> float:
        actual_tip = metrics.get("actual_tip_in_port_xyz_m")
        if not actual_tip or len(actual_tip) < 3:
            return float("-inf")
        return float(actual_tip[2])

    def _is_insert_depth_stalled(
        self, actual_depth_history: list[float], z_offset: float
    ) -> tuple[bool, float]:
        if not self._is_sfp_task():
            return False, 0.0
        if len(actual_depth_history) < self._SFP_MOUTH_STALL_WINDOW:
            return False, 0.0
        if self._PRE_INSERT_Z_OFFSET_M - z_offset < self._SFP_MOUTH_STALL_AFTER_DESCENT_M:
            return False, 0.0
        recent = actual_depth_history[-self._SFP_MOUTH_STALL_WINDOW :]
        progress = recent[-1] - recent[0]
        return progress < self._SFP_MOUTH_STALL_PROGRESS_M, progress

    def _calc_pose(
        self,
        phase: str,
        target_transform: Transform,
        xy_offset: tuple[float, float] = (0.0, 0.0),
        z_offset: float = 0.0,
        slerp_fraction: float = 1.0,
        reset_xy_integrator: bool = False,
        control_frame: str = "port",
    ) -> tuple[Pose, dict]:
        transforms = self._lookup_task_transforms()
        q_port = self._quat_to_tuple(target_transform.rotation)
        q_plug = self._quat_to_tuple(transforms["plug"].transform.rotation)

        if control_frame == "port_entrance":
            plug_in_target = transforms["plug_in_port_entrance"].transform.translation
        else:
            plug_in_target = transforms["plug_in_port"].transform.translation
        tip_xy_error = np.array(
            [
                xy_offset[0] - plug_in_target.x,
                xy_offset[1] - plug_in_target.y,
            ]
        )
        if reset_xy_integrator:
            self._tip_x_error_integrator = 0.0
            self._tip_y_error_integrator = 0.0
        else:
            self._tip_x_error_integrator = float(
                np.clip(
                    self._tip_x_error_integrator + tip_xy_error[0],
                    -self._MAX_INTEGRATOR_WINDUP,
                    self._MAX_INTEGRATOR_WINDUP,
                )
            )
            self._tip_y_error_integrator = float(
                np.clip(
                    self._tip_y_error_integrator + tip_xy_error[1],
                    -self._MAX_INTEGRATOR_WINDUP,
                    self._MAX_INTEGRATOR_WINDUP,
                )
            )

        p_gain, i_gain = self._xy_control_gains(phase)
        local_tip_correction_xy = np.array(
            [
                p_gain * tip_xy_error[0] + i_gain * self._tip_x_error_integrator,
                p_gain * tip_xy_error[1] + i_gain * self._tip_y_error_integrator,
            ]
        )
        local_tip_translation = np.array(
            [
                local_tip_correction_xy[0],
                local_tip_correction_xy[1],
                self._signed_tip_depth_offset(z_offset),
            ]
        )
        q_tip_target = quaternion_slerp(q_plug, q_port, slerp_fraction)

        target_mat = self._transform_to_matrix(target_transform)
        desired_tip_pos = target_mat[:3, 3] + target_mat[:3, :3] @ local_tip_translation
        desired_tip_mat = np.eye(4)
        desired_tip_mat[:3, :3] = self._quat_to_rotmat(q_tip_target)
        desired_tip_mat[:3, 3] = desired_tip_pos

        base_tcp_live = self._transform_to_matrix(transforms["gripper"].transform)
        base_tip_live = self._transform_to_matrix(transforms["plug"].transform)
        tcp_tip_live = np.linalg.inv(base_tcp_live) @ base_tip_live
        desired_tcp_mat = desired_tip_mat @ np.linalg.inv(tcp_tip_live)
        live_tcp_desired_tip = np.linalg.inv(base_tcp_live) @ desired_tip_mat
        tcp_tip_quat = self._rotmat_to_quat(tcp_tip_live[:3, :3])

        base_port_live = self._transform_to_matrix(transforms["port"].transform)
        desired_tip_in_port = np.linalg.inv(base_port_live) @ desired_tip_mat
        actual_tip_in_port = np.linalg.inv(base_port_live) @ base_tip_live

        ati_tip_live = None
        if transforms["ati_tool"] is not None:
            base_ati_live = self._transform_to_matrix(transforms["ati_tool"].transform)
            ati_tip_live = np.linalg.inv(base_ati_live) @ base_tip_live

        q_plug_inv = (-q_plug[0], q_plug[1], q_plug[2], q_plug[3])
        q_diff = quaternion_multiply(q_port, q_plug_inv)
        q_tcp_live = self._quat_to_tuple(transforms["gripper"].transform.rotation)
        q_old_tcp_target = quaternion_multiply(q_diff, q_tcp_live)
        q_old_tcp_target = quaternion_slerp(q_tcp_live, q_old_tcp_target, slerp_fraction)
        tip_tcp_offset_z = (
            transforms["gripper"].transform.translation.z
            - transforms["plug"].transform.translation.z
        )
        old_tcp_target_pos = np.array(
            [
                target_transform.translation.x,
                target_transform.translation.y,
                target_transform.translation.z + z_offset + tip_tcp_offset_z,
            ]
        )
        old_tcp_target_pos[:2] += target_mat[:2, :2] @ local_tip_correction_xy
        old_tcp_target_mat = np.eye(4)
        old_tcp_target_mat[:3, :3] = self._quat_to_rotmat(q_old_tcp_target)
        old_tcp_target_mat[:3, 3] = old_tcp_target_pos

        tcp_tip_start_delta = None
        if self._attempt_tcp_tip_start is not None:
            tcp_tip_start_quat = self._rotmat_to_quat(self._attempt_tcp_tip_start[:3, :3])
            tcp_tip_start_delta = {
                "translation_norm_m": float(
                    np.linalg.norm(tcp_tip_live[:3, 3] - self._attempt_tcp_tip_start[:3, 3])
                ),
                "orientation_error_rad": self._orientation_distance(
                    tcp_tip_quat, tcp_tip_start_quat
                ),
            }

        pose = self._matrix_to_pose(desired_tcp_mat)
        debug = {
            "tip_xy_error_m": [float(tip_xy_error[0]), float(tip_xy_error[1])],
            "integrator": [
                self._tip_x_error_integrator,
                self._tip_y_error_integrator,
            ],
            "control_frame": control_frame,
            "gripper_pose": self._transform_to_dict(transforms["gripper"].transform),
            "plug_pose": self._transform_to_dict(transforms["plug"].transform),
            "base_T_tcp": self._transform_to_dict(transforms["gripper"].transform),
            "base_T_tip": self._transform_to_dict(transforms["plug"].transform),
            "base_T_ati_tool": (
                self._transform_to_dict(transforms["ati_tool"].transform)
                if transforms["ati_tool"] is not None
                else None
            ),
            "ati_tool_available": transforms["ati_tool"] is not None,
            "desired_tip_pose": self._pose_to_dict(self._matrix_to_pose(desired_tip_mat)),
            "tcp_T_tip": self._matrix_to_transform_dict(tcp_tip_live),
            "ati_T_tip": (
                self._matrix_to_transform_dict(ati_tip_live)
                if ati_tip_live is not None
                else None
            ),
            "live_tcp_to_tip": self._matrix_to_transform_dict(tcp_tip_live),
            "live_tcp_T_desired_tip": self._matrix_to_transform_dict(live_tcp_desired_tip),
            "T_tcp_tip_start": (
                self._matrix_to_transform_dict(self._attempt_tcp_tip_start)
                if self._attempt_tcp_tip_start is not None
                else None
            ),
            "tcp_tip_start_delta": tcp_tip_start_delta,
            "old_style_tcp_target_pose": self._pose_to_dict(
                self._matrix_to_pose(old_tcp_target_mat)
            ),
            "new_minus_old_tcp_target_xyz_m": [
                float(v) for v in (desired_tcp_mat[:3, 3] - old_tcp_target_mat[:3, 3])
            ],
            "new_minus_old_tcp_target_orientation_error_rad": self._orientation_distance(
                self._rotmat_to_quat(desired_tcp_mat[:3, :3]),
                self._rotmat_to_quat(old_tcp_target_mat[:3, :3]),
            ),
            "desired_tip_in_port_xyz_m": [
                float(desired_tip_in_port[0, 3]),
                float(desired_tip_in_port[1, 3]),
                float(desired_tip_in_port[2, 3]),
            ],
            "actual_tip_in_port_xyz_m": [
                float(actual_tip_in_port[0, 3]),
                float(actual_tip_in_port[1, 3]),
                float(actual_tip_in_port[2, 3]),
            ],
            "tip_pose_error_in_port_xyz_m": [
                float(v)
                for v in (desired_tip_in_port[:3, 3] - actual_tip_in_port[:3, 3])
            ],
        }
        return pose, debug

    def _orientation_distance(self, q1: QuaternionTuple, q2: QuaternionTuple) -> float:
        dot = sum(a * b for a, b in zip(q1, q2))
        dot = max(-1.0, min(1.0, abs(dot)))
        return 2.0 * math.acos(dot)

    def _force_metrics(self, obs: Observation) -> dict:
        raw_force = obs.wrist_wrench.wrench.force
        tare_force = obs.controller_state.fts_tare_offset.wrench.force
        raw_force_xyz = {
            "x": float(raw_force.x),
            "y": float(raw_force.y),
            "z": float(raw_force.z),
        }
        tare_force_xyz = {
            "x": float(tare_force.x),
            "y": float(tare_force.y),
            "z": float(tare_force.z),
        }
        tared_force_xyz = {
            "x": raw_force_xyz["x"] - tare_force_xyz["x"],
            "y": raw_force_xyz["y"] - tare_force_xyz["y"],
            "z": raw_force_xyz["z"] - tare_force_xyz["z"],
        }
        return {
            "raw_force_xyz_n": raw_force_xyz,
            "raw_force_norm_n": float(np.linalg.norm(list(raw_force_xyz.values()))),
            "tare_force_xyz_n": tare_force_xyz,
            "tared_force_xyz_n": tared_force_xyz,
            "tared_force_norm_n": float(np.linalg.norm(list(tared_force_xyz.values()))),
        }

    def _current_controller_metrics(self, obs: Observation | None) -> dict:
        if obs is None:
            return {}
        error = list(obs.controller_state.tcp_error)
        return {
            **self._force_metrics(obs),
            "tcp_error_norm_m": float(np.linalg.norm(error[:3])),
        }

    def _current_pose_error(
        self,
        target_transform: Transform,
        z_offset: float,
        xy_offset: tuple[float, float],
        obs: Observation | None,
    ) -> dict:
        transforms = self._lookup_task_transforms()
        plug = transforms["plug"].transform
        plug_in_port = transforms["plug_in_port"].transform.translation
        plug_in_port_entrance = transforms["plug_in_port_entrance"].transform.translation
        plug_pos = np.array([plug.translation.x, plug.translation.y, plug.translation.z])
        q_plug = self._quat_to_tuple(plug.rotation)
        q_target = self._quat_to_tuple(target_transform.rotation)
        target_pos = self._transform_to_matrix(target_transform)
        target_pos = target_pos[:3, 3] + target_pos[:3, :3] @ np.array(
            [xy_offset[0], xy_offset[1], self._signed_tip_depth_offset(z_offset)]
        )
        return {
            "plug_target_distance_m": float(np.linalg.norm(target_pos - plug_pos)),
            "plug_xy_distance_m": float(np.linalg.norm(target_pos[:2] - plug_pos[:2])),
            "plug_orientation_error_rad": self._orientation_distance(q_plug, q_target),
            "port_centerline_distance_m": float(
                np.linalg.norm([plug_in_port.x, plug_in_port.y])
            ),
            "port_frame_error_xyz_m": [
                float(plug_in_port.x),
                float(plug_in_port.y),
                float(plug_in_port.z),
            ],
            "entrance_frame_error_xyz_m": [
                float(plug_in_port_entrance.x),
                float(plug_in_port_entrance.y),
                float(plug_in_port_entrance.z),
            ],
            "entrance_plane_offset_m": float(plug_in_port_entrance.z),
            "desired_tip_in_port_xyz_m": [
                float(xy_offset[0]),
                float(xy_offset[1]),
                float(self._signed_tip_depth_offset(z_offset)),
            ],
            "actual_tip_in_port_xyz_m": [
                float(plug_in_port.x),
                float(plug_in_port.y),
                float(plug_in_port.z),
            ],
            "tip_pose_error_in_port_xyz_m": [
                float(xy_offset[0] - plug_in_port.x),
                float(xy_offset[1] - plug_in_port.y),
                float(self._signed_tip_depth_offset(z_offset) - plug_in_port.z),
            ],
            **self._current_controller_metrics(obs),
        }

    def _phase_gate(self, phase: str, metrics: dict) -> tuple[bool, list[str]]:
        gate_phase = {
            "insert_backoff": "approach",
            "insert_recenter": "pre_align",
        }.get(phase, phase)
        reasons = []
        centerline = metrics.get("port_centerline_distance_m", float("inf"))
        orient = metrics.get("plug_orientation_error_rad", float("inf"))
        tcp_error = metrics.get("tcp_error_norm_m", float("inf"))
        plug_target = metrics.get("plug_target_distance_m", float("inf"))
        port_xyz = metrics.get("port_frame_error_xyz_m", [float("inf")] * 3)

        if gate_phase == "approach":
            if plug_target > 0.03:
                reasons.append(f"plug_target_distance_m={plug_target:.4f} > 0.0300")
            if centerline > 0.015:
                reasons.append(f"port_centerline_distance_m={centerline:.4f} > 0.0150")
            if orient > 0.10:
                reasons.append(f"plug_orientation_error_rad={orient:.4f} > 0.1000")
            if tcp_error > 0.03:
                reasons.append(f"tcp_error_norm_m={tcp_error:.4f} > 0.0300")
        elif gate_phase == "pre_align":
            if plug_target > 0.02:
                reasons.append(f"plug_target_distance_m={plug_target:.4f} > 0.0200")
            if centerline > 0.0045:
                reasons.append(f"port_centerline_distance_m={centerline:.4f} > 0.0045")
            if abs(port_xyz[0]) > 0.0045:
                reasons.append(f"port_frame_error_x={port_xyz[0]:.4f} exceeds 0.0045")
            if abs(port_xyz[1]) > 0.0045:
                reasons.append(f"port_frame_error_y={port_xyz[1]:.4f} exceeds 0.0045")
            if orient > 0.07:
                reasons.append(f"plug_orientation_error_rad={orient:.4f} > 0.0700")
            if tcp_error > 0.025:
                reasons.append(f"tcp_error_norm_m={tcp_error:.4f} > 0.0250")
        elif gate_phase == "insert_continue":
            if centerline > 0.005:
                reasons.append(f"port_centerline_distance_m={centerline:.4f} > 0.0050")
            if abs(port_xyz[0]) > 0.005:
                reasons.append(f"port_frame_error_x={port_xyz[0]:.4f} exceeds 0.0050")
            if abs(port_xyz[1]) > 0.005:
                reasons.append(f"port_frame_error_y={port_xyz[1]:.4f} exceeds 0.0050")
            if orient > 0.10:
                reasons.append(f"plug_orientation_error_rad={orient:.4f} > 0.1000")
            if tcp_error > self._TCP_ERROR_ABORT_M:
                reasons.append(
                    f"tcp_error_norm_m={tcp_error:.4f} > {self._TCP_ERROR_ABORT_M:.4f}"
                )
        return len(reasons) == 0, reasons

    def _phase_gate_samples_required(self, phase: str) -> int:
        gate_phase = {
            "insert_backoff": "approach",
            "insert_recenter": "pre_align",
        }.get(phase, phase)
        if gate_phase == "approach":
            return self._APPROACH_GATE_SAMPLES
        if gate_phase == "pre_align":
            return self._PREALIGN_GATE_SAMPLES
        return 1

    def _insert_force_abort_threshold(self, metrics: dict) -> float:
        return self._INSERT_FORCE_ABORT_THRESHOLD_N

    def _should_abort_insert(
        self, metrics: dict, consecutive_force_violations: int
    ) -> tuple[bool, str]:
        if metrics.get("tcp_error_norm_m", 0.0) >= self._TCP_ERROR_ABORT_M:
            return (
                True,
                "Insertion aborted due to tracking error"
                f" (limit {self._TCP_ERROR_ABORT_M:.3f} m).",
            )

        force_threshold = self._insert_force_abort_threshold(metrics)
        if (
            metrics.get("tared_force_norm_n", 0.0) >= force_threshold
            and consecutive_force_violations >= self._FORCE_ABORT_CONSECUTIVE_SAMPLES
        ):
            return (
                True,
                f"Insertion aborted after sustained force above {force_threshold:.1f} N.",
            )
        return False, ""

    def _impedance_profile(self, phase: str) -> tuple[np.ndarray, np.ndarray]:
        if phase in {"insert", "insert_backoff", "insert_recenter"}:
            return (
                np.diag([45.0, 45.0, 35.0, 25.0, 25.0, 25.0]).flatten(),
                np.diag([85.0, 85.0, 80.0, 35.0, 35.0, 35.0]).flatten(),
            )
        if phase == "pre_align":
            return (
                np.diag([60.0, 60.0, 45.0, 35.0, 35.0, 35.0]).flatten(),
                np.diag([75.0, 75.0, 70.0, 30.0, 30.0, 30.0]).flatten(),
            )
        return (
            np.diag([90.0, 90.0, 90.0, 50.0, 50.0, 50.0]).flatten(),
            np.diag([50.0, 50.0, 50.0, 20.0, 20.0, 20.0]).flatten(),
        )

    def _target_namespace_matches(self, namespace: str) -> bool:
        if not namespace:
            return False
        tokens = [token for token in namespace.split("/") if token]
        return (
            len(tokens) >= 2
            and tokens[0] == self._task.target_module_name
            and tokens[1] == self._task.port_name
        )

    def _verify_success(self) -> VerificationResult:
        event_namespace = self._get_insertion_event()
        if self._target_namespace_matches(event_namespace):
            return VerificationResult(
                success=True,
                reason="Correct insertion event observed.",
                used_event=True,
                used_geometry=False,
                port_namespace=event_namespace,
            )
        if event_namespace:
            return VerificationResult(
                success=False,
                reason="Insertion event indicates wrong port.",
                used_event=True,
                used_geometry=False,
                port_namespace=event_namespace,
            )

        transforms = self._lookup_task_transforms()
        plug = transforms["plug"].transform.translation
        port = transforms["port"].transform.translation
        dist = float(
            np.linalg.norm(
                [
                    plug.x - port.x,
                    plug.y - port.y,
                    plug.z - port.z,
                ]
            )
        )
        if dist <= self._GEOMETRY_SUCCESS_DISTANCE_M:
            return VerificationResult(
                success=True,
                reason="Plug-port geometry indicates insertion success.",
                used_event=False,
                used_geometry=True,
                plug_port_distance_m=dist,
            )
        return VerificationResult(
            success=False,
            reason="No matching insertion event and geometry threshold not met.",
            used_event=False,
            used_geometry=True,
            plug_port_distance_m=dist,
        )

    def _log_step(
        self,
        phase: str,
        obs: Observation | None,
        commanded_pose: Pose,
        debug: dict,
        extra: dict | None = None,
    ) -> None:
        controller_state = obs.controller_state if obs is not None else None
        joint_positions = list(obs.joint_states.position) if obs is not None else []
        step = {
            "time_sec": float(self.time_now().nanoseconds) / 1e9,
            "phase": phase,
            "command_pose": self._pose_to_dict(commanded_pose),
            "task_id": self._task.id,
            "task": {
                "cable_type": self._task.cable_type,
                "plug_type": self._task.plug_type,
                "plug_name": self._task.plug_name,
                "port_type": self._task.port_type,
                "port_name": self._task.port_name,
                "target_module_name": self._task.target_module_name,
            },
            "debug": debug,
            "event_namespace": self._get_insertion_event(),
            "joint_positions": joint_positions,
        }
        if controller_state is not None:
            step["controller_state"] = {
                "tcp_pose": self._pose_to_dict(controller_state.tcp_pose),
                "reference_tcp_pose": self._pose_to_dict(controller_state.reference_tcp_pose),
                "tcp_velocity": self._twist_to_dict(controller_state.tcp_velocity),
                "tcp_error": list(controller_state.tcp_error),
            }
            if obs is not None:
                step["wrist_wrench"] = {
                    "force": self._point_to_dict(obs.wrist_wrench.wrench.force),
                    "torque": self._point_to_dict(obs.wrist_wrench.wrench.torque),
                }
                step["fts_tare_offset"] = {
                    "force": self._point_to_dict(
                        obs.controller_state.fts_tare_offset.wrench.force
                    ),
                    "torque": self._point_to_dict(
                        obs.controller_state.fts_tare_offset.wrench.torque
                    ),
                }
            if self._LOG_IMAGES:
                step["images"] = {
                    "left": self._image_meta(obs.left_image),
                    "center": self._image_meta(obs.center_image),
                    "right": self._image_meta(obs.right_image),
                }
        if extra:
            step.update(extra)
        self._rollout_logger.log_step(step)

    @staticmethod
    def _image_meta(image) -> dict:
        return {
            "width": image.width,
            "height": image.height,
            "encoding": image.encoding,
            "step": image.step,
            "byte_length": len(image.data),
        }

    def _command_pose(
        self,
        phase: str,
        move_robot: MoveRobotCallback,
        get_observation: GetObservationCallback,
        target_transform: Transform,
        z_offset: float,
        xy_offset: tuple[float, float],
        slerp_fraction: float,
        reset_xy_integrator: bool = False,
        extra: dict | None = None,
        control_frame: str = "port",
        metric_overrides: dict | None = None,
    ) -> dict:
        pose, debug = self._calc_pose(
            phase=phase,
            target_transform=target_transform,
            xy_offset=xy_offset,
            z_offset=z_offset,
            slerp_fraction=slerp_fraction,
            reset_xy_integrator=reset_xy_integrator,
            control_frame=control_frame,
        )
        stiffness, damping = self._impedance_profile(phase)
        motion_update = MotionUpdate(
            header=Header(
                frame_id="base_link",
                stamp=self.get_clock().now().to_msg(),
            ),
            pose=pose,
            target_stiffness=stiffness,
            target_damping=damping,
            feedforward_wrench_at_tip=Wrench(
                force=Vector3(x=0.0, y=0.0, z=0.0),
                torque=Vector3(x=0.0, y=0.0, z=0.0),
            ),
            wrench_feedback_gains_at_tip=[0.5, 0.5, 0.5, 0.0, 0.0, 0.0],
            trajectory_generation_mode=TrajectoryGenerationMode(
                mode=TrajectoryGenerationMode.MODE_POSITION,
            ),
        )
        move_robot(motion_update=motion_update)
        obs = get_observation()
        metrics = self._current_pose_error(target_transform, z_offset, xy_offset, obs)
        if obs is not None:
            commanded_tcp_xyz = np.array([pose.position.x, pose.position.y, pose.position.z])
            live_tcp_pose = obs.controller_state.tcp_pose
            live_tcp_xyz = np.array(
                [live_tcp_pose.position.x, live_tcp_pose.position.y, live_tcp_pose.position.z]
            )
            reference_tcp_pose = obs.controller_state.reference_tcp_pose
            reference_tcp_xyz = np.array(
                [
                    reference_tcp_pose.position.x,
                    reference_tcp_pose.position.y,
                    reference_tcp_pose.position.z,
                ]
            )
            debug["commanded_tcp_minus_live_tcp_xyz_m"] = [
                float(v) for v in (commanded_tcp_xyz - live_tcp_xyz)
            ]
            debug["commanded_tcp_minus_reference_tcp_xyz_m"] = [
                float(v) for v in (commanded_tcp_xyz - reference_tcp_xyz)
            ]
        if metric_overrides:
            metrics.update(metric_overrides)
        metrics["force_abort_threshold_n"] = self._insert_force_abort_threshold(metrics)
        gate_phase = "insert_continue" if phase == "insert" else phase
        gate_passed, gate_reasons = self._phase_gate(gate_phase, metrics)
        debug["metrics"] = metrics
        debug["gate"] = {
            "phase": gate_phase,
            "passed": gate_passed,
            "reasons": gate_reasons,
        }
        self._log_step(phase, obs, pose, debug, extra=extra)
        return metrics

    def _drive_until_ready(
        self,
        phase: str,
        move_robot: MoveRobotCallback,
        get_observation: GetObservationCallback,
        target_transform: Transform,
        z_offset: float,
        xy_offset: tuple[float, float],
        timeout_sec: float,
        position_tolerance_m: float,
        send_feedback: SendFeedbackCallback,
        control_frame: str,
    ) -> bool:
        start = self.time_now()
        deadline = start + Duration(seconds=timeout_sec)
        stable_samples = 0
        required_samples = self._phase_gate_samples_required(phase)
        while self.time_now() < deadline:
            elapsed = (self.time_now() - start).nanoseconds / 1e9
            slerp_fraction = max(0.2, min(1.0, elapsed / max(timeout_sec * 0.5, 1e-6)))
            try:
                metrics = self._command_pose(
                    phase=phase,
                    move_robot=move_robot,
                    get_observation=get_observation,
                    target_transform=target_transform,
                    z_offset=z_offset,
                    xy_offset=xy_offset,
                    slerp_fraction=slerp_fraction,
                    reset_xy_integrator=(elapsed < self._CONTROL_DT_SEC),
                    control_frame=control_frame,
                )
            except TransformException as ex:
                self.get_logger().warn(f"{phase} TF lookup failed: {ex}")
                self.sleep_for(self._CONTROL_DT_SEC)
                continue

            gate_passed, gate_reasons = self._phase_gate(phase, metrics)
            if gate_passed:
                stable_samples += 1
            else:
                stable_samples = 0
            gate_reason = gate_reasons[0] if gate_reasons else "stable"
            send_feedback(
                f"{phase}: stable={stable_samples}/{required_samples} centerline={metrics.get('port_centerline_distance_m', -1.0):.4f} reason={gate_reason}"
            )
            if stable_samples >= required_samples:
                return True
            self.sleep_for(self._CONTROL_DT_SEC)
        return False

    def _run_insert_mouth_search(
        self,
        attempt_index: int,
        move_robot: MoveRobotCallback,
        get_observation: GetObservationCallback,
        target_transform: Transform,
        z_offset: float,
        base_xy_offset: tuple[float, float],
        baseline_depth: float,
        baseline_metrics: dict,
        send_feedback: SendFeedbackCallback,
    ) -> tuple[bool, tuple[float, float], dict | None]:
        best_offset = base_xy_offset
        best_metrics = None
        best_depth_gain = 0.0
        best_secondary = float("inf")

        for delta_xy in self._SFP_MOUTH_SEARCH_OFFSETS:
            candidate_xy = (
                base_xy_offset[0] + delta_xy[0],
                base_xy_offset[1] + delta_xy[1],
            )
            try:
                candidate_metrics = self._command_pose(
                    phase="insert",
                    move_robot=move_robot,
                    get_observation=get_observation,
                    target_transform=target_transform,
                    z_offset=z_offset,
                    xy_offset=candidate_xy,
                    slerp_fraction=1.0,
                    extra={
                        "attempt_index": attempt_index,
                        "insert_mode": "mouth_search",
                        "stalled_at_mouth": True,
                        "search_offset_xy_m": [float(delta_xy[0]), float(delta_xy[1])],
                        "search_found_better_candidate": False,
                    },
                    control_frame="port",
                )
            except TransformException as ex:
                self.get_logger().warn(f"Insert mouth-search TF lookup failed: {ex}")
                continue

            candidate_depth = self._actual_tip_depth(candidate_metrics)
            depth_gain = candidate_depth - baseline_depth
            secondary = (
                candidate_metrics.get("port_centerline_distance_m", float("inf"))
                + candidate_metrics.get("tcp_error_norm_m", float("inf"))
            )

            if (
                depth_gain > best_depth_gain
                or (
                    depth_gain >= self._SFP_MOUTH_STALL_PROGRESS_M
                    and secondary < best_secondary
                )
            ):
                best_depth_gain = depth_gain
                best_secondary = secondary
                best_offset = candidate_xy
                best_metrics = candidate_metrics

        found_better = best_metrics is not None and best_depth_gain >= self._SFP_MOUTH_STALL_PROGRESS_M
        if found_better:
            send_feedback(
                "mouth search improved depth "
                f"by {best_depth_gain:.4f} m using offset "
                f"({best_offset[0]:.4f}, {best_offset[1]:.4f})"
            )
        return found_better, best_offset, best_metrics

    def _run_insertion_attempt(
        self,
        attempt_index: int,
        move_robot: MoveRobotCallback,
        get_observation: GetObservationCallback,
        send_feedback: SendFeedbackCallback,
    ) -> tuple[bool, str]:
        xy_offset = self._RETRY_OFFSETS[min(attempt_index, len(self._RETRY_OFFSETS) - 1)]
        active_xy_offset = xy_offset
        transforms = self._lookup_task_transforms()
        self._attempt_tcp_tip_start = (
            np.linalg.inv(self._transform_to_matrix(transforms["gripper"].transform))
            @ self._transform_to_matrix(transforms["plug"].transform)
        )

        if not self._drive_until_ready(
            phase="approach",
            move_robot=move_robot,
            get_observation=get_observation,
            target_transform=transforms["port"].transform,
            z_offset=self._APPROACH_Z_OFFSET_M,
            xy_offset=active_xy_offset,
            timeout_sec=self._APPROACH_TIMEOUT_SEC,
            position_tolerance_m=self._APPROACH_POSITION_TOLERANCE_M,
            send_feedback=send_feedback,
            control_frame="port",
        ):
            return False, "Failed to reach approach pose."

        transforms = self._lookup_task_transforms()
        if not self._drive_until_ready(
            phase="pre_align",
            move_robot=move_robot,
            get_observation=get_observation,
            target_transform=transforms["port"].transform,
            z_offset=self._PRE_INSERT_Z_OFFSET_M,
            xy_offset=active_xy_offset,
            timeout_sec=self._PREALIGN_TIMEOUT_SEC,
            position_tolerance_m=self._PREALIGN_POSITION_TOLERANCE_M,
            send_feedback=send_feedback,
            control_frame="port",
        ):
            return False, "Failed to reach pre-insert pose."

        z_offset = self._PRE_INSERT_Z_OFFSET_M
        start = self.time_now()
        deadline = start + Duration(seconds=self._INSERT_TIMEOUT_SEC)
        consecutive_force_violations = 0
        recenter_count = 0
        actual_depth_history: list[float] = []
        while self.time_now() < deadline and z_offset >= self._MAX_INSERTION_DEPTH_M:
            transforms = self._lookup_task_transforms()
            insert_elapsed_sec = (self.time_now() - start).nanoseconds / 1e9
            insert_mode = "normal_descend"
            actual_depth_progress = 0.0
            stalled_at_mouth = False
            search_offset_xy_m = [0.0, 0.0]
            search_found_better_candidate = False
            try:
                metrics = self._command_pose(
                    phase="insert",
                    move_robot=move_robot,
                    get_observation=get_observation,
                    target_transform=transforms["port"].transform,
                    z_offset=z_offset,
                    xy_offset=active_xy_offset,
                    slerp_fraction=1.0,
                    extra={
                        "attempt_index": attempt_index,
                        "insert_elapsed_sec": insert_elapsed_sec,
                        "insert_z_offset_m": z_offset,
                        "recenter_count": recenter_count,
                        "insert_mode": insert_mode,
                        "actual_depth_progress_m": actual_depth_progress,
                        "stalled_at_mouth": stalled_at_mouth,
                        "search_offset_xy_m": search_offset_xy_m,
                        "search_found_better_candidate": search_found_better_candidate,
                    },
                    control_frame="port",
                    metric_overrides={"insert_elapsed_sec": insert_elapsed_sec},
                )
            except TransformException as ex:
                self.get_logger().warn(f"Insert TF lookup failed: {ex}")
                self.sleep_for(self._CONTROL_DT_SEC)
                continue

            verification = self._verify_success()
            if verification.success:
                return True, verification.reason
            if verification.used_event and not verification.success:
                return False, verification.reason

            current_actual_depth = self._actual_tip_depth(metrics)
            previous_actual_depth = (
                actual_depth_history[-1]
                if actual_depth_history
                else current_actual_depth
            )
            actual_depth_progress = current_actual_depth - previous_actual_depth
            actual_depth_history.append(current_actual_depth)
            stalled_at_mouth, window_depth_progress = self._is_insert_depth_stalled(
                actual_depth_history, z_offset
            )

            if metrics.get("tared_force_norm_n", 0.0) >= metrics.get(
                "force_abort_threshold_n", 0.0
            ):
                consecutive_force_violations += 1
            else:
                consecutive_force_violations = 0

            search_failure_reason = ""
            if stalled_at_mouth:
                insert_mode = "mouth_search"
                found_better, best_offset, best_metrics = self._run_insert_mouth_search(
                    attempt_index=attempt_index,
                    move_robot=move_robot,
                    get_observation=get_observation,
                    target_transform=transforms["port"].transform,
                    z_offset=z_offset,
                    base_xy_offset=active_xy_offset,
                    baseline_depth=current_actual_depth,
                    baseline_metrics=metrics,
                    send_feedback=send_feedback,
                )
                search_found_better_candidate = found_better
                search_offset_xy_m = [
                    float(best_offset[0] - active_xy_offset[0]),
                    float(best_offset[1] - active_xy_offset[1]),
                ]
                if found_better and best_metrics is not None:
                    active_xy_offset = best_offset
                    best_depth = self._actual_tip_depth(best_metrics)
                    actual_depth_progress = best_depth - current_actual_depth
                    actual_depth_history[-1] = best_depth
                    metrics = best_metrics
                else:
                    search_failure_reason = (
                        "Insert mouth search failed to improve actual tip depth."
                    )

            continue_insert, continue_reasons = self._phase_gate(
                "insert_continue", metrics
            )
            should_abort, abort_reason = self._should_abort_insert(
                metrics, consecutive_force_violations
            )
            if search_failure_reason or not continue_insert or should_abort:
                recovery_reason = (
                    search_failure_reason or abort_reason or "; ".join(continue_reasons)
                )
                if recenter_count >= self._MAX_INSERT_RECENTERS:
                    return False, recovery_reason

                send_feedback(
                    "insert recovery "
                    f"{recenter_count + 1}: reason={recovery_reason}"
                )
                try:
                    transforms = self._lookup_task_transforms()
                    backoff_ok = self._drive_until_ready(
                        phase="insert_backoff",
                        move_robot=move_robot,
                        get_observation=get_observation,
                        target_transform=transforms["port"].transform,
                        z_offset=self._INSERT_BACKOFF_Z_OFFSET_M,
                        xy_offset=(0.0, 0.0),
                        timeout_sec=2.0,
                        position_tolerance_m=self._APPROACH_POSITION_TOLERANCE_M,
                        send_feedback=send_feedback,
                        control_frame="port",
                    )
                    if not backoff_ok:
                        return False, f"Insert recovery backoff failed: {recovery_reason}"

                    recenter_ok = self._drive_until_ready(
                        phase="insert_recenter",
                        move_robot=move_robot,
                        get_observation=get_observation,
                        target_transform=transforms["port"].transform,
                        z_offset=self._PRE_INSERT_Z_OFFSET_M,
                        xy_offset=(0.0, 0.0),
                        timeout_sec=2.0,
                        position_tolerance_m=self._PREALIGN_POSITION_TOLERANCE_M,
                        send_feedback=send_feedback,
                        control_frame="port",
                    )
                    if not recenter_ok:
                        return False, f"Insert recovery recenter failed: {recovery_reason}"
                except TransformException as ex:
                    self.get_logger().warn(f"Insert recovery TF lookup failed: {ex}")
                recenter_count += 1
                consecutive_force_violations = 0
                active_xy_offset = (0.0, 0.0)
                actual_depth_history.clear()
                self._tip_x_error_integrator = 0.0
                self._tip_y_error_integrator = 0.0
                z_offset = self._PRE_INSERT_Z_OFFSET_M
                self.sleep_for(0.1)
                continue

            send_feedback(
                "insert attempt "
                f"{attempt_index}: "
                f"mode={insert_mode} "
                f"z_offset={z_offset:.4f} "
                f"depth_progress={actual_depth_progress:.4f} "
                f"stalled={stalled_at_mouth} "
                f"search_found={search_found_better_candidate} "
                f"centerline={metrics.get('port_centerline_distance_m', -1.0):.4f} "
                f"event='{self._get_insertion_event()}'"
            )
            if stalled_at_mouth and search_found_better_candidate:
                z_offset -= self._INSERTION_STEP_M
            elif not stalled_at_mouth:
                z_offset -= self._INSERTION_STEP_M
            self.sleep_for(self._CONTROL_DT_SEC)

        return False, "Insertion attempt exhausted depth/time budget."

    def insert_cable(
        self,
        task: Task,
        get_observation: GetObservationCallback,
        move_robot: MoveRobotCallback,
        send_feedback: SendFeedbackCallback,
    ) -> bool:
        self.get_logger().info(f"TeacherPolicy.insert_cable() task: {task}")
        self._task = task
        self._tip_x_error_integrator = 0.0
        self._tip_y_error_integrator = 0.0
        self._clear_insertion_event()

        port_frame = f"task_board/{task.target_module_name}/{task.port_name}_link"
        entrance_frame = f"{port_frame}_entrance"
        plug_frame = f"{task.cable_name}/{task.plug_name}_link"
        required_frames = [
            port_frame,
            entrance_frame,
            plug_frame,
            "gripper/tcp",
        ]
        self._rollout_logger.start(
            task,
            metadata={
                "task": {
                    "id": task.id,
                    "cable_type": task.cable_type,
                    "cable_name": task.cable_name,
                    "plug_type": task.plug_type,
                    "plug_name": task.plug_name,
                    "port_type": task.port_type,
                    "port_name": task.port_name,
                    "target_module_name": task.target_module_name,
                    "time_limit_sec": int(task.time_limit),
                },
                "policy": {
                    "name": "TeacherPolicy",
                    "requires_ground_truth": True,
                    "retry_offsets": list(self._RETRY_OFFSETS),
                },
                "required_frames": required_frames,
            },
        )

        try:
            for frame in required_frames:
                if not self._wait_for_tf("base_link", frame):
                    self._rollout_logger.finish(
                        {
                            "success": False,
                            "reason": f"Missing required TF frame: {frame}",
                        }
                    )
                    return False

            attempt_results = []
            success_result = None
            for attempt_index in range(self._MAX_RETRIES):
                send_feedback(f"teacher attempt {attempt_index + 1}/{self._MAX_RETRIES}")
                ok, reason = self._run_insertion_attempt(
                    attempt_index=attempt_index,
                    move_robot=move_robot,
                    get_observation=get_observation,
                    send_feedback=send_feedback,
                )
                attempt_results.append(
                    {
                        "attempt_index": attempt_index,
                        "ok": ok,
                        "reason": reason,
                    }
                )
                if ok:
                    self.get_logger().info(f"Successful insertion on attempt {attempt_index}")
                    self.sleep_for(self._SETTLE_SEC)
                    success_result = self._verify_success()
                    if success_result.success:
                        self._rollout_logger.finish(
                            {
                                "success": True,
                                "verification": asdict(success_result),
                                "attempt_results": attempt_results,
                            }
                        )
                        return True
                else:
                    self.get_logger().warn(
                        f"Teacher attempt {attempt_index} failed: {reason}"
                    )

                try:
                    transforms = self._lookup_task_transforms()
                    self._command_pose(
                        phase="retry_backoff",
                        move_robot=move_robot,
                        get_observation=get_observation,
                        target_transform=transforms["port"].transform,
                        z_offset=self._APPROACH_Z_OFFSET_M,
                        xy_offset=(0.0, 0.0),
                        slerp_fraction=1.0,
                        reset_xy_integrator=True,
                        extra={"attempt_index": attempt_index},
                        control_frame="port",
                    )
                except TransformException as ex:
                    self.get_logger().warn(f"Retry backoff TF lookup failed: {ex}")
                self.sleep_for(0.5)

            final_result = success_result or self._verify_success()
            self._rollout_logger.finish(
                {
                    "success": final_result.success,
                    "verification": asdict(final_result),
                    "attempt_results": attempt_results,
                }
            )
            return True
        except Exception as ex:
            self._rollout_logger.finish(
                {
                    "success": False,
                    "reason": f"Teacher policy exception: {ex}",
                }
            )
            raise
