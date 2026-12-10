"""Publish simulated RX75 status through the standard vendor ROS 2 interfaces."""

import argparse
from pathlib import Path
import sys

from .configuration import load_settings
from .sources.simulator import SimulatorSource
from .topic_mapping import arm_streams, default_mapping, status_topic

SCENARIOS = (
    "normal", "left_offline", "right_offline", "left_joint_fault", "right_force_loss", "left_near_limit",
)


class StatusPublisher:
    def __init__(self, node, settings, message_types):
        self.node = node
        self.arms = settings["arms"]
        self.message_types = message_types
        self.routes = default_mapping()["arms"]
        self.publishers = {}
        for side, config in self.arms.items():
            for stream in arm_streams(config):
                route = config["topics"][stream]
                base = self.routes[stream]
                if route["type"] != base["type"] or route["fields"] != base["fields"] or (
                    route.get("scale", 1) != 1 or "order" in route
                ):
                    raise ValueError(f"离线发布器的 {side}.{stream} 使用内置 RX75 消息定义")
                topic = status_topic(config, stream)
                self.publishers[side, stream] = node.create_publisher(message_types[stream], topic, 10)

    def publish(self, sample):
        publisher = self.publishers.get((sample.arm, sample.stream))
        if publisher is None:
            return
        message = self.message_types[sample.stream]()
        values = sample.values
        fields = self.routes[sample.stream]["fields"]
        if sample.stream == "joints":
            message.name = self.arms[sample.arm]["joint_names"]
            message.position = list(values)
            message.header.stamp = self.node.get_clock().now().to_msg()
        elif sample.stream == "wrench":
            for field, value in zip(fields["values"], values):
                setattr(message, field, float(value))
        elif "count" in fields:
            setattr(message, fields["values"], list(values))
            setattr(message, fields["count"], len(values))
        else:
            setattr(message, fields["values"], [float(value) for value in values])
        publisher.publish(message)


def main(argv=None):
    parser = argparse.ArgumentParser(description="离线发布 RX75 模拟状态话题")
    parser.add_argument("--config", type=Path, default=Path("config/rx75_offline.json"))
    parser.add_argument("--scenario", choices=SCENARIOS, default="normal")
    args = parser.parse_args(argv)

    try:
        settings = load_settings("ros2", args.config)
        if not settings.get("ros2_offline"):
            raise ValueError("请使用带 ros2_offline 标记的联调配置，例如 config/rx75_offline.json")
        import rclpy
        from rclpy.executors import ExternalShutdownException
        from rclpy.signals import SignalHandlerOptions
        from rosidl_runtime_py.utilities import get_message
        message_types = {stream: get_message(route["type"]) for stream, route in default_mapping()["arms"].items()}
    except ImportError as exc:
        print(f"请加载 ROS 2 Humble 和项目 install/setup.bash 后再运行：{exc}", file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        print(f"RX75 ROS 2 模拟发布器：{exc}", file=sys.stderr)
        return 1

    # Keep Python's SIGINT so the sampling thread stops before the ROS context closes.
    rclpy.init(args=[], signal_handler_options=SignalHandlerOptions.NO)
    node = None
    simulator = None
    try:
        node = rclpy.create_node("rx75_offline_status")
        publisher = StatusPublisher(node, settings, message_types)
        simulator = SimulatorSource(settings, publisher.publish)
        simulator.set_scenario(args.scenario)
        simulator.start()
        print(f"正在发布 ROS 2 模拟状态 · {args.scenario} · Ctrl+C 退出", flush=True)
        while rclpy.ok():
            rclpy.spin_once(node, timeout_sec=0.2)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    except ValueError as exc:
        print(f"RX75 ROS 2 模拟发布器：{exc}", file=sys.stderr)
        return 1
    finally:
        if simulator is not None:
            simulator.stop()
        if node is not None:
            node.destroy_node()
        rclpy.try_shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
