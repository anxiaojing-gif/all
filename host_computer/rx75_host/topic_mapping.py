"""Resolve driver topic definitions independently of the ROS 2 runtime."""

import json
import math
from pathlib import Path
import re

from .models import TOOL_ARMS
from .sources.tools.ros_topics import ROS_TOPICS_BACKEND


HOST_NAMESPACE = "/rx75_host"
_TOKEN = r"[A-Za-z_][A-Za-z_0-9]*"
_TOPIC = re.compile(rf"/?{_TOKEN}(?:/{_TOKEN})*")
_MESSAGE = re.compile(rf"{_TOKEN}/msg/{_TOKEN}")
_FIELD = re.compile(rf"{_TOKEN}(?:\.{_TOKEN})*")

TOOL_FIELDS = {
    "left_gripper": {"position": {"position"}, "health": {"state"}},
    "right_hand": {"status": {"angles", "positions", "states", "error"}},
}


def default_mapping():
    path = Path(__file__).with_name("rx75_topic_mapping.json")
    return json.loads(path.read_text(encoding="utf-8"))


def driver_topic(namespace, topic):
    return topic if topic.startswith("/") else f"{namespace}/{topic}"


def driver_namespace(value):
    if not isinstance(value, str) or not _TOPIC.fullmatch(value.strip("/")):
        raise ValueError("namespace 须为有效的 ROS 2 驱动命名空间")
    return "/" + value.strip("/")


def status_topic(config, stream):
    route = config["topics"][stream]
    return None if route is None else driver_topic(config["namespace"], route["topic"])


def arm_streams(config):
    return (
        stream for stream, route in config["topics"].items()
        if route is not None and (stream != "wrench" or config["force_enabled"])
    )


def _routes(defaults, overrides, namespace, label, *, tool=None, force_enabled=False, dof=None):
    if not isinstance(overrides, dict) or overrides.keys() - defaults.keys():
        raise ValueError(f"{label}.topics 须为已知数据流到话题定义的对象")
    result = {}
    for stream, default in defaults.items():
        value = overrides.get(stream, {})
        name = f"{label}.topics.{stream}"
        if value is None and tool is None and stream != "joints":
            if stream == "wrench" and force_enabled:
                raise ValueError(f"{name} 在启用六维力时须配置输入话题")
            result[stream] = None
            continue
        if isinstance(value, str):
            value = {"topic": value}
        options = {"topic", "type", "fields"}
        if tool is None:
            if stream not in ("joint_errors", "arm_errors"):
                options.add("scale")
            if stream not in ("wrench", "arm_errors"):
                options.add("order")
        if not isinstance(value, dict) or value.keys() - options:
            raise ValueError(f"{name} 的话题定义含有无效选项")
        if value.get("type", default["type"]) != default["type"] and "fields" not in value:
            raise ValueError(f"{name} 更换消息类型时须配置 fields")
        route = {**default, **value}
        topic = route["topic"]
        if not isinstance(topic, str) or not _TOPIC.fullmatch(topic):
            raise ValueError(f"{name}.topic 须为有效的 ROS 2 话题名")
        resolved = driver_topic(namespace, topic)
        if resolved == HOST_NAMESPACE or resolved.startswith(HOST_NAMESPACE + "/"):
            raise ValueError(f"{name}.topic 须使用 {HOST_NAMESPACE} 之外的驱动话题")
        message_type = route["type"]
        if not isinstance(message_type, str) or not _MESSAGE.fullmatch(message_type):
            raise ValueError(f"{name}.type 须为 package/msg/Message")

        required = {"values"}
        optional = {"count", "stamp"}
        if stream == "joints":
            optional.add("names")
        if tool is not None:
            required = TOOL_FIELDS[tool][stream].copy()
            optional = {"forces"} if tool == "right_hand" else set()
            if tool == "right_hand" and force_enabled:
                required.add("forces")
        fields = route["fields"]
        if not isinstance(fields, dict) or required - fields.keys() or fields.keys() - (required | optional):
            raise ValueError(f"{name}.fields 须包含 {', '.join(sorted(required))}，并使用已知字段")
        for key, paths in fields.items():
            if key == "values" and isinstance(paths, list) and paths:
                entries = paths
            else:
                entries = [paths]
            if any(not isinstance(path, str) or not _FIELD.fullmatch(path) for path in entries):
                raise ValueError(f"{name}.fields.{key} 须填写有效的消息字段路径")
        scale = route.get("scale", 1)
        if type(scale) not in (int, float) or not math.isfinite(scale) or scale == 0:
            raise ValueError(f"{name}.scale 须为非零有限数")
        if "order" in route:
            order = route["order"]
            if "names" in fields or not isinstance(order, list) or len(order) != dof or any(
                type(index) is not int or not 0 <= index < dof for index in order
            ) or len(set(order)) != dof:
                raise ValueError(f"{name}.order 须为 {dof} 个从 0 开始的关节索引排列，且不能和 names 同用")
        result[stream] = route
    return result


def configure_topics(settings):
    mapping = default_mapping()
    for side, arm in settings["arms"].items():
        arm["topics"] = _routes(
            mapping["arms"], arm.get("topics", {}), arm["namespace"], f"arms.{side}",
            force_enabled=arm["force_enabled"], dof=len(arm["joint_names"]),
        )
    for device_id, tool in settings["tools"].items():
        if tool["backend"] != ROS_TOPICS_BACKEND:
            continue
        side = TOOL_ARMS[device_id]
        tool["topics"] = _routes(
            mapping["tools"][device_id], tool["topics"], settings["arms"][side]["namespace"],
            f"tools.{device_id}", tool=device_id, force_enabled=tool.get("force_enabled", False),
        )
