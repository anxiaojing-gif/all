# 合并默认配置和用户配置，校验双臂采集、界面刷新和末端设备参数。

import json
import math
from pathlib import Path

from .models import ARMS, STREAMS
from .sources.tools.settings import load_tool_settings
from .topic_mapping import configure_topics, driver_namespace


def _read_json(path):
    with path.open(encoding="utf-8") as file:
        return json.load(file)


def load_settings(mode, path=None):
    defaults = _read_json(Path(__file__).with_name("defaults.json"))[mode]
    tool_overrides = {}
    if path is not None:
        custom = _read_json(path)
        if not isinstance(custom, dict):
            raise ValueError("配置文件根节点须为对象")
        tool_overrides = custom.pop("tools", {})
        arms = custom.pop("arms", {})
        if not isinstance(arms, dict) or set(arms) - set(ARMS):
            raise ValueError("arms 须为对象，臂标识使用 left 和 right")
        for side, values in arms.items():
            if not isinstance(values, dict):
                raise ValueError(f"{side} 臂配置须为对象")
            defaults["arms"][side].update(values)
        defaults.update(custom)

    for key in ("sample_hz", "display_hz", "timeout_ms", "limit_margin_rad"):
        value = defaults[key]
        if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
            raise ValueError(f"{key} 须为有限正数")
    if defaults["sample_hz"] > 200 or defaults["display_hz"] > 120:
        raise ValueError("模拟采样率最多 200 Hz，界面刷新率最多 120 Hz")
    if defaults["timeout_ms"] <= 1000 / defaults["sample_hz"] and mode == "simulator":
        raise ValueError("模拟超时须大于一个采样周期")

    namespaces = set()
    for side, arm in defaults["arms"].items():
        names = arm["joint_names"]
        if not isinstance(names, list) or not names or any(
            not isinstance(name, str) or not name.strip() for name in names
        ) or len(set(names)) != len(names):
            raise ValueError(f"{side}.joint_names 须按轴顺序提供不同的关节名")
        if type(arm["force_enabled"]) is not bool or not isinstance(arm["force_frame"], str):
            raise ValueError(f"{side} 须提供布尔 force_enabled 与文本 force_frame")
        if arm["force_enabled"] and not arm["force_frame"].strip():
            raise ValueError(f"{side} 启用六维力后须配置 force_frame")
        topics = arm.get("topics", {})
        if mode != "ros2" and (not isinstance(topics, dict) or set(topics) - set(STREAMS) or any(
            not isinstance(topic, str) or not topic.strip() for topic in topics.values()
        )):
            raise ValueError(f"{side}.topics 须为已知数据流到非空话题名的对象")
        if mode == "ros2":
            namespace = driver_namespace(arm["namespace"])
            if namespace in namespaces:
                raise ValueError("左右臂须使用不同 ROS 2 命名空间")
            namespaces.add(namespace)
            arm["namespace"] = namespace
        limits = arm.get("limits_rad")
        if limits is not None and (
            not isinstance(limits, list) or len(limits) != len(names) or any(
                not isinstance(pair, list) or len(pair) != 2 or any(
                    type(value) not in (float, int) or not math.isfinite(value) for value in pair
                ) or pair[0] >= pair[1] for pair in limits
            )
        ):
            raise ValueError(f"{side}.limits_rad 须为每个关节提供有效的弧度上下限")
    offline = defaults.get("ros2_offline", False)
    if type(offline) is not bool or (offline and mode != "ros2"):
        raise ValueError("ros2_offline 是 ROS 2 离线配置的布尔选项")
    defaults["tools"] = load_tool_settings(mode, tool_overrides)
    if mode == "ros2":
        configure_topics(defaults)
    if offline and any(tool["enabled"] for tool in defaults["tools"].values()):
        raise ValueError("ROS 2 离线配置中的夹爪和灵巧手必须停用实机连接")
    return defaults
