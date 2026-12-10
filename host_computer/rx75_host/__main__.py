# 解析启动参数并初始化监控与数据源，随后运行桌面界面或终端模式。

import argparse
from contextlib import ExitStack
import math
from pathlib import Path
import sys
import time

from .configuration import load_settings
from .models import TOOL_LABELS
from .services.monitor import Monitor
from .sources.base import SampleSource
from .sources.simulator import SCENARIOS, SimulatorSource

ARM_LABELS = {"left": "左臂", "right": "右臂"}
STATUS_LABELS = {"online": "模拟在线", "receiving": "收到 ROS 数据", "stale": "反馈超时", "waiting": "等待反馈"}
STATUS_LABELS.update(limited="异常", disabled="未启用")
CHECK_LABELS = {"pass": "通过", "unverified": "待验证实机", "fail": "失败", "pending": "等待", "skipped": "未启用"}
DEVICE_LABELS = {**ARM_LABELS, **TOOL_LABELS}


def _headless(monitor, duration):
    started = time.monotonic()
    previous = None
    while True:
        snapshot = monitor.snapshot()
        statuses = tuple(
            (side, state["status"], state["self_check"], tuple(fault["code"] for fault in state["faults"]))
            for side, state in {**snapshot["arms"], **snapshot["tools"]}.items()
        )
        if statuses != previous:
            for side, status, check, faults in statuses:
                status_label = STATUS_LABELS[status]
                if status == "online" and snapshot["mode"] != "simulator":
                    status_label = "在线"
                print(
                    f"{DEVICE_LABELS[side]} {status_label} · 自检{CHECK_LABELS[check]} · "
                    f"故障 {'、'.join(faults) or '无'}",
                    flush=True,
                )
            previous = statuses
        if duration is not None and time.monotonic() - started >= duration:
            return
        time.sleep(0.05)


def _hardware_tools(settings, monitor, ros_source):
    from .sources.tools.arm_rs485 import BACKEND, read_rs485_gripper
    from .sources.tools.base import PollingTool
    from .sources.tools.daimon_gripper import DaimonTransport, read_gripper
    from .sources.tools.rh56f1_hand import HandSerial, read_hand
    from .sources.tools.ros_topics import ROS_TOPICS_BACKEND

    adapters = {"left_gripper": (DaimonTransport, read_gripper), "right_hand": (HandSerial, read_hand)}
    for device_id, config in settings["tools"].items():
        if not config["enabled"] or config["backend"] == ROS_TOPICS_BACKEND:
            continue
        if config["backend"] == BACKEND:
            connect = lambda _, device=device_id: ros_source.tool_gateway(device)
            read = read_rs485_gripper if device_id == "left_gripper" else read_hand
        else:
            connect, read = adapters[device_id]
        yield PollingTool(device_id, config, connect, read, monitor.ingest_tool, monitor.report_tool_error)


def main(argv=None):
    parser = argparse.ArgumentParser(description="双 RX75 上位机")
    parser.add_argument("--mode", choices=("simulator", "ros2"), default="simulator")
    parser.add_argument("--config", type=Path, help="JSON 配置文件")
    parser.add_argument("--headless", action="store_true", help="终端模式")
    parser.add_argument("--duration", type=float, help="终端模式运行秒数")
    parser.add_argument("--scenario", choices=SCENARIOS, default="normal", help="模拟场景")
    parser.add_argument("--log", type=Path, default=Path.cwd() / "logs" / "events.jsonl",
                        help="JSONL 日志路径")
    parser.add_argument("--export", type=Path, help="退出时导出本次会话事件 CSV")
    args = parser.parse_args(argv)
    if args.duration is not None and (
        not args.headless or not math.isfinite(args.duration) or args.duration <= 0
    ):
        parser.error("--duration 须为终端模式下的有限正数")
    if args.mode == "ros2" and args.scenario != "normal":
        parser.error("--scenario 只用于模拟模式")

    try:
        settings = load_settings(args.mode, args.config)
        settings["scenario"] = args.scenario
        if not args.headless:
            try:
                from .ui import run_ui
            except ModuleNotFoundError as exc:
                if exc.name != "PySide6":
                    raise
                raise RuntimeError("桌面模式依赖 PySide6，请安装 .[gui] 或添加 --headless") from exc

        monitor = Monitor(args.mode, settings, args.log)
        try:
            source: SampleSource
            if args.mode == "ros2":
                from .sources.ros2_source import Ros2Source
                source = Ros2Source(settings, monitor.ingest, monitor.ingest_tool)
            else:
                simulator = SimulatorSource(settings, monitor.ingest, monitor.ingest_tool)
                simulator.set_scenario(args.scenario)
                source = simulator
            try:
                with ExitStack() as running:
                    running.callback(source.stop)
                    source.start()
                    if args.mode == "ros2":
                        for tool in _hardware_tools(settings, monitor, source):
                            running.callback(tool.stop)
                            tool.start()
                    if args.headless:
                        _headless(monitor, args.duration)
                        result = 0
                    else:
                        result = run_ui(monitor, source, settings)
            except KeyboardInterrupt:
                result = 130
            if args.export is not None:
                monitor.export_events(args.export)
        finally:
            monitor.close()

        recording_error = monitor.recording_error
        if recording_error is not None:
            print(f"日志写入失败：{recording_error}", file=sys.stderr)
            return 1
        return result
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"RX75 上位机：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
