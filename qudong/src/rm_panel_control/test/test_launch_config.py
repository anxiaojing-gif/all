"""Verify launch wiring without starting ROS nodes."""

import importlib.util
from pathlib import Path
import sys
import unittest

sys.dont_write_bytecode = True

PACKAGE = Path(__file__).resolve().parents[1]
SOURCE_DIR = Path(sys.argv[1]).resolve()
sys.argv = sys.argv[:1]


class LaunchConfigTest(unittest.TestCase):
    def test_launch_starts_only_panel_service_node(self):
        spec = importlib.util.spec_from_file_location(
            "panel_launch", PACKAGE / "launch/panel_control.launch.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.get_package_share_directory = lambda name: str(SOURCE_DIR / name)
        module.Node = lambda **kwargs: kwargs
        module.LaunchDescription = list

        nodes = module.generate_launch_description()
        self.assertEqual(len(nodes), 1)
        self.assertEqual(nodes[0]["package"], "rm_panel_control")
        self.assertEqual(nodes[0]["executable"], "panel_control")
        self.assertNotIn("namespace", nodes[0])


if __name__ == "__main__":
    unittest.main()
