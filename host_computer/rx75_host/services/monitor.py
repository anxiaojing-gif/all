# 汇总双臂和末端设备的反馈，生成状态快照并记录故障事件与采集统计。

from collections import defaultdict, deque
from datetime import datetime
import math
import threading
import time

from ..models import ARMS, STREAMS, stream_size
from .diagnostics import evaluate_faults
from .recording import EventJournal, export_csv
from .self_check import self_check
from .tools import ToolMonitor


class Monitor:
    def __init__(self, mode, settings, log_path=None, clock=time.monotonic_ns):
        self.mode = mode
        self.ros2_offline = settings.get("ros2_offline", False)
        self.settings = settings
        self.clock = clock
        self._start_ns = clock()
        self._timeout_ns = settings["timeout_ms"] * 1_000_000
        self._lock = threading.Lock()
        self._samples = {}
        self._arrivals = defaultdict(lambda: deque(maxlen=512))
        self._faults = {arm: {} for arm in ARMS}
        self._checks = {arm: "pending" for arm in ARMS}
        self._events = deque(maxlen=1000)
        self._display = {device: deque(maxlen=3000) for device in (*ARMS, *settings.get("tools", {}))}
        self._last_drawn = {}
        self._journal = EventJournal(log_path) if log_path is not None else None

        self._tools = ToolMonitor(settings.get("tools", {}), mode, self._start_ns, self._event)

    def ingest_tool(self, sample):
        with self._lock:
            if self._tools.ingest(sample, self.clock()):
                self._record_arrival(sample.device_id, sample.group, sample.received_ns)

    def report_tool_error(self, device_id, error):
        with self._lock:
            self._tools.report_error(device_id, error)

    def request_tool_action(self, device_id, target, dispatch):
        with self._lock:
            self._tools.request_action(device_id, target, self.clock(), dispatch)

    def record_tool_display(self, device_id, received_ns):
        with self._lock:
            self._record_drawn(device_id, "position", received_ns, self.clock())

    def close(self):
        if self._journal is not None:
            self._journal.close()

    @property
    def recording_error(self):
        return self._journal.error if self._journal is not None else None

    def _supports_stream(self, arm, stream):
        config = self.settings["arms"][arm]
        if stream == "wrench" and not config["force_enabled"]:
            return False
        return self.mode != "ros2" or config.get("topics", {}).get(stream, True) is not None

    def ingest(self, sample):
        if sample.arm not in ARMS or sample.stream not in STREAMS:
            return
        if not self._supports_stream(sample.arm, sample.stream):
            return
        count = stream_size(sample.stream, len(self.settings["arms"][sample.arm]["joint_names"]))
        if count is not None and len(sample.values) != count:
            return
        if sample.stream in ("arm_errors", "joint_errors"):
            if any(type(value) is not int or value < 0 for value in sample.values):
                return
        elif any(type(value) not in (int, float) or not math.isfinite(value) for value in sample.values):
            return
        key = (sample.arm, sample.stream)
        with self._lock:
            prior = self._samples.get(key)
            if prior is not None and sample.received_ns < prior.received_ns:
                return
            self._samples[key] = sample
            self._record_arrival(sample.arm, sample.stream, sample.received_ns)
            changed = prior is None or prior.values != sample.values
            checks_limits = sample.stream == "joints" and self.settings["arms"][sample.arm].get("limits_rad")
            if changed and (sample.stream in ("joint_errors", "arm_errors") or checks_limits):
                self._evaluate_arm(sample.arm, self.clock())

    def _stream_state(self, arm, stream, now):
        sample = self._samples.get((arm, stream))
        if sample is not None:
            age = max(0, now - sample.received_ns)
            return {
                "values": sample.values,
                "status": "valid" if age < self._timeout_ns else "stale",
                "age_ms": age / 1_000_000,
                "received_ns": sample.received_ns,
                "source_stamp_ns": sample.source_stamp_ns,
                "frame": sample.frame,
            }
        if not self._supports_stream(arm, stream):
            status = "unsupported"
        else:
            status = "waiting" if now - self._start_ns < self._timeout_ns else "stale"
        return {
            "values": (), "status": status, "age_ms": None,
            "received_ns": None, "source_stamp_ns": None, "frame": None,
        }

    def _event(self, arm, code, action, detail, raw_codes=(), *, device_id=None, source=None):
        event = {
            "timestamp": datetime.now().astimezone().isoformat(timespec="milliseconds"),
            "arm": arm, "code": code, "action": action, "detail": detail,
            "raw_codes": raw_codes, "device_id": device_id or f"{arm}_arm",
            "source": source or ("ros2_offline" if self.ros2_offline else self.mode),
        }
        self._events.append(event)
        if self._journal is not None:
            self._journal.submit(event)

    def _evaluate_arm(self, arm, now):
        streams = {name: self._stream_state(arm, name, now) for name in STREAMS}
        settings = {**self.settings["arms"][arm], "limit_margin_rad": self.settings["limit_margin_rad"]}
        previous = self._faults[arm]
        faults = evaluate_faults(streams, settings, previous)
        for code, fault in faults.items():
            if previous.get(code) != fault:
                action = "updated" if code in previous else "raised"
                self._event(arm, code, action, fault["detail"], fault["raw_codes"])
        for code, fault in previous.items():
            if code not in faults:
                self._event(arm, code, "cleared", fault["detail"], fault["raw_codes"])
        self._faults[arm] = faults
        return streams, faults

    def _arm_snapshot(self, arm, now):
        streams, faults = self._evaluate_arm(arm, now)
        result, check_items = self_check(self.mode, streams, faults)
        if result != self._checks[arm]:
            details = {
                "pass": "模拟静态自检通过",
                "fail": "静态自检有失败项，见当前故障",
                "pending": "等待静态自检所需反馈",
                "unverified": "已收到 ROS 数据，设备采样新鲜度尚未验证",
            }
            self._event(arm, "SELF-CHECK", result, details[result])
            self._checks[arm] = result

        status = streams["joints"]["status"]
        if status == "valid":
            status = "online" if self.mode == "simulator" else "receiving"
        return {
            "status": status, "self_check": result, "streams": streams,
            "self_check_items": check_items,
            "faults": [fault.copy() for fault in faults.values()],
            "power_status": "unknown",
        }

    def snapshot(self):
        with self._lock:
            now = self.clock()
            return {
                "mode": self.mode,
                "ros2_offline": self.ros2_offline,
                "arms": {arm: self._arm_snapshot(arm, now) for arm in ARMS},
                "tools": self._tools.snapshot(now),
                "events": [event.copy() for event in self._events],
                "recording_error": self.recording_error,
            }

    def record_display(self, snapshot):
        with self._lock:
            now = self.clock()
            for arm, state in snapshot["arms"].items():
                for stream, data in state["streams"].items():
                    stamp = data["received_ns"]
                    if data["status"] == "valid" and stamp is not None:
                        self._record_drawn(arm, stream, stamp, now)

    def _record_drawn(self, device_id, stream, stamp, now):
        key = (device_id, stream)
        if stamp > self._last_drawn.get(key, -1):
            self._last_drawn[key] = stamp
            self._display[device_id].append(max(0, now - stamp) / 1_000_000)

    def _record_arrival(self, device_id, stream, stamp):
        recent = self._arrivals[device_id, stream]
        if not recent or stamp > recent[-1]:
            recent.append(stamp)

    def receive_rates(self):
        """Estimate channel receive rates from the latest two seconds of accepted messages."""
        with self._lock:
            cutoff = self.clock() - 2_000_000_000
            rates = {}
            for (device_id, stream), recent in self._arrivals.items():
                while recent and recent[0] < cutoff:
                    recent.popleft()
                if len(recent) > 1:
                    rates.setdefault(device_id, {})[stream] = (len(recent) - 1) * 1e9 / (recent[-1] - recent[0])
            return rates

    def display_statistics(self):
        with self._lock:
            result = {}
            for arm, history in self._display.items():
                values = sorted(history)
                size = len(values)
                if size:
                    result[arm] = {
                        "count": size, "max_ms": values[-1],
                        "p95_ms": values[math.ceil(size * 0.95) - 1],
                        "p99_ms": values[math.ceil(size * 0.99) - 1],
                        "at_least_100_ms": sum(value >= 100 for value in values),
                    }
            return result

    def export_events(self, path):
        with self._lock:
            events = list(self._events)
        export_csv(path, events)
