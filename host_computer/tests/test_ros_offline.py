from pathlib import Path
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

from rx75_host.configuration import load_settings
from rx75_host.ros2_simulator import StatusPublisher
from rx75_host.services.monitor import Monitor
from rx75_host.sources.ros2_source import Ros2Source
from rx75_host.sources.simulator import SimulatorSource
from rx75_host.topic_mapping import default_mapping


class OfflineRosTest(unittest.TestCase):
    def setUp(self):
        config = Path(__file__).resolve().parents[1] / "config" / "rx75_offline.json"
        settings = load_settings("ros2", config)
        self.now = 1_000_000_000
        self.monitor = Monitor("ros2", settings, clock=lambda: self.now)
        subscriber = Ros2Source(settings, self.monitor.ingest)
        self.callbacks = {}
        routes = default_mapping()["arms"]
        messages = {}
        for stream, route in routes.items():
            paths = route["fields"]["values"]
            fields = dict.fromkeys(paths if isinstance(paths, list) else [paths])
            if "count" in route["fields"]:
                fields[route["fields"]["count"]] = 0
            messages[stream] = lambda fields=fields: SimpleNamespace(**fields)
        messages["joints"] = lambda: SimpleNamespace(name=[], position=[], header=SimpleNamespace(stamp=None))
        utilities = ModuleType("rosidl_runtime_py.utilities")
        utilities.get_message = {route["type"]: messages[stream] for stream, route in routes.items()}.__getitem__
        subscription_node = SimpleNamespace(create_subscription=lambda _, topic, callback, qos: (
            self.callbacks.update({topic: callback})
        ))
        with patch.dict("sys.modules", {utilities.__name__: utilities}):
            subscriber._subscribe_arms(subscription_node, object(), lambda sample: None)
        node = SimpleNamespace(
            get_clock=lambda: SimpleNamespace(now=lambda: SimpleNamespace(
                to_msg=lambda: SimpleNamespace(sec=5, nanosec=10)
            )),
            create_publisher=lambda _type, topic, _depth: SimpleNamespace(publish=self.callbacks[topic]),
        )
        publisher = StatusPublisher(node, settings, messages)
        self.simulator = SimulatorSource(settings, publisher.publish)

    def emit(self, scenario):
        self.simulator.set_scenario(scenario)
        with patch("rx75_host.sources.ros2_source.monotonic_ns", return_value=self.now):
            self.simulator._emit(self.now, 1_000_000_000)
        return self.monitor.snapshot()

    def test_publishes_both_arms_and_identifies_simulated_faults(self):
        snapshot = self.emit("normal")
        self.assertTrue(snapshot["ros2_offline"])
        self.assertTrue(all(tool["status"] == "disabled" for tool in snapshot["tools"].values()))
        for side, arm in snapshot["arms"].items():
            self.assertEqual(arm["status"], "receiving")
            self.assertEqual(len(arm["streams"]["joints"]["values"]), 7)
            self.assertEqual(arm["streams"]["joints"]["source_stamp_ns"], 5_000_000_010)
            self.assertEqual(arm["streams"]["wrench"]["frame"], f"sim_{side}_force_sensor")

        snapshot = self.emit("left_joint_fault")
        self.assertEqual(snapshot["arms"]["left"]["faults"][0]["raw_codes"], (0xF001,))
        event = next(event for event in snapshot["events"] if event["code"] == "ARM-004")
        self.assertEqual(event["source"], "ros2_offline")

        snapshot = self.emit("normal")
        self.assertEqual(snapshot["arms"]["left"]["faults"], [])

    def test_left_outage_keeps_right_arm_receiving(self):
        self.emit("normal")
        self.now += 600_000_000
        snapshot = self.emit("left_offline")
        self.assertEqual(snapshot["arms"]["right"]["status"], "receiving")
        self.assertEqual(snapshot["arms"]["left"]["status"], "stale")
        self.assertIn("ARM-001", {fault["code"] for fault in snapshot["arms"]["left"]["faults"]})

        self.now += 100_000_000
        snapshot = self.emit("normal")
        self.assertEqual(snapshot["arms"]["left"]["status"], "receiving")
        self.assertIn(("ARM-001", "cleared"), {(event["code"], event["action"]) for event in snapshot["events"]})


if __name__ == "__main__":
    unittest.main()
