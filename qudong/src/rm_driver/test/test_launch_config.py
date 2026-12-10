"""Verify launch wiring and local configuration without starting any ROS nodes."""

import importlib.util
from pathlib import Path
import sys
import unittest

sys.dont_write_bytecode = True

PACKAGE = Path(__file__).resolve().parents[1]


class LaunchConfigTest(unittest.TestCase):
    def test_dual_rx75_and_preserved_right_hand(self):
        spec = importlib.util.spec_from_file_location(
            "rm_launch", PACKAGE / "launch/rm_driver.launch.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.get_package_share_directory = lambda name: self.package_path(name)
        module.get_package_prefix = lambda name: "/test/install/" + name
        module.Node = lambda **kwargs: kwargs
        module.LaunchDescription = list
        nodes = module.generate_launch_description()
        self.assertEqual(len(nodes), 4)
        left, right, hand, gripper = nodes
        self.assertEqual([node["package"] for node in nodes], ["rm_driver"] * 4)
        self.assertEqual([node["namespace"] for node in nodes], ["left", "right", "right", "left"])
        self.assertEqual([left["executable"], right["executable"]], ["rm_driver_node"] * 2)
        self.assertEqual(hand["executable"], "hand_control_service")
        lp, rp = left["parameters"][0], right["parameters"][0]
        self.assertEqual((lp["arm_type"], rp["arm_type"]), ("RXL75", "RXR75"))
        for p in (lp, rp):
            self.assertEqual(p["arm_dof"], 7)
            self.assertEqual(p["arm_joints"], ["joint" + str(i) for i in range(1, 8)])
        self.assertNotEqual(lp["udp_port"], rp["udp_port"])
        hp = hand["parameters"][0]
        self.assertEqual(hp["arm_ip"], rp["arm_ip"])
        self.assertEqual(hp["tcp_port"], rp["tcp_port"])
        self.assertEqual(hp["tool_path"], "/test/install/rm_driver/lib/rm_driver")

        self.assertEqual(gripper["executable"], "dm_gripper_control_service")
        gp = {key: value for group in gripper["parameters"] for key, value in group.items()}
        self.assertEqual(gp["arm_ip"], lp["arm_ip"])
        self.assertEqual(gp["tcp_port"], lp["tcp_port"])
        self.assertEqual(gp["device_id"], 1)
        self.assertTrue(gp["auto_init"])
        self.assertEqual((gp["open_position"], gp["close_position"]), (800, 200))

    def package_path(self, name):
        self.assertEqual(name, "rm_driver")
        return str(PACKAGE)


if __name__ == "__main__":
    unittest.main()
