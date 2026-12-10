from dataclasses import dataclass

ARMS = ("left", "right")
STREAMS = (
    "joints", "wrench", "joint_errors", "arm_errors",
    "electrical_voltage", "electrical_current", "electrical_temperature",
)


def stream_size(stream, dof):
    return {"wrench": 6, "arm_errors": None}.get(stream, dof)


@dataclass(frozen=True)
class Sample:
    arm: str
    stream: str
    values: tuple[float | int, ...]
    received_ns: int
    source_stamp_ns: int | None = None
    frame: str | None = None


TOOL_LABELS = {"left_gripper": "左夹爪", "right_hand": "右灵巧手"}
TOOL_ARMS = {"left_gripper": "left", "right_hand": "right"}
HAND_AXES = ("小指", "无名指", "中指", "食指", "拇指弯曲", "拇指旋转")


@dataclass(frozen=True)
class GripperState:
    encoder: int | None
    opening_percent: float | None


@dataclass(frozen=True)
class GripperPosition:
    position_raw: int

    @property
    def opening_percent(self) -> float:
        return self.position_raw / 10


@dataclass(frozen=True)
class HandState:
    angles_deg: tuple[float, ...]


@dataclass(frozen=True)
class HandPosition:
    angles_raw: tuple[int, ...]
    positions_raw: tuple[int, ...]


@dataclass(frozen=True)
class ToolHealth:
    raw_codes: tuple[int, ...]
    temperature_c: float | None = None
    current_raw: int | None = None
    axis_states: tuple[int, ...] = ()


@dataclass(frozen=True)
class HandHealth(ToolHealth):
    device_fault_code: int = 0


@dataclass(frozen=True)
class HandForce:
    values_g: tuple[int, ...]


@dataclass(frozen=True)
class HandForceMillinewtons:
    values_mn: tuple[int, ...]


@dataclass(frozen=True)
class ToolSample:
    device_id: str
    data: (
        GripperState | GripperPosition | HandState | HandPosition
        | ToolHealth | HandForce | HandForceMillinewtons
    )
    received_ns: int

    @property
    def group(self):
        if isinstance(self.data, ToolHealth):
            return "health"
        if isinstance(self.data, (HandForce, HandForceMillinewtons)):
            return "force"
        return "position"
