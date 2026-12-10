from dataclasses import dataclass

from ..models import GripperState, HandState


@dataclass
class ToolAction:
    target: float | tuple[float, ...]
    started_ns: int
    status: str = "sent"
    last_sample_ns: int = -1
    stable_count: int = 0

    def update(self, now, sample, ready):
        if self.status not in ("sent", "running"):
            return
        if not ready:
            self.status = "failed"
        elif now - self.started_ns >= 3_000_000_000:
            self.status = "timeout"
        elif sample is not None and sample.received_ns > max(self.started_ns, self.last_sample_ns):
            self.last_sample_ns = sample.received_ns
            actual = sample.data
            if isinstance(actual, GripperState):
                reached = actual.opening_percent is not None and abs(actual.opening_percent - self.target) <= 2
            elif isinstance(actual, HandState):
                reached = all(abs(angle - goal) <= 2 for angle, goal in zip(actual.angles_deg, self.target))
            else:
                reached = False
            self.stable_count = self.stable_count + 1 if reached else 0
            self.status = "completed" if self.stable_count >= 3 else "running"
