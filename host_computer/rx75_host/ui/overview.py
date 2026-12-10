from math import degrees

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..models import TOOL_LABELS
from ..sources.tools.ros_topics import ROS_TOPICS_BACKEND


ARM_LABELS = {"left": "左臂", "right": "右臂"}
ARM_STATUS = {"waiting": "等待反馈", "receiving": "收到话题", "stale": "反馈超时", "online": "在线"}
TOOL_STATUS = {
    "waiting": "等待反馈", "online": "在线", "stale": "反馈超时",
    "limited": "存在异常", "disabled": "未启用", "receiving": "收到话题",
}
CHECK_STATUS = {
    "pending": "等待检查",
    "pass": "通过",
    "fail": "未通过",
    "unverified": "待核验",
    "skipped": "未启用",
}
STREAM_STATUS = {
    "waiting": "等待反馈",
    "valid": "已接收",
    "stale": "已过期",
    "unsupported": "未配置",
}

OVERVIEW_STYLE = """
QScrollArea#overviewScroll { border: none; background: transparent; }
QWidget#overviewBody { background: transparent; }
QLabel#overviewPanelTitle { color: #14243A; font-size: 16px; font-weight: 700; }
QLabel#overviewKpi { color: #14243A; font-size: 29px; font-weight: 750; }
QLabel#overviewKpi[state="alert"] { color: #B62F39; }
QLabel#overviewCaption { color: #51647B; font-size: 12px; }
QLabel#overviewValue { color: #14243A; font-size: 15px; font-weight: 700; }
QLabel#overviewSide {
    color: #165DE8;
    background: #EAF1FF;
    border-radius: 7px;
    font-size: 15px;
    font-weight: 750;
}
QLabel#overviewSide[side="right"] { color: #047B70; background: #E2F5F1; }
QFrame#overviewDivider { background: #E7EDF3; border: none; max-height: 1px; }
QFrame#overviewAxisCell { background: #F3F6FB; border-radius: 5px; border: none; }
QLabel#overviewAxisLabel { color: #51647B; font-size: 11px; font-weight: 650; }
QLabel#overviewAxisValue { color: #243953; font-size: 14px; font-weight: 700; }
QLabel#overviewBadge { background: #EEF2F7; color: #4B5F77; font-size: 12px;
                       border-radius: 5px; padding: 4px 8px; font-weight: 700; }
QLabel#overviewBadge[state="online"], QLabel#overviewBadge[state="receiving"] {
    background: #E3F4EB; color: #166142;
}
QLabel#overviewBadge[state="stale"] { background: #FFE8E8; color: #9B2D34; }
QLabel#overviewBadge[state="limited"] { background: #FFF2D6; color: #8A560B; }
QPushButton#overviewLink { color: #165DE8; background: transparent; border: 1px solid transparent;
                           padding: 4px 7px; border-radius: 5px; font-weight: 650; }
QPushButton#overviewLink:hover, QPushButton#overviewLink:focus { background: #EAF1FF; color: #104BC2; }
QPushButton#overviewAlarmCode {
    color: #243953; background: transparent; border: 1px solid transparent;
    border-radius: 4px; padding: 2px 4px; font-size: 13px; font-weight: 700;
}
QPushButton#overviewAlarmCode[state="alert"] { color: #B62F39; }
QPushButton#overviewAlarmCode:hover, QPushButton#overviewAlarmCode:focus { background: #EAF1FF; }
"""


def describe_stream(sample):
    status = sample.get("status", "waiting")
    label = STREAM_STATUS.get(status, status)
    age_ms = sample.get("age_ms")
    if age_ms is None:
        return label
    return f"{label} · {age_ms:.0f} ms"


def _label(text="", style=None):
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    if style:
        label.setObjectName(style)
    return label


def _panel_layout(widget, *, margin=16, spacing=10):
    widget.setObjectName("panel")
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(margin, margin, margin, margin)
    layout.setSpacing(spacing)
    return layout


def _link(text, navigate, destination):
    button = QPushButton(text)
    button.setObjectName("overviewLink")
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.clicked.connect(lambda: navigate(destination))
    return button


def _section(title, action):
    row = QHBoxLayout()
    row.addWidget(_label(title, "overviewPanelTitle"))
    row.addStretch()
    row.addWidget(action)
    return row


