import math

from ...models import TOOL_ARMS
from .arm_rs485 import BACKEND, GRIPPER_HEALTH_FIELDS
from .ros_topics import ROS_TOPICS_BACKEND


def load_tool_settings(mode, overrides):
    if not isinstance(overrides, dict) or set(overrides) - TOOL_ARMS.keys():
        raise ValueError("tools 只接受 left_gripper 和 right_hand 的配置")
    simulated = mode == "simulator"
    common = {"enabled": simulated, "poll_ms": 100, "timeout_ms": 1200, "io_timeout_ms": 150}
    gateway = {"rs485_port": "tool", "address": None, "baudrate": None}
    tools = {
        "left_gripper": {
            **common, **gateway, "backend": BACKEND, "endpoint": "", "can_id": 0x141,
            "initialize_can": False, "interface": "can0", "bitrate": 1_000_000,
            "calibration": None, "registers": {},
        },
        "right_hand": {
            **common, **gateway, "backend": BACKEND, "port": "", "address": 1,
            "baudrate": 115200, "force_enabled": simulated,
        },
    }
    for device_id, custom in overrides.items():
        if not isinstance(custom, dict):
            raise ValueError(f"{device_id} 配置须为对象")
        options = tools[device_id].keys()
        if custom.get("backend") == ROS_TOPICS_BACKEND:
            options = options | {"topics"}
            tools[device_id]["topics"] = {}
        unknown = custom.keys() - options
        if unknown:
            raise ValueError(f"{device_id} 未知配置项 {', '.join(sorted(unknown))}")
        tools[device_id].update(custom)

    for device_id, settings in tools.items():
        if settings["backend"] == BACKEND and not simulated:
            requested = overrides.get(device_id, {})
            settings["io_timeout_ms"] = requested.get("io_timeout_ms", 600)
            settings["timeout_ms"] = requested.get("timeout_ms", 1800)
            _check_gateway(settings, device_id, settings["enabled"] is True and not simulated)
        if type(settings["enabled"]) is not bool:
            raise ValueError(f"{device_id}.enabled 须为布尔值")
        for key in ("poll_ms", "timeout_ms", "io_timeout_ms"):
            value = settings[key]
            if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
                raise ValueError(f"{device_id}.{key} 须为有限正数")
        if settings["timeout_ms"] <= max(settings["poll_ms"], settings["io_timeout_ms"]):
            raise ValueError(f"{device_id}.timeout_ms 须大于轮询周期和单次 I/O 超时")
        if settings["backend"] == ROS_TOPICS_BACKEND and simulated:
            raise ValueError(f"{device_id} 的 ros2_topics 后端需要 ROS 2 模式")
        if device_id == "left_gripper":
            _check_gripper(settings, simulated)
        else:
            _check_hand(settings, simulated)
    return tools


def _check_gripper(settings, simulated):
    if settings["backend"] == ROS_TOPICS_BACKEND:
        return
    if settings["backend"] not in (BACKEND, "daimon_grpc") or type(settings["initialize_can"]) is not bool:
        raise ValueError("左夹爪须使用 rx75_modbus_rtu 或 daimon_grpc，initialize_can 须为布尔值")
    if type(settings["can_id"]) is not int or not 0 <= settings["can_id"] <= 0x7FF:
        raise ValueError("夹爪 CAN ID 必须是标准帧 ID")
    if settings["backend"] == "daimon_grpc" and settings["enabled"] and not simulated and (
        not isinstance(settings["endpoint"], str) or not settings["endpoint"].strip()
    ):
        raise ValueError("启用左夹爪前须配置现场 gRPC endpoint")
    if settings["initialize_can"] and (
        not isinstance(settings["interface"], str) or not settings["interface"].strip()
        or type(settings["bitrate"]) is not int or settings["bitrate"] <= 0
    ):
        raise ValueError("CAN 初始化需要有效的 interface 和 bitrate")
    calibration = settings.get("calibration")
    if calibration is not None and (
        not isinstance(calibration, dict) or set(calibration) != {"open_encoder", "travel_counts"}
        or any(type(value) is not int for value in calibration.values())
        or calibration["travel_counts"] <= 0
    ):
        raise ValueError("夹爪标定须填写整数 open_encoder 和正数 travel_counts")
    if settings["backend"] == BACKEND:
        _check_gripper_registers(settings, settings["enabled"] and not simulated)


def _check_hand(settings, simulated):
    if settings["backend"] not in (BACKEND, ROS_TOPICS_BACKEND, "inspire_serial", "modbus_rtu"):
        raise ValueError("右灵巧手后端须为 ros2_topics、rx75_modbus_rtu、inspire_serial 或 modbus_rtu")
    if type(settings["force_enabled"]) is not bool:
        raise ValueError("灵巧手 force_enabled 须为布尔值")
    if settings["backend"] in (BACKEND, ROS_TOPICS_BACKEND):
        return
    maximum = 247 if settings["backend"] == "modbus_rtu" else 254
    if type(settings["address"]) is not int or not 1 <= settings["address"] <= maximum:
        raise ValueError("灵巧手地址超出协议范围")
    if type(settings["baudrate"]) is not int or settings["baudrate"] <= 0:
        raise ValueError("灵巧手波特率须为正整数")
    if settings["enabled"] and not simulated and (
        not isinstance(settings["port"], str) or not settings["port"].strip()
    ):
        raise ValueError("启用右灵巧手前须配置现场串口 port")


def _check_gateway(settings, device_id, required):
    if settings["rs485_port"] not in ("tool", "controller"):
        raise ValueError(f"{device_id}.rs485_port 须为 tool 或 controller")
    address = settings["address"]
    if (required or address is not None) and (type(address) is not int or not 1 <= address <= 247):
        raise ValueError(f"{device_id}.address 须填写现场 Modbus 从站地址 1～247")
    baudrate = settings["baudrate"]
    if (required or baudrate is not None) and (type(baudrate) is not int or not 0 < baudrate <= 2**32 - 1):
        raise ValueError(f"{device_id}.baudrate 须填写现场 RS485 波特率")


def _check_gripper_registers(settings, required):
    registers = settings["registers"]
    position_fields = {"encoder", "opening_percent"}
    if not isinstance(registers, dict) or registers.keys() - position_fields - set(GRIPPER_HEALTH_FIELDS):
        raise ValueError("左夹爪 registers 须为已知反馈字段的对象")
    if required and not position_fields.intersection(registers):
        raise ValueError("启用左夹爪前须按厂家手册配置 encoder 或 opening_percent 寄存器")
    normalized = {}
    for field, config in registers.items():
        defaults = {"type": "holding", "words": 1, "signed": False, "word_order": "high_first", "scale": 1}
        if not isinstance(config, dict) or config.keys() - defaults.keys() - {"address"}:
            raise ValueError(f"左夹爪 registers.{field} 的配置格式有误")
        register = {**defaults, **config}
        address = register.get("address")
        words = register["words"]
        scale = register["scale"]
        if (
            type(address) is not int or type(words) is not int or words not in (1, 2)
            or not 0 <= address <= 65536 - words
            or register["type"] not in ("holding", "input") or type(register["signed"]) is not bool
            or register["word_order"] not in ("high_first", "low_first")
            or type(scale) not in (int, float) or not math.isfinite(scale) or scale == 0
            or (field in ("encoder", "fault_code", "current_raw") and scale != 1)
            or (field == "fault_code" and register["signed"])
        ):
            raise ValueError(f"左夹爪 registers.{field} 的地址、字序或数据类型无效")
        normalized[field] = register
    settings["registers"] = normalized
