import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace as Message
import unittest
from unittest.mock import patch

from rx75_host.__main__ import _hardware_tools
from rx75_host.configuration import load_settings
from rx75_host.services.monitor import Monitor
from rx75_host.sources.ros2_source import Ros2Source, _arm_sample


class RosAdapterTest(unittest.TestCase):
    def test_reorders_joint_positions_and_keeps_publisher_timestamp(self):
        config = load_settings("ros2")["arms"]["right"]
        sample = _arm_sample(
            "right", "joints", config, config["topics"]["joints"], 123,
            names=config["joint_names"][::-1], values=tuple(range(6, -1, -1)),
            stamp=Message(sec=3, nanosec=20),
        )
        self.assertEqual(sample.arm, "right")
        self.assertEqual(sample.values, tuple(range(7)))
        self.assertEqual(sample.source_stamp_ns, 3_000_000_020)

    def test_rejects_fault_length_mismatch(self):
        config = load_settings("ros2")["arms"]["left"]
        with self.assertRaisesRegex(ValueError, "长度与消息声明"):
            _arm_sample("left", "arm_errors", config, config["topics"]["arm_errors"], 123, values=[5], count=2)

    def test_custom_driver_uses_configured_fields_order_and_units(self):
        custom = {"arms": {"left": {
            "namespace": "/arm_a", "joint_names": ["base", "elbow"],
            "topics": {
                "joints": {"topic": "/encoder/angle_deg", "type": "std_msgs/msg/Float64MultiArray",
                           "fields": {"values": "data"}, "scale": 0.017453292519943295, "order": [1, 0]},
                "joint_errors": None,
            },
        }}}
        with TemporaryDirectory() as directory:
            config_file = Path(directory) / "arm.json"
            config_file.write_text(json.dumps(custom), encoding="utf-8")
            settings = load_settings("ros2", config_file)
            monitor = Monitor("ros2", settings, clock=lambda: 123)
            source = Ros2Source(settings, monitor.ingest)
            callbacks = {}
            output = []
            utilities = ModuleType("rosidl_runtime_py.utilities")
            messages = {
                route["type"]: lambda fields=route["fields"]: Message(**{
                    path: None for paths in fields.values() for path in (paths if isinstance(paths, list) else [paths])
                    if "." not in path
                })
                for config in settings["arms"].values() for route in config["topics"].values() if route
            }
            messages["sensor_msgs/msg/JointState"] = lambda: Message(
                name=[], position=[], header=Message(stamp=None),
            )
            utilities.get_message = messages.__getitem__
            node = Message(create_subscription=lambda _, topic, callback, qos: callbacks.update({topic: callback}))
            with patch.dict("sys.modules", {utilities.__name__: utilities}):
                source._subscribe_arms(node, object(), output.append)
            self.assertNotIn("/arm_a/rm_driver/udp_joint_error_code", callbacks)
            with patch("rx75_host.sources.ros2_source.monotonic_ns", return_value=123):
                with self.assertLogs("rx75_host.sources.ros2_source", level="WARNING"):
                    callbacks["/encoder/angle_deg"](Message(data=[90.0]))
                self.assertEqual(output, [])
                callbacks["/encoder/angle_deg"](Message(data=[180.0, 90.0]))
            streams = monitor.snapshot()["arms"]["left"]["streams"]
            self.assertAlmostEqual(streams["joints"]["values"][0], 1.5707963267948966)
            self.assertAlmostEqual(streams["joints"]["values"][1], 3.141592653589793)
            self.assertEqual(streams["joints"]["values"], output[0].values)
            self.assertEqual(streams["joint_errors"]["status"], "unsupported")

            custom["arms"]["left"]["topics"]["joints"]["topic"] = "/rx75_host/left/joint_states"
            config_file.write_text(json.dumps(custom), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "之外的驱动话题"):
                load_settings("ros2", config_file)

    def test_site_tool_topics_feed_monitor_and_report_timeout_and_recovery(self):
        config = Path(__file__).resolve().parents[1] / "config" / "rx75_ros.json"
        settings = load_settings("ros2", config)
        now = 1_000_000_000
        monitor = Monitor("ros2", settings, clock=lambda: now)
        source = Ros2Source(settings, monitor.ingest, monitor.ingest_tool)
        self.assertEqual(list(_hardware_tools(settings, monitor, source)), [])
        subscriptions = {}

        def subscribe(message_type, topic, callback, qos):
            subscriptions[topic] = (message_type, callback)

        int32 = type("Int32", (), {"data": 0})
        handstatus = type("Handstatus", (), dict.fromkeys(
            ("hand_angle", "hand_pos", "hand_force", "hand_state", "hand_err"), 0,
        ))
        utilities = ModuleType("rosidl_runtime_py.utilities")
        utilities.get_message = {"std_msgs/msg/Int32": int32, "rm_ros_interfaces/msg/Handstatus": handstatus}.__getitem__
        output = []
        with patch.dict("sys.modules", {utilities.__name__: utilities}):
            source._subscribe_tools(Message(create_subscription=subscribe), object(), output.append)

        position = "/left/dm_gripper/position"
        state = "/left/dm_gripper/state"
        hand = "/right/rm_driver/udp_hand_status"
        self.assertEqual(
            {topic: subscription[0] for topic, subscription in subscriptions.items()},
            {position: int32, state: int32, hand: handstatus},
        )

        def publish(topic, message):
            with patch("rx75_host.sources.ros2_source.monotonic_ns", return_value=now):
                subscriptions[topic][1](message)

        publish(position, Message(data=720))
        publish(state, Message(data=2))
        frame = Message(
            hand_angle=tuple(range(101, 107)), hand_pos=tuple(range(201, 207)),
            hand_force=tuple(range(1001, 1007)), hand_state=(0, 1, 2, 3, 5, 6), hand_err=1,
        )
        publish(hand, frame)
        snapshot = monitor.snapshot()["tools"]
        left = snapshot["left_gripper"]
        self.assertEqual(left["status"], "receiving")
        self.assertEqual(left["self_check"], "unverified")
        self.assertEqual(left["groups"]["position"]["sample"].data.opening_percent, 72)
        self.assertEqual(left["groups"]["health"]["sample"].data.axis_states, (2,))
        self.assertEqual(left["faults"], [])
        right = snapshot["right_hand"]
        self.assertEqual(right["groups"]["position"]["sample"].data.angles_raw, frame.hand_angle)
        self.assertEqual(right["groups"]["position"]["sample"].data.positions_raw, frame.hand_pos)
        self.assertEqual(right["groups"]["force"]["sample"].data.values_mn, frame.hand_force)
        self.assertEqual(right["faults"][0]["code"], "TOOL-002")
        self.assertEqual(right["faults"][0]["raw_codes"], (1,))
        self.assertEqual([sample.group for sample in output], ["position", "health", "position", "force", "health"])

        now += 1_300_000_000
        frame.hand_err = 0
        publish(state, Message(data=1))
        publish(hand, frame)
        snapshot = monitor.snapshot()["tools"]
        self.assertEqual(snapshot["left_gripper"]["faults"][0]["code"], "TOOL-003")
        self.assertEqual(snapshot["right_hand"]["faults"], [])

        now += 1_300_000_000
        self.assertEqual(monitor.snapshot()["tools"]["right_hand"]["status"], "stale")
        publish(hand, frame)
        self.assertEqual(monitor.snapshot()["tools"]["right_hand"]["status"], "receiving")


if __name__ == "__main__":
    unittest.main()
