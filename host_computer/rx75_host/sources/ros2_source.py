# 将 ROS 2 双臂及末端状态消息转换为内部样本，并支持既有 RS485 读取入口。

"""Convert driver feedback for the monitor and publish the host ROS 2 interfaces."""

from collections.abc import Callable
from contextlib import ExitStack
from functools import partial
import logging
import math
from numbers import Integral, Real
from operator import attrgetter
from threading import Event, Thread
from time import monotonic_ns

from rx75_host.models import Sample, TOOL_ARMS, ToolSample, stream_size
from rx75_host.topic_mapping import arm_streams, driver_topic, status_topic
from .standard_topics import StandardPublisher
from .tools.arm_rs485 import ArmRs485, BACKEND, SERVICE
from .tools.ros_topics import ROS_TOPICS_BACKEND, gripper_position, gripper_state, hand_status


_LOGGER = logging.getLogger(__name__)


def _read_components(getters, message):
    return tuple(getter(message) for getter in getters)


def _input_channel(route, topic):
    from rosidl_runtime_py.utilities import get_message

    try:
        message_type = get_message(route["type"])
    except (AttributeError, ImportError, ValueError) as error:
        raise RuntimeError(f"{topic} 找不到 ROS 2 消息类型 {route['type']}，请加载对应工作区") from error
    example = message_type()
    readers = {}
    for field, path in route["fields"].items():
        getter = (
            attrgetter(path) if isinstance(path, str)
            else partial(_read_components, tuple(attrgetter(component) for component in path))
        )
        try:
            getter(example)
        except AttributeError as error:
            raise ValueError(f"{topic} 消息 {route['type']} 中找不到 {field} 对应的字段 {path}") from error
        readers[field] = getter
    return message_type, readers


def _arm_sample(side, stream, config, route, now, values, names=None, count=None, stamp=None):
    values = tuple(values)
    if count is not None and count != len(values):
        raise ValueError("字段长度与消息声明不一致")
    joint_names = config["joint_names"]
    if names is not None:
        positions = dict(zip(names, values))
        if len(names) != len(values) or len(positions) != len(names) or positions.keys() != set(joint_names):
            raise ValueError("关节名称或角度数量与配置不一致")
        values = tuple(positions[name] for name in joint_names)
    size = stream_size(stream, len(joint_names))
    if size is not None and len(values) != size:
        raise ValueError(f"期望 {size} 个值，收到 {len(values)} 个")
    if "order" in route:
        values = tuple(values[index] for index in route["order"])
    if stream in ("joint_errors", "arm_errors"):
        if any(not isinstance(value, Integral) or isinstance(value, bool) for value in values):
            raise ValueError("故障码须为非负 64 位整数")
        values = tuple(int(value) for value in values)
        if any(not 0 <= value < 2**63 for value in values):
            raise ValueError("故障码超出非负 64 位整数范围")
    else:
        if any(not isinstance(value, Real) or isinstance(value, bool) for value in values):
            raise ValueError("反馈须为数值")
        values = tuple(float(value) * route.get("scale", 1) for value in values)
        if not all(math.isfinite(value) for value in values):
            raise ValueError("数据包含非有限值")
    source_stamp_ns = None
    if stamp is not None:
        source_stamp_ns = (stamp.sec * 1_000_000_000 + stamp.nanosec) or None
    frame = config["force_frame"] if stream == "wrench" else None
    return Sample(side, stream, values, now, source_stamp_ns, frame)


