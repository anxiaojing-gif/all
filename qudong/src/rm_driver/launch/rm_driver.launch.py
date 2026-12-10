"""Start both RX75 arms, the right hand and the left DM gripper."""

import os

import yaml
from ament_index_python.packages import (
    get_package_prefix,
    get_package_share_directory,
)
from launch import LaunchDescription
from launch_ros.actions import Node


def load_driver_params(config_path):
    with open(config_path, encoding="utf-8") as config_file:
        return yaml.safe_load(config_file)["rm_driver"]["ros__parameters"]


def generate_launch_description():
    config_dir = os.path.join(get_package_share_directory("rm_driver"), "config")
    left_params = load_driver_params(
        os.path.join(config_dir, "rm_rx75_left_config.yaml")
    )
    right_params = load_driver_params(
        os.path.join(config_dir, "rm_rx75_right_config.yaml")
    )
    tool_path = os.path.join(get_package_prefix("rm_driver"), "lib", "rm_driver")

    with open(os.path.join(config_dir, "dm_gripper_config.yaml"), encoding="utf-8") as config_file:
        gripper_params = yaml.safe_load(config_file)["/left/dm_gripper_control_service"]["ros__parameters"]

    return LaunchDescription([
        Node(
            package="rm_driver",
            executable="rm_driver_node",
            namespace="left",
            parameters=[left_params],
            output="screen",
        ),
        Node(
            package="rm_driver",
            executable="rm_driver_node",
            namespace="right",
            parameters=[right_params],
            output="screen",
        ),
        Node(
            package="rm_driver",
            executable="hand_control_service",
            namespace="right",
            parameters=[{
                "tool_path": tool_path,
                "arm_ip": right_params["arm_ip"],
                "tcp_port": right_params["tcp_port"],
            }],
            output="screen",
        ),
        Node(
            package="rm_driver",
            executable="dm_gripper_control_service",
            namespace="left",
            parameters=[gripper_params, {
                "arm_ip": left_params["arm_ip"],
                "tcp_port": left_params["tcp_port"],
            }],
            output="screen",
        ),
    ])
