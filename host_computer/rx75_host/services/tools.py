from ..models import TOOL_ARMS, HandHealth
from ..sources.tools.arm_rs485 import BACKEND, GRIPPER_HEALTH_FIELDS
from ..sources.tools.ros_topics import ROS_TOPICS_BACKEND
from .tool_commands import ToolAction


class ToolMonitor:
    """Track independent tool feedback groups under the owning Monitor's lock."""

    def __init__(self, settings, mode, start_ns, on_event):
        self.settings = settings
        self.mode = mode
        self.start_ns = start_ns
        self.on_event = on_event
        self.samples = {device_id: {} for device_id in settings}
        self.errors = {}
        self.actions = {}
        self.checks = {}
        self.faults = {device_id: {} for device_id in settings}

    def ingest(self, sample, now):
        groups = self.samples.get(sample.device_id)
        if groups is None or not self.settings[sample.device_id]["enabled"]:
            return
        previous = groups.get(sample.group)
        if previous is not None and previous.received_ns > sample.received_ns:
            return
        groups[sample.group] = sample
        if sample.group == "health":
            self._evaluate(sample.device_id, now)
        return True

    def report_error(self, device_id, error):
        self.errors[device_id] = error

    def request_action(self, device_id, target, now, dispatch):
        if self.mode != "simulator" or device_id not in self.settings:
            raise ValueError("当前仅模拟模式支持动作自检")
        state = self.snapshot(now)[device_id]
        if state["self_check"] != "pass":
            raise ValueError("设备需通过静态自检")
        previous = self.actions.get(device_id)
        if previous is not None and previous.status in ("sent", "running"):
            raise ValueError("已有动作正在执行")
        dispatch(device_id, target)
        action = ToolAction(target, now)
        self.actions[device_id] = action
        self._event(device_id, "TOOL-ACTION", "sent", f"目标 {target}")

    def _evaluate(self, device_id, now):
        config = self.settings[device_id]
        groups = self.samples[device_id]
        timeout = config["timeout_ms"] * 1_000_000
        required = ["position"]
        if not self._uses_gripper_register_map(device_id) or any(
            field in config["registers"] for field in GRIPPER_HEALTH_FIELDS
        ):
            required.append("health")
        if config.get("force_enabled"):
            required.append("force")
        states = {}
        for name in required:
            sample = groups.get(name)
            if sample is None:
                states[name] = "waiting" if now - self.start_ns < timeout else "stale"
            else:
                states[name] = "valid" if now - sample.received_ns < timeout else "stale"
        faults = {}
        link = [states[name] for name in ("position", "health") if name in states]
        if all(state == "stale" for state in link):
            faults["TOOL-001"] = ("通信或设备反馈超时", ())
        elif "stale" in states.values():
            faults["TOOL-003"] = ("部分反馈过期", ())
        health = groups.get("health")
        if health is not None:
            device_fault = health.data.device_fault_code if isinstance(health.data, HandHealth) else None
            raw_codes = tuple(code for code in health.data.raw_codes if code)
            if device_fault:
                faults["TOOL-002"] = ("厂家上报灵巧手系统错误", (device_fault,))
            elif raw_codes:
                faults["TOOL-002"] = ("厂家设备故障，原始通道见末端页", raw_codes)
        previous = self.faults[device_id]
        for code, fault in faults.items():
            if previous.get(code) != fault:
                self._event(device_id, code, "updated" if code in previous else "raised", *fault)
        for code in previous.keys() - faults.keys():
            self._event(device_id, code, "cleared", *previous[code])
        self.faults[device_id] = faults
        return states, faults

    def _uses_gripper_register_map(self, device_id):
        return self.mode == "ros2" and device_id == "left_gripper" and self.settings[device_id]["backend"] == BACKEND

    def _event(self, device_id, code, action, detail, raw_codes=()):
        self.on_event(
            TOOL_ARMS[device_id], code, action, detail, raw_codes,
            device_id=device_id, source=self._source(device_id),
        )

    def _source(self, device_id):
        return "simulator" if self.mode == "simulator" else self.settings[device_id]["backend"]

    def snapshot(self, now):
        result = {}
        for device_id, config in self.settings.items():
            states, faults = self._evaluate(device_id, now) if config["enabled"] else ({}, {})
            if not config["enabled"]:
                status, check = "disabled", "skipped"
            elif "TOOL-001" in faults:
                status, check = "stale", "fail"
            elif faults:
                status, check = "limited", "fail"
            elif "waiting" in states.values():
                status, check = "waiting", "pending"
            elif self._source(device_id) == ROS_TOPICS_BACKEND:
                status, check = "receiving", "unverified"
            elif self._uses_gripper_register_map(device_id) and "fault_code" not in config["registers"]:
                status, check = "online", "unverified"
            else:
                status, check = "online", "pass"
            if check != self.checks.get(device_id) and check not in ("pending", "skipped"):
                self._event(device_id, "SELF-CHECK", check, "末端静态自检")
            self.checks[device_id] = check
            groups = self.samples[device_id]
            action = self.actions.get(device_id)
            if action is not None:
                previous = action.status
                action.update(now, groups.get("position"), check == "pass")
                if action.status != previous:
                    self._event(device_id, "TOOL-ACTION", action.status, f"目标 {action.target}")
            result[device_id] = {
                "arm": TOOL_ARMS[device_id], "source": self._source(device_id),
                "status": status, "self_check": check, "power_status": "unknown",
                "error": self.errors.get(device_id),
                "action": action.status if action is not None else None,
                "groups": {
                    name: {
                        "status": state, "sample": groups.get(name),
                        "age_ms": max(0, now - groups[name].received_ns) / 1e6 if name in groups else None,
                    }
                    for name, state in states.items()
                },
                "faults": [
                    {"code": code, "detail": detail, "raw_codes": raw_codes}
                    for code, (detail, raw_codes) in faults.items()
                ],
            }
        return result