def _state(label, state):
    if label.property("state") != state:
        label.setProperty("state", state)
        label.style().unpolish(label)
        label.style().polish(label)


def _divider():
    divider = QFrame()
    divider.setObjectName("overviewDivider")
    divider.setFixedHeight(1)
    return divider


class SummaryCard(QFrame):
    def __init__(self, title):
        super().__init__()
        layout = _panel_layout(self, margin=12, spacing=2)
        layout.addWidget(_label(title, "overviewCaption"))
        self.value = _label("—", "overviewKpi")
        layout.addWidget(self.value)
        self.detail = _label("等待反馈", "overviewCaption")
        layout.addWidget(self.detail)

    def refresh(self, value, detail, *, alert=False):
        self.value.setText(value)
        self.detail.setText(detail)
        _state(self.value, "alert" if alert else "normal")


class ArmOverview(QFrame):
    def __init__(self, side, joint_count):
        super().__init__()
        self.setAccessibleName(f"{ARM_LABELS[side]} RX75 状态")
        panel = _panel_layout(self, spacing=9)

        header = QHBoxLayout()
        header.setSpacing(10)
        side_mark = _label("L" if side == "left" else "R", "overviewSide")
        side_mark.setProperty("side", side)
        side_mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        side_mark.setFixedSize(34, 34)
        header.addWidget(side_mark)
        names = QVBoxLayout()
        names.setSpacing(1)
        names.addWidget(_label(ARM_LABELS[side], "overviewPanelTitle"))
        names.addWidget(_label(f"{joint_count} 轴", "overviewCaption"))
        header.addLayout(names)
        header.addStretch(1)
        self.status = _label("等待反馈", "overviewBadge")
        header.addWidget(self.status)
        panel.addLayout(header)

        checks = QHBoxLayout()
        checks.setSpacing(12)
        self.check = _label("", "overviewCaption")
        self.wrench = _label("", "overviewCaption")
        checks.addWidget(self.check)
        checks.addStretch(1)
        checks.addWidget(self.wrench)
        panel.addLayout(checks)
        panel.addWidget(_divider())

        axes_header = QHBoxLayout()
        axes_header.addWidget(_label("关节角度 (°)", "overviewCaption"))
        axes_header.addStretch()
        self.age = _label("等待反馈", "overviewCaption")
        axes_header.addWidget(self.age)
        panel.addLayout(axes_header)

        axes = QHBoxLayout()
        axes.setSpacing(5)
        self.angles = []
        for index in range(joint_count):
            cell = QFrame()
            cell.setObjectName("overviewAxisCell")
            layout = QVBoxLayout(cell)
            layout.setContentsMargins(3, 5, 3, 5)
            layout.setSpacing(2)
            name = _label(f"J{index + 1}", "overviewAxisLabel")
            value = _label("—", "overviewAxisValue")
            for label in (name, value):
                label.setAlignment(Qt.AlignmentFlag.AlignCenter)
                layout.addWidget(label)
            axes.addWidget(cell, 1)
            self.angles.append(value)
        panel.addLayout(axes)

        metrics = QGridLayout()
        metrics.setHorizontalSpacing(10)
        metrics.setVerticalSpacing(1)
        self.electrical = {}
        for i, (key, name) in enumerate((
            ("electrical_voltage", "关节电压"),
            ("electrical_current", "关节电流"),
            ("electrical_temperature", "最高温度"),
            ("power", "整机供电"),
        )):
            metrics.addWidget(_label(name, "overviewCaption"), 0, i)
            value = _label("—", "overviewValue")
            metrics.addWidget(value, 1, i)
            metrics.setColumnStretch(i, 1)
            self.electrical[key] = value
        panel.addLayout(metrics)

    def refresh(self, arm):
        status = arm["status"]
        self.status.setText(ARM_STATUS.get(status, status))
        _state(self.status, status)
        if status == "receiving":
            self.status.setToolTip("已收到 ROS 2 话题。设备采样是否持续更新待核验。")
        else:
            self.status.setToolTip("")

        check = CHECK_STATUS[arm["self_check"]]
        self.check.setText(f"静态自检  {check}")
        streams = arm["streams"]
        joint = streams["joints"]
        self.age.setText(describe_stream(joint))
        values = joint["values"] if joint["status"] == "valid" else ()
        for index, label in enumerate(self.angles):
            label.setText(f"{degrees(values[index]):.1f}" if index < len(values) else "—")
        self.wrench.setText(f"六维力  {describe_stream(streams['wrench'])}")
        for stream, unit in (
            ("electrical_voltage", "V"), ("electrical_current", "mA"),
            ("electrical_temperature", "°C"),
        ):
            sample = streams[stream]
            values = sample["values"]
            label = self.electrical[stream]
            label.setToolTip(describe_stream(sample))
            if sample["status"] != "valid" or not values:
                label.setText("—")
            elif stream == "electrical_temperature":
                label.setText(f"{max(values):.1f} {unit}")
            elif stream == "electrical_current":
                label.setText(f"{min(values):.0f}–{max(values):.0f} {unit}")
            else:
                label.setText(f"{min(values):.1f}–{max(values):.1f} {unit}")
        power = arm["power_status"]
        self.electrical["power"].setText("未知" if power == "unknown" else power)


