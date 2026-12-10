# 通过机械臂驱动的 ROS 2 服务只读查询末端 Modbus RTU 寄存器，并解析夹爪反馈。

from threading import Event

from ...models import GripperState, ToolHealth


BACKEND = "rx75_modbus_rtu"
SERVICE = "rm_driver/read_tool_registers"
GRIPPER_HEALTH_FIELDS = ("fault_code", "temperature_c", "current_raw")


class ArmRs485:
    """Read a peripheral through the arm driver's existing controller session."""

    def __init__(self, client, request_type, settings):
        self.client = client
        self.request_type = request_type
        self.port = int(settings["rs485_port"] == "tool")
        self.device = settings["address"]
        self.baudrate = settings["baudrate"]
        self.timeout = settings["io_timeout_ms"] / 1000
        self._pending = None

    def close(self):
        # The ROS node owns the client. Keep an in-flight request across polling retries.
        pass

    def read_registers(self, register, count, *, signed, input_registers=False):
        if not self.client.wait_for_service(timeout_sec=self.timeout):
            if self._pending is not None:
                self.client.remove_pending_request(self._pending)
                self._pending = None
            raise TimeoutError("对应机械臂 RS485 读取服务不可用")
        if self._pending is not None and not self._pending.done():
            raise TimeoutError("上一次机械臂 RS485 读取仍在等待响应")

        request = self.request_type(
            port=self.port, device=self.device, baudrate=self.baudrate,
            address=register, count=count, input_registers=input_registers,
        )
        completed = Event()
        future = self.client.call_async(request)
        self._pending = future
        future.add_done_callback(lambda _: completed.set())
        if not completed.wait(self.timeout):
            raise TimeoutError("等待机械臂 RS485 读取响应超时")

        self._pending = None
        response = future.result()
        if response is None:
            raise OSError("机械臂 RS485 服务未返回应答")
        if not response.success:
            message = response.message or "机械臂 RS485 读取失败"
            if response.sdk_code:
                message += f"（SDK 返回码 {response.sdk_code}）"
            raise OSError(message)
        if len(response.values) != count:
            raise ValueError("机械臂 RS485 应答的寄存器数不匹配")
        if signed:
            return tuple(word if word < 0x8000 else word - 0x10000 for word in response.values)
        return tuple(response.values)


def _read_value(transport, register):
    words = transport.read_registers(
        register["address"], register["words"], signed=False,
        input_registers=register["type"] == "input",
    )
    if register["word_order"] == "low_first":
        words = words[::-1]
    packed = b"".join(word.to_bytes(2, "big") for word in words)
    raw = int.from_bytes(packed, "big", signed=register["signed"])
    return raw if register["scale"] == 1 else raw * register["scale"]


def read_rs485_gripper(transport, settings):
    registers = settings["registers"]

    def value(key):
        return _read_value(transport, registers[key]) if key in registers else None

    encoder = value("encoder")
    opening = value("opening_percent")
    calibration = settings.get("calibration")
    if opening is None and calibration is not None and encoder is not None:
        opening = 100 * (1 - (encoder - calibration["open_encoder"]) / calibration["travel_counts"])
    yield GripperState(encoder, opening)
    if any(key in registers for key in GRIPPER_HEALTH_FIELDS):
        code = value("fault_code")
        yield ToolHealth(
            raw_codes=(code,) if code is not None else (),
            temperature_c=value("temperature_c"),
            current_raw=value("current_raw"),
        )