class Ros2Source:
    """Receive status on an executor thread with its own ROS context."""

    def __init__(
        self, settings: dict, on_sample: Callable[[Sample], None],
        on_tool_sample: Callable[[ToolSample], None] | None = None,
    ):
        self._arms = settings["arms"]
        tools = settings.get("tools", {})
        self._rs485_tools = {
            device_id: config for device_id, config in tools.items()
            if config["enabled"] and config["backend"] == BACKEND
        }
        self._topic_tools = {
            device_id: config for device_id, config in tools.items()
            if config["enabled"] and config["backend"] == ROS_TOPICS_BACKEND
        }
        if self._topic_tools and on_tool_sample is None:
            raise ValueError("启用末端话题需要提供末端样本回调")
        self._gateways = {}
        self._on_sample = on_sample
        self._on_tool_sample = on_tool_sample
        self._resources = None
        self._invalid_streams = set()

    def start(self) -> None:
        if self._resources is not None:
            return
        try:
            import rclpy
            from rclpy.context import Context
            from rclpy.executors import ExternalShutdownException, SingleThreadedExecutor
            from rclpy.qos import QoSProfile, ReliabilityPolicy
        except ImportError as error:
            raise RuntimeError(
                "ROS 2 数据源依赖 Humble 和所配置的驱动消息包。"
                "请加载 ROS 2 与厂家工作区的 setup.bash，并使用系统 Python 3.10。"
            ) from error
        if self._rs485_tools:
            try:
                from rm_ros_interfaces.srv import ReadToolRegisters
            except ImportError as error:
                raise RuntimeError("请重新构建并加载包含 ReadToolRegisters 服务的厂家工作区。") from error

        # A best-effort reader works with both reliable and best-effort writers.
        # A one-sample queue keeps display data current if callback execution falls behind.
        qos = QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT)
        self._invalid_streams.clear()
        with ExitStack() as resources:
            context = Context()
            resources.callback(context.try_shutdown)
            rclpy.init(args=[], context=context)
            node = rclpy.create_node(
                "rx75_host_monitor",
                context=context,
                start_parameter_services=False,
                enable_rosout=False,
            )
            resources.callback(node.destroy_node)
            executor = SingleThreadedExecutor(context=context)
            resources.callback(executor.shutdown)
            executor.add_node(node)

            gateways = {}
            for device_id, config in self._rs485_tools.items():
                namespace = self._arms[TOOL_ARMS[device_id]]["namespace"]
                client = node.create_client(ReadToolRegisters, driver_topic(namespace, SERVICE))
                gateways[device_id] = ArmRs485(client, ReadToolRegisters.Request, config)

            output = StandardPublisher(node, self._arms, self._topic_tools)
            self._subscribe_arms(node, qos, output.publish_arm)
            self._subscribe_tools(node, qos, output.publish_tool)

            stop_event = Event()

            def run():
                try:
                    while not stop_event.is_set() and context.ok():
                        executor.spin_once(timeout_sec=0.1)
                except ExternalShutdownException:
                    return
                except Exception:
                    _LOGGER.exception("ROS 2 采集线程异常退出")

            worker = Thread(target=run, name="rx75-ros2")
            worker.start()

            def stop_worker():
                stop_event.set()
                worker.join()

            resources.callback(stop_worker)
            self._resources = resources.pop_all()
            self._gateways = gateways

    def tool_gateway(self, device_id):
        return self._gateways[device_id]

    def stop(self) -> None:
        if self._resources is not None:
            resources = self._resources
            self._resources = None
            resources.close()
            self._gateways.clear()

    def _subscribe_arms(self, node, qos, publish):
        def handle(sample):
            self._on_sample(sample)
            publish(sample)

        for side, config in self._arms.items():
            for stream in arm_streams(config):
                route = config["topics"][stream]
                topic = status_topic(config, stream)
                convert = partial(_arm_sample, side, stream, config, route)
                self._subscribe(node, qos, (side, stream), topic, route, convert, handle)

    def _subscribe_tools(self, node, qos, publish):
        def convert(device_id, extract, now, **fields):
            return tuple(ToolSample(device_id, data, now) for data in extract(**fields))

        def handle(samples):
            for sample in samples:
                self._on_tool_sample(sample)
                publish(sample)

        for device_id, config in self._topic_tools.items():
            namespace = self._arms[TOOL_ARMS[device_id]]["namespace"]
            if device_id == "left_gripper":
                extractors = {"position": gripper_position, "health": gripper_state}
            else:
                extractors = {"status": partial(hand_status, force_enabled=config["force_enabled"])}
            for stream, route in config["topics"].items():
                topic = driver_topic(namespace, route["topic"])
                converter = partial(convert, device_id, extractors[stream])
                self._subscribe(node, qos, (device_id, stream), topic, route, converter, handle)

    def _subscribe(self, node, qos, key, topic, route, convert, handle):
        message_type, readers = _input_channel(route, topic)

        def received(message):
            now = monotonic_ns()
            try:
                sample = convert(now, **{field: getter(message) for field, getter in readers.items()})
            except (AttributeError, OverflowError, TypeError, ValueError) as error:
                if key not in self._invalid_streams:
                    _LOGGER.warning("%s (%s.%s) 数据无效：%s", topic, *key, error)
                self._invalid_streams.add(key)
                return
            self._invalid_streams.discard(key)
            handle(sample)

        node.create_subscription(message_type, topic, received, qos)
