from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from rx75_host.configuration import load_settings
from rx75_host.services.monitor import Monitor
from rx75_host.sources.simulator import SimulatorSource
from rx75_host.sources.tools.daimon_gripper import DaimonTransport, READ_POSITION, READ_STATUS, read_gripper
from rx75_host.sources.tools.rh56f1_hand import HandSerial, _crc


class ToolMonitorTest(unittest.TestCase):
    def setUp(self):
        self.now = 10_000_000_000
        settings = load_settings("simulator")
        self.monitor = Monitor("simulator", settings, clock=lambda: self.now)
        self.source = SimulatorSource(settings, self.monitor.ingest, self.monitor.ingest_tool)

    def emit(self, milliseconds=0):
        self.now += milliseconds * 1_000_000
        self.source._emit(self.now, 10_000_000_000)
        return self.monitor.snapshot()

    def test_disconnect_and_recovery_are_isolated(self):
        self.emit()
        self.source.set_scenario("right_hand_offline")
        snapshot = self.emit(1300)
        self.assertEqual(snapshot["arms"]["right"]["status"], "online")
        self.assertEqual(snapshot["tools"]["left_gripper"]["self_check"], "pass")
        self.assertEqual(snapshot["tools"]["right_hand"]["status"], "stale")
        self.source.set_scenario("normal")
        snapshot = self.emit(100)
        self.assertEqual(snapshot["tools"]["right_hand"]["self_check"], "pass")
        self.assertIn(("right_hand", "TOOL-001", "cleared"),
                      {(event["device_id"], event["code"], event["action"]) for event in snapshot["events"]})

    def test_fault_code_survives_until_confirmed_clear(self):
        self.source.set_scenario("right_hand_fault")
        snapshot = self.emit()
        self.assertEqual(snapshot["tools"]["right_hand"]["faults"][0]["raw_codes"], (2,))
        self.source.set_scenario("right_hand_offline")
        snapshot = self.emit(1300)
        self.assertEqual({fault["code"] for fault in snapshot["tools"]["right_hand"]["faults"]},
                         {"TOOL-001", "TOOL-002"})

    def test_action_requires_new_samples_and_fails_on_loss(self):
        self.emit()
        self.monitor.request_tool_action("left_gripper", 85, self.source.set_tool_target)
        self.assertEqual(self.monitor.snapshot()["tools"]["left_gripper"]["action"], "sent")
        for _ in range(6):
            snapshot = self.emit(100)
        self.assertEqual(snapshot["tools"]["left_gripper"]["action"], "completed")
        self.monitor.request_tool_action("left_gripper", 25, self.source.set_tool_target)
        self.source.set_scenario("left_gripper_offline")
        self.assertEqual(self.emit(1300)["tools"]["left_gripper"]["action"], "failed")

    def test_hardware_defaults_disabled_and_validate_missing_endpoint(self):
        self.assertFalse(load_settings("ros2")["tools"]["left_gripper"]["enabled"])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            path.write_text('{"tools": {"left_gripper": {"enabled": true, "backend": "daimon_grpc"}}}',
                            encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "endpoint"):
                load_settings("ros2", path)


class SerialDouble:
    def __init__(self, reply):
        self.reply = reply
        self.sent = None

    def reset_input_buffer(self):
        pass

    def write(self, data):
        self.sent = data

    def read(self, length):
        length = min(length, 3)
        data, self.reply = self.reply[:length], self.reply[length:]
        return data


class ToolProtocolTest(unittest.TestCase):
    def serial_hand(self, reply, modbus=False):
        hand = HandSerial.__new__(HandSerial)
        hand.serial = SerialDouble(reply)
        hand.address = 1
        hand.modbus = modbus
        hand.timeout = 0.1
        hand.frame_gap = 0.00175
        hand.next_request = 0
        return hand

    def test_inspire_published_example_with_fragmented_response(self):
        reply = bytes.fromhex("90 EB 01 0F 11 28 04 E8 03 E8 03 E8 03 E8 03 78 05 E8 03 61")
        hand = self.serial_hand(reply)
        self.assertEqual(hand.read_registers(1064, 6, signed=True), (1000, 1000, 1000, 1000, 1400, 1000))
        self.assertEqual(hand.serial.sent, bytes.fromhex("EB 90 01 04 11 28 04 0C 4E"))
        bad = self.serial_hand(reply[:-1] + b"\x00")
        with self.assertRaisesRegex(ValueError, "校验"):
            bad.read_registers(1064, 6, signed=True)

    def test_modbus_signed_decode_and_crc(self):
        body = bytes.fromhex("01 03 04 FF FF 00 0A")
        hand = self.serial_hand(body + _crc(body), modbus=True)
        self.assertEqual(hand.read_registers(1064, 2, signed=True), (-1, 10))

    def test_gripper_reads_raw_position_and_health_with_optional_calibration(self):
        values = {
            READ_POSITION: bytes((READ_POSITION,)) + (-50).to_bytes(7, "little", signed=True),
            READ_STATUS: bytes((READ_STATUS, 30, 0, 0, 16, 1, 0, 7)),
        }
        transport = SimpleNamespace(read_frame=values.__getitem__)
        position, health = read_gripper(transport, {"calibration": {"open_encoder": -100, "travel_counts": 100}})
        self.assertEqual((position.encoder, position.opening_percent), (-50, 50))
        self.assertEqual((health.temperature_c, health.current_raw, health.raw_codes), (30, 272, (7,)))
        self.assertIsNone(next(read_gripper(transport, {})).opening_percent)

    def test_daimon_filters_frames_and_cancels_stream(self):
        frame = bytes((READ_POSITION,)) + bytes(7)
        invalid = SimpleNamespace(can_id=0x140, is_rtr=False, is_extended=False, data=frame)
        valid = SimpleNamespace(can_id=0x141, is_rtr=False, is_extended=False, data=frame)
        transport = DaimonTransport.__new__(DaimonTransport)
        transport.can_id = 0x141
        transport.timeout = 0.1
        transport.grpc = SimpleNamespace(RpcError=OSError)
        transport.messages = SimpleNamespace(CanMessage=dict, CanRecvRequest=dict)
        transport.stub = Mock()
        stream = Mock()
        responses = SimpleNamespace(cancel=stream.cancel)

        class Frames:
            cancel = responses.cancel

            def __iter__(self):
                return iter((invalid, valid))

        transport.stub.RecvCan.return_value = Frames()
        transport.stub.SendCan.return_value = SimpleNamespace(success=True)
        self.assertEqual(transport.read_frame(READ_POSITION), frame)
        stream.cancel.assert_called_once()
        self.assertEqual(transport.stub.SendCan.call_args.kwargs["timeout"], 0.1)
        self.assertEqual(transport.stub.RecvCan.call_args.kwargs["timeout"], 0.2)


if __name__ == "__main__":
    unittest.main()
