import time

from ...models import HandForce, HandState, ToolHealth


def _checksum(data):
    return sum(data) & 0xFF


def _crc(data):
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ (0xA001 if crc & 1 else 0)
    return crc.to_bytes(2, "little")


class HandSerial:
    def __init__(self, settings):
        import serial

        self.timeout = settings["io_timeout_ms"] / 1000
        self.address = settings["address"]
        self.modbus = settings["backend"] == "modbus_rtu"
        self.frame_gap = max(0.00175, 35 / settings["baudrate"])
        self.next_request = 0.0
        self.serial = serial.Serial(
            settings["port"], settings["baudrate"], timeout=self.timeout,
            write_timeout=self.timeout, exclusive=True,
        )

    def close(self):
        self.serial.close()

    def _read(self, count, deadline):
        data = bytearray()
        while len(data) < count:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("灵巧手应答超时")
            self.serial.timeout = remaining
            part = self.serial.read(count - len(data))
            if not part:
                raise TimeoutError("灵巧手应答超时")
            data.extend(part)
        return bytes(data)

    def read_registers(self, register, count, *, signed):
        self.serial.reset_input_buffer()
        if self.modbus:
            time.sleep(max(0, self.next_request - time.monotonic()))
            request = bytes((self.address, 3)) + register.to_bytes(2, "big") + count.to_bytes(2, "big")
            self.serial.write(request + _crc(request))
            deadline = time.monotonic() + self.timeout
            header = self._read(3, deadline)
            if header == bytes((self.address, 3, count * 2)):
                data = self._read(count * 2, deadline)
                if self._read(2, deadline) == _crc(header + data):
                    self.next_request = time.monotonic() + self.frame_gap
                    return _decode_words(data, "big", signed)
            raise ValueError("灵巧手 Modbus 地址、功能码、长度或 CRC 无效")
        address = register.to_bytes(2, "little")
        body = bytes((self.address, 4, 0x11)) + address + bytes((count * 2,))
        self.serial.write(b"\xEB\x90" + body + bytes((_checksum(body),)))
        deadline = time.monotonic() + self.timeout
        header = self._read(7, deadline)
        if header == b"\x90\xEB" + bytes((self.address, count * 2 + 3, 0x11)) + address:
            data = self._read(count * 2, deadline)
            if self._read(1, deadline)[0] == _checksum(header[2:] + data):
                return _decode_words(data, "little", signed)
        raise ValueError("灵巧手应答帧头、地址、长度或校验和无效")


def _decode_words(data, byte_order, signed):
    return tuple(
        int.from_bytes(data[i:i + 2], byte_order, signed=signed) for i in range(0, len(data), 2)
    )


def read_hand(transport, settings):
    angles = transport.read_registers(1064, 6, signed=True)
    if any(angle < 0 for angle in angles):
        raise ValueError("灵巧手角度反馈缺失或无效")
    yield HandState(tuple(angle / 10 for angle in angles))
    health = transport.read_registers(1082, 12, signed=False)
    yield ToolHealth(health[:6], axis_states=health[6:])
    if settings["force_enabled"]:
        yield HandForce(transport.read_registers(1070, 6, signed=True))
