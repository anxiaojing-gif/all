# 生成双臂和末端设备的模拟反馈，供无真机时验证正常、断联和故障场景。

import math
import threading
import time

from ..models import ARMS, GripperState, HandForce, HandState, Sample, ToolHealth, ToolSample

SCENARIOS = (
    "normal", "left_offline", "right_offline", "left_joint_fault", "right_force_loss", "left_near_limit",
    "left_gripper_offline", "right_hand_offline", "right_hand_fault",
)


class SimulatorSource:
    def __init__(self, settings, on_sample, on_tool_sample=None):
        self.settings = settings
        self.on_sample = on_sample
        self.on_tool_sample = on_tool_sample
        self._tool_targets = {}
        self._tool_positions = {}
        self._tool_due = {}
        self._scenario = "normal"
        self._lock = threading.Lock()
        self._stopping = threading.Event()
        self._thread = None

    def set_scenario(self, scenario):
        if scenario not in SCENARIOS:
            raise ValueError(f"未知模拟场景 {scenario}")
        with self._lock:
            self._scenario = scenario
            for device_id in tuple(self._tool_targets):
                if scenario == f"{device_id}_offline" or (device_id == "right_hand" and scenario == "right_hand_fault"):
                    self._tool_targets.pop(device_id)

    def set_tool_target(self, device_id, target):
        config = self.settings["tools"][device_id]
        positions = (target,) if device_id == "left_gripper" else target
        expected = 1 if device_id == "left_gripper" else 6
        upper = 100 if device_id == "left_gripper" else 180
        if len(positions) != expected or any(not 0 <= value <= upper for value in positions):
            raise ValueError("模拟动作目标超出范围")
        with self._lock:
            if not config["enabled"] or self._scenario == f"{device_id}_offline" or (
                device_id == "right_hand" and self._scenario == "right_hand_fault"
            ):
                raise ValueError("模拟设备暂不可用")
            self._tool_targets[device_id] = tuple(positions)

    def start(self):
        if self._thread is not None:
            raise RuntimeError("模拟数据源已启动")
        self._stopping.clear()
        self._thread = threading.Thread(target=self._run, name="RX75 simulator")
        self._thread.start()

    def stop(self):
        self._stopping.set()
        if self._thread is not None:
            self._thread.join()
            self._thread = None

    def _run(self):
        period = 1 / self.settings["sample_hz"]
        start = time.monotonic_ns()
        deadline = time.monotonic()
        while not self._stopping.is_set():
            self._emit(time.monotonic_ns(), start)
            deadline = max(deadline + period, time.monotonic())
            self._stopping.wait(max(0, deadline - time.monotonic()))

    def _emit(self, now, start):
        with self._lock:
            scenario = self._scenario
        elapsed = (now - start) / 1e9
        for index, arm in enumerate(ARMS):
            if scenario == f"{arm}_offline":
                continue
            phase = elapsed * 1.3 + index
            arm_config = self.settings["arms"][arm]
            axes = range(len(arm_config["joint_names"]))
            target_axis = min(1, len(axes) - 1)
            angles = [0.8 * math.sin(phase + joint * 0.55) for joint in axes]
            limits = arm_config.get("limits_rad")
            if arm == "left" and scenario == "left_near_limit" and limits is not None:
                lower, upper = limits[target_axis]
                angles[target_axis] = upper - min((upper - lower) / 2, self.settings["limit_margin_rad"] / 2)
            errors = [0] * len(axes)
            if arm == "left" and scenario == "left_joint_fault":
                errors[target_axis] = 0xF001
            channels = {
                "joints": tuple(angles),
                "joint_errors": tuple(errors),
                "arm_errors": (),
                "electrical_voltage": tuple(48 + 0.1 * math.sin(phase + i) for i in axes),
                "electrical_current": tuple(320 + 50 * math.sin(phase + i) for i in axes),
                "electrical_temperature": tuple(32 + 0.3 * math.sin(phase + i) for i in axes),
            }
            if arm_config["force_enabled"] and not (arm == "right" and scenario == "right_force_loss"):
                channels["wrench"] = tuple(
                    (8 if i < 3 else 0.9) * math.sin(phase + i * 0.7) for i in range(6)
                )
            for stream, values in channels.items():
                frame = arm_config["force_frame"] if stream == "wrench" else None
                self.on_sample(Sample(arm, stream, values, now, frame=frame))
        if self.on_tool_sample is not None:
            self._emit_tools(now, elapsed, scenario)

    def _emit_tools(self, now, elapsed, scenario):
        for device_id, config in self.settings["tools"].items():
            if not config["enabled"] or scenario == f"{device_id}_offline":
                continue
            if now < self._tool_due.get(device_id, 0):
                continue
            self._tool_due[device_id] = now + round(config["poll_ms"] * 1e6)
            gripper = device_id == "left_gripper"
            idle = (55 + 30 * math.sin(elapsed),) if gripper else tuple(
                130 + 10 * math.sin(elapsed + i * 0.5) for i in range(6)
            )
            with self._lock:
                previous = self._tool_positions.get(device_id, idle)
                target = self._tool_targets.get(device_id)
                actual = idle if target is None else tuple(
                    value + max(-12, min(12, goal - value)) for value, goal in zip(previous, target)
                )
                self._tool_positions[device_id] = actual
            if gripper:
                position = GripperState(round((100 - actual[0]) * 40), actual[0])
                health = ToolHealth((0,), temperature_c=32, current_raw=100)
            else:
                position = HandState(actual)
                codes = (0, 0, 0, 2, 0, 0) if scenario == "right_hand_fault" else (0,) * 6
                health = ToolHealth(codes, axis_states=(0,) * 6)
            self.on_tool_sample(ToolSample(device_id, position, now))
            self.on_tool_sample(ToolSample(device_id, health, now))
            if not gripper and config["force_enabled"]:
                self.on_tool_sample(ToolSample(device_id, HandForce((0,) * 6), now))
