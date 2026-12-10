"""Start only the root-level panel-control service node."""

from launch import LaunchDescription
from launch_ros.actions import Node


def generate_launch_description():
    return LaunchDescription([
        Node(
            package="rm_panel_control",
            executable="panel_control",
            output="screen",
        ),
    ])
