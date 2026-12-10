"""Start the two arm status nodes for the desktop monitor."""

from pathlib import Path

import yaml
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch_ros.actions import Node


def generate_launch_description():
    config_dir = Path(get_package_share_directory("rm_driver")) / "config"
    nodes = []
    for side in ("left", "right"):
        config_path = config_dir / f"rm_rx75_{side}_config.yaml"
        with config_path.open(encoding="utf-8") as config:
            params = yaml.safe_load(config)["rm_driver"]["ros__parameters"]
        nodes.append(Node(
            package="rm_driver",
            executable="rm_driver_node",
            namespace=side,
            parameters=[params],
            output="screen",
        ))
    return LaunchDescription(nodes)