class ToolSummary(QFrame):
    def __init__(self, navigate):
        super().__init__()
        layout = _panel_layout(self, margin=14, spacing=7)
        layout.addLayout(_section("末端设备", _link("查看末端 →", navigate, "tools")))
        self.devices = {}
        for device, name in TOOL_LABELS.items():
            row = QHBoxLayout()
            row.setSpacing(10)
            names = QVBoxLayout()
            names.setSpacing(1)
            names.addWidget(_label(name, "overviewValue"))
            model = _label("", "overviewCaption")
            names.addWidget(model)
            row.addLayout(names)
            data = _label("—", "overviewCaption")
            row.addStretch(1)
            row.addWidget(data)
            status = _label("未启用", "overviewBadge")
            row.addWidget(status)
            layout.addLayout(row)
            self.devices[device] = (model, data, status)
            if device == "left_gripper":
                layout.addWidget(_divider())

    def refresh(self, tools):
        for device, (model, data, badge) in self.devices.items():
            state = tools.get(device, {})
            ros_feedback = state.get("source") == ROS_TOPICS_BACKEND
            if device == "left_gripper":
                model.setText("AG95 协议" if ros_feedback else "戴盟 DM-TacG-W2M")
            else:
                model.setText("因时 RH56F1")
            status = state.get("status", "disabled")
            badge.setText(TOOL_STATUS.get(status, status))
            _state(badge, status)

            group = state.get("groups", {}).get("position", {})
            if group.get("status") == "valid":
                sample = group["sample"].data
                if device == "left_gripper" and sample.opening_percent is not None:
                    data.setText(f"开度 {sample.opening_percent:.0f}%")
                elif device == "right_hand":
                    angles = sample.angles_raw if ros_feedback else sample.angles_deg
                    data.setText(f"{len(angles)} 轴反馈")
                else:
                    data.setText(f"编码器 {sample.encoder}")
            elif group.get("age_ms") is not None:
                data.setText(f"{group['age_ms']:.0f} ms 前")
            else:
                data.setText("—")


class AlarmSummary(QFrame):
    def __init__(self, navigate):
        super().__init__()
        self.last_events = None
        layout = _panel_layout(self, margin=14, spacing=7)
        layout.addLayout(_section("最近告警", _link("查看事件 →", navigate, "diagnostics")))
        self.empty = _label("本次会话暂无告警。", "overviewCaption")
        layout.addWidget(self.empty)
        self.rows = []
        for _ in range(3):
            row = QFrame()
            line = QHBoxLayout(row)
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(9)
            code = QPushButton()
            code.setObjectName("overviewAlarmCode")
            code.setCursor(Qt.CursorShape.PointingHandCursor)
            code.clicked.connect(lambda checked=False, button=code: navigate("diagnostics", button.property("device")))
            name = _label("", "overviewCaption")
            time = _label("", "overviewCaption")
            line.addWidget(code)
            line.addWidget(name)
            line.addStretch()
            line.addWidget(time)
            row.hide()
            layout.addWidget(row)
            self.rows.append((row, code, name, time))
        layout.addStretch(1)

    def refresh(self, events):
        recent = []
        for event in reversed(events):
            if event["action"] in ("raised", "updated", "cleared"):
                recent.append(event)
                if len(recent) == len(self.rows):
                    break
        if recent == self.last_events:
            return
        self.last_events = recent
        self.empty.setVisible(not recent)
        actions = {"raised": "触发", "updated": "更新", "cleared": "恢复"}
        for index, (row, code, name, time) in enumerate(self.rows):
            if index < len(recent):
                event = recent[index]
                device = TOOL_LABELS.get(event.get("device_id"), ARM_LABELS.get(event["arm"], event["arm"]))
                code.setText(event["code"])
                code.setProperty("device", event.get("device_id", event["arm"]))
                action = event["action"]
                _state(code, "alert" if action == "raised" else "normal")
                name.setText(f"{device} · {actions[action]}")
                time.setText(event["timestamp"][11:19])
                row.setToolTip(event["detail"])
            row.setVisible(index < len(recent))


