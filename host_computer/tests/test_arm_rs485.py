import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from rx75_host.configuration import load_settings
from rx75_host.models import GripperState, ToolSample
from rx75_host.services.monitor import Monitor
from rx75_host.sources.tools.arm_rs485 import ArmRs485, read_rs485_gripper
from rx75_host.sources.tools.rh56f1_hand import read_hand


class ArmRs485Test(unittest.TestCase):
    def make_gateway(self, *, port="tool"):
        client = Mock()
        client.wait_for_service.return_value = True
        gateway = ArmRs485(client, SimpleNamespace, {
            "rs485_port": port, "address": 7, "baudrate": 115200, "io_timeout_ms": 1,
        })
        return client, gateway

    def test_read_request_uses_arm_tool_port_and_decodes_sign(self):
        client, gateway = self.make_gateway()
        future = client.call_async.return_value
        future.add_done_callback.side_effect = lambda callback: callback(future)
        future.result.return_value = SimpleNamespace(success=True, values=[0xFFFF, 27])
        self.assertEqual(gateway.read_registers(1064, 2, signed=True), (-1, 27))
        request = client.call_async.call_args.args[0]
        self.assertEqual(vars(request), {
            "port": 1, "device": 7, "baudrate": 115200,
            "address": 1064, "count": 2, "input_registers": False,
        })

    def test_one_request_stays_in_flight_after_timeout(self):
        client, gateway = self.make_gateway(port="controller")
        future = client.call_async.return_value
        future.done.return_value = False
        with self.assertRaisesRegex(TimeoutError, "超时"):
            gateway.read_registers(1064, 6, signed=True)
        with self.assertRaisesRegex(TimeoutError, "上一次"):
            gateway.read_registers(1082, 12, signed=False)
        client.call_async.assert_called_once()
        self.assertEqual(client.call_async.call_args.args[0].port, 0)

    def test_wrong_word_count_is_rejected(self):
        client, gateway = self.make_gateway()
        future = client.call_async.return_value
        future.add_done_callback.side_effect = lambda callback: callback(future)
        future.result.return_value = SimpleNamespace(success=True, values=[1])
        with self.assertRaisesRegex(ValueError, "寄存器数"):
            gateway.read_registers(1064, 6, signed=True)

    def test_inspire_read_reuses_documented_registers(self):
        transport = Mock()
        transport.read_registers.side_effect = [(1000,) * 6, (0,) * 12, (15,) * 6]
        position, health, force = read_hand(transport, {"force_enabled": True})
        self.assertEqual(position.angles_deg, (100.0,) * 6)
        self.assertEqual(health.raw_codes, (0,) * 6)
        self.assertEqual(force.values_g, (15,) * 6)
        self.assertEqual([call.args for call in transport.read_registers.call_args_list],
                         [(1064, 6), (1082, 12), (1070, 6)])

    def test_gripper_map_validates_and_missing_fault_is_unverified(self):
        gripper = {"enabled": True, "address": 3, "baudrate": 115200,
                   "registers": {"opening_percent": {"address": 300, "type": "input", "scale": 0.1}}}
        with TemporaryDirectory() as folder:
            config = Path(folder) / "site.json"
            config.write_text(json.dumps({"tools": {"left_gripper": gripper}}))
            settings = load_settings("ros2", config)
            monitor = Monitor("ros2", settings, clock=lambda: 1_000_000_000)
            transport = Mock()
            transport.read_registers.return_value = (630,)
            position, = read_rs485_gripper(transport, settings["tools"]["left_gripper"])
            self.assertEqual(position, GripperState(None, 63.0))
            transport.read_registers.assert_called_once_with(300, 1, signed=False, input_registers=True)
            monitor.ingest_tool(ToolSample("left_gripper", position, 1_000_000_000))
            self.assertEqual(monitor.snapshot()["tools"]["left_gripper"]["self_check"], "unverified")
            gripper["registers"] = {}
            config.write_text(json.dumps({"tools": {"left_gripper": gripper}}))
            with self.assertRaisesRegex(ValueError, "厂家手册"):
                load_settings("ros2", config)


if __name__ == "__main__":
    unittest.main()