class OverviewPage(QWidget):
    def __init__(self, navigate, joint_counts):
        super().__init__()
        self.setStyleSheet(OVERVIEW_STYLE)
        page = QVBoxLayout(self)
        page.setContentsMargins(0, 0, 0, 0)
        area = QScrollArea()
        area.setObjectName("overviewScroll")
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        page.addWidget(area)
        body = QWidget()
        body.setObjectName("overviewBody")
        body.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        area.setWidget(body)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 2, 2, 2)
        layout.setSpacing(13)

        summary = QHBoxLayout()
        summary.setSpacing(12)
        self.feedback = SummaryCard("机械臂反馈")
        self.force = SummaryCard("六维力反馈")
        self.checks = SummaryCard("通过静态自检")
        self.alarms = SummaryCard("当前告警")
        for card in (self.feedback, self.force, self.checks, self.alarms):
            summary.addWidget(card, 1)
        layout.addLayout(summary)

        layout.addLayout(_section("双臂状态", _link("查看实时数据 →", navigate, "telemetry")))
        arm_row = QHBoxLayout()
        arm_row.setSpacing(12)
        self.cards = {side: ArmOverview(side, joint_counts[side]) for side in ARM_LABELS}
        for card in self.cards.values():
            arm_row.addWidget(card, 1)
        layout.addLayout(arm_row)

        info = QHBoxLayout()
        info.setSpacing(12)
        self.tools = ToolSummary(navigate)
        self.recent_alarms = AlarmSummary(navigate)
        info.addWidget(self.tools, 1)
        info.addWidget(self.recent_alarms, 1)
        layout.addLayout(info)
        layout.addStretch(1)

    def refresh(self, snapshot):
        arms = snapshot["arms"]
        tools = snapshot["tools"]
        devices = tuple(arms.values()) + tuple(state for state in tools.values() if state["status"] != "disabled")
        ready = sum(arm["status"] in ("online", "receiving") for arm in arms.values())
        unreachable = sum(arm["status"] == "stale" for arm in arms.values())
        self.feedback.refresh(
            f"{ready} / {len(arms)}",
            f"{unreachable} 臂反馈超时" if unreachable else "关节反馈",
            alert=bool(unreachable),
        )
        force = [arm["streams"]["wrench"]["status"] for arm in arms.values()]
        enabled = sum(status != "unsupported" for status in force)
        self.force.refresh(
            f"{force.count('valid')} / {enabled}" if enabled else "—",
            f"{force.count('stale')} 路已过期" if "stale" in force else (
                f"{enabled} 路已启用" if enabled else "未配置六维力反馈"
            ),
            alert="stale" in force,
        )
        checks = [device["self_check"] for device in devices]
        detail = " · ".join(
            f"{checks.count(status)} {label}" for status, label in (
                ("fail", "未通过"), ("unverified", "待核验"), ("pending", "等待"),
            ) if status in checks
        )
        self.checks.refresh(
            f"{checks.count('pass')} / {len(devices)}", detail or "已启用设备", alert="fail" in checks
        )
        alerts = sum(len(device["faults"]) for device in devices)
        faulted = sum(bool(device["faults"]) for device in devices)
        self.alarms.refresh(str(alerts), f"{faulted} 台设备受影响" if faulted else "暂无活动告警", alert=bool(alerts))

        for side, card in self.cards.items():
            card.refresh(arms[side])
        self.tools.refresh(tools)
        self.recent_alarms.refresh(snapshot["events"])
