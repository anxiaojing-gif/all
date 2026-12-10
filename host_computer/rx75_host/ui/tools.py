from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QGridLayout,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..models import HAND_AXES, TOOL_LABELS
from ..sources.tools.ros_topics import ROS_TOPICS_BACKEND
from .overview import CHECK_STATUS, TOOL_STATUS

ACTION_STATUS = {
    None: "未开始", "sent": "已发送", "running": "执行中",
    "completed": "完成", "failed": "失败", "timeout": "超时",
}
SOURCES = {
    "simulator": "内置模拟",
    "daimon_grpc": "戴盟 gRPC / CAN",
    "inspire_serial": "因时 RS485",
    "modbus_rtu": "Modbus RTU",
    "rx75_modbus_rtu": "经 RX75 读取 RS485",
    ROS_TOPICS_BACKEND: "ROS 2 状态话题",
}
GRIPPER_STATES = {0: "运动中", 1: "到达位置", 2: "夹住物体", 3: "物体掉落"}


class PositionLabel(QLabel):
    def __init__(self, paint_sample):
        super().__init__()
        self.stamp = None
        self.paint_sample = paint_sample

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.stamp is not None:
            self.paint_sample(self.stamp)


class HandTable(QTableWidget):
    def __init__(self, paint_sample, ros_feedback):
        super().__init__(len(HAND_AXES), 5)
        self.stamp = None
        self.paint_sample = paint_sample
        self.ros_feedback = ros_feedback
        headers = (
            ("自由度", "角度原始值", "位置原始值", "受力 (mN)", "状态码")
            if ros_feedback else ("自由度", "角度 (°)", "受力 (g)", "状态", "故障码")
        )
        self.setHorizontalHeaderLabels(headers)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setAlternatingRowColors(True)
        self.setShowGrid(False)
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(32)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.setMinimumHeight(242)
        for row, axis in enumerate(HAND_AXES):
            self.setItem(row, 0, QTableWidgetItem(axis))
            for column in range(1, 5):
                item = QTableWidgetItem("—")
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.setItem(row, column, item)

    def update_values(self, position, force, health):
        self.stamp = position.received_ns if position else None
        states = tuple(map(str, health.data.axis_states)) if health else ()
        if self.ros_feedback:
            columns = (
                tuple(map(str, position.data.angles_raw)) if position else (),
                tuple(map(str, position.data.positions_raw)) if position else (),
                tuple(map(str, force.data.values_mn)) if force else (),
                states,
            )
        else:
            columns = (
                [f"{value:.1f}" for value in position.data.angles_deg] if position else (),
                tuple(map(str, force.data.values_g)) if force else (),
                states,
                [f"0x{value:X}" for value in health.data.raw_codes] if health else (),
            )
        for column, values in enumerate(columns, start=1):
            for row in range(len(HAND_AXES)):
                value = values[row] if row < len(values) else "—"
                cell = self.item(row, column)
                if cell.text() != value:
                    cell.setText(value)
        if self.stamp is not None:
            self.viewport().update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.stamp is not None:
            self.paint_sample(self.stamp)


def _label(text="", name=""):
    label = QLabel(text)
    label.setObjectName(name)
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label


def _valid(groups, group):
    item = groups.get(group)
    return item["sample"] if item and item["status"] == "valid" else None


class ToolCard(QFrame):
    def __init__(self, device_id, source, record_display, request_action):
        super().__init__()
        self.setObjectName("panel")
        self.device_id = device_id
        self.gripper = device_id == "left_gripper"
        self.ros_feedback = source == ROS_TOPICS_BACKEND
        self.request_action = request_action
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 17, 18, 17)
        layout.setSpacing(13)

        heading = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(3)
        titles.addWidget(_label(TOOL_LABELS[device_id], "panelTitle"))
        model = "RH56F1"
        if self.gripper:
            model = "AG95 协议" if self.ros_feedback else "DM-TacG-W2M"
        titles.addWidget(_label(model, "muted"))
        heading.addLayout(titles, 1)
        self.status = _label("", "statusLabel")
        heading.addWidget(self.status, alignment=Qt.AlignmentFlag.AlignTop)
        layout.addLayout(heading)

        report_paint = lambda stamp: record_display(device_id, stamp)
        if self.gripper:
            layout.addWidget(_label("实际开度", "sectionTitle"))
            self.position = PositionLabel(report_paint)
            self.position.setObjectName("metricValue")
            layout.addWidget(self.position)
            self.opening = QProgressBar()
            self.opening.setRange(0, 100)
            self.opening.setTextVisible(False)
            layout.addWidget(self.opening)
        else:
            self.table = HandTable(report_paint, self.ros_feedback)
            layout.addWidget(self.table)

        self.fields = {}
        fields = QGridLayout()
        fields.setVerticalSpacing(8)
        fields.setHorizontalSpacing(14)
        definitions = [
            ("source", "接口"), ("check", "静态自检"),
            ("age", "数据年龄"), ("power", "设备供电"),
        ]
        if self.gripper and self.ros_feedback:
            definitions.extend((("position_raw", "位置原始值"), ("gripper_state", "夹持状态")))
        elif self.gripper:
            definitions.extend((
                ("encoder", "原始编码器"), ("temperature", "温度"),
                ("current", "电流原始值"), ("fault", "厂家故障码"),
            ))
        elif self.ros_feedback:
            definitions.append(("device_fault", "整手错误标志"))
        for index, (key, title) in enumerate(definitions):
            row, column = divmod(index, 2)
            field = QVBoxLayout()
            field.setSpacing(3)
            field.addWidget(_label(title, "muted"))
            value = _label("—")
            value.setWordWrap(True)
            field.addWidget(value)
            fields.addLayout(field, row, column)
            self.fields[key] = value
        fields.setColumnStretch(0, 1)
        fields.setColumnStretch(1, 1)
        layout.addLayout(fields)
        if self.ros_feedback:
            self.fields["check"].setToolTip(
                "当前话题提供夹持状态。夹爪故障诊断需另行核验。" if self.gripper else
                "驱动可重发缓存。设备采样是否持续更新需在现场核验。"
            )

        self.error = _label("", "recordingError")
        self.error.setWordWrap(True)
        self.error.hide()
        layout.addWidget(self.error)
        self.buttons = []
        if request_action is not None:
            self._build_controls(layout)
        layout.addStretch(1)

    def _build_controls(self, layout):
        frame = QFrame()
        frame.setObjectName("infoStrip")
        controls = QVBoxLayout(frame)
        controls.setContentsMargins(12, 10, 12, 10)
        controls.setSpacing(8)
        title = QHBoxLayout()
        title.addWidget(_label("模拟动作自检", "sectionTitle"), 1)
        self.action = _label("", "muted")
        title.addWidget(self.action)
        controls.addLayout(title)
        row = QHBoxLayout()
        choices = (("模拟打开", 85), ("模拟闭合", 25)) if self.gripper else (
            ("模拟指定姿态", (150, 150, 150, 150, 125, 135)),
        )
        for label, target in choices:
            button = QPushButton(label)
            button.clicked.connect(lambda checked=False, value=target: self._submit(value))
            self.buttons.append(button)
            row.addWidget(button)
        row.addStretch(1)
        controls.addLayout(row)
        if self.gripper:
            target_row = QHBoxLayout()
            target_label = _label("目标开度")
            self.target = QSpinBox()
            self.target.setRange(0, 100)
            self.target.setValue(50)
            self.target.setSuffix(" %")
            target_label.setBuddy(self.target)
            move = QPushButton("执行")
            move.clicked.connect(lambda: self._submit(self.target.value()))
            self.buttons.append(move)
            target_row.addWidget(target_label)
            target_row.addWidget(self.target, 1)
            target_row.addWidget(move)
            controls.addLayout(target_row)
        self.command_error = _label("", "recordingError")
        self.command_error.setWordWrap(True)
        self.command_error.hide()
        controls.addWidget(self.command_error)
        layout.addWidget(frame)

    def _submit(self, target):
        try:
            self.request_action(self.device_id, target)
            self.command_error.hide()
        except ValueError as exc:
            self.command_error.setText(str(exc))
            self.command_error.show()

    def refresh(self, state):
        status = state["status"]
        if self.status.property("state") != status:
            self.status.setProperty("state", status)
            self.status.setText(TOOL_STATUS[status])
            self.status.style().unpolish(self.status)
            self.status.style().polish(self.status)
        self.fields["source"].setText(SOURCES.get(state["source"], state["source"]))
        self.fields["check"].setText(CHECK_STATUS.get(state["self_check"], "未启用"))
        power = state["power_status"]
        self.fields["power"].setText("未知" if power == "unknown" else power)
        groups = state["groups"]
        position, health, force = (_valid(groups, key) for key in ("position", "health", "force"))
        if self.gripper:
            self._refresh_gripper(position, health)
        else:
            self.table.update_values(position, force, health)
            self.table.setToolTip("受力反馈未配置" if "force" not in groups else "")
            if self.ros_feedback:
                code = health.data.device_fault_code if health else None
                self.fields["device_fault"].setText(
                    {None: "—", 0: "0（无错误）", 1: "1（有错误）"}.get(code, str(code))
                )
        ages = []
        for key, label in (("position", "位置"), ("health", "状态"), ("force", "受力")):
            if key not in groups:
                continue
            sample = groups[key]
            age = sample["age_ms"]
            if age is None:
                text = "已过期" if sample["status"] == "stale" else "等待反馈"
            else:
                text = f"{age:.0f} ms"
                if sample["status"] == "stale":
                    text += "（过期）"
            ages.append(f"{label} {text}")
        self.fields["age"].setText(" · ".join(ages) or "—")
        self.error.setVisible(bool(state["error"]))
        if state["error"]:
            self.error.setText(state["error"])
        if self.buttons:
            action = state["action"]
            self.action.setText(ACTION_STATUS[action])
            for button in self.buttons:
                button.setEnabled(state["self_check"] == "pass" and action not in ("sent", "running"))

    def _refresh_gripper(self, position, health):
        self.position.stamp = position.received_ns if position else None
        opening = position.data.opening_percent if position else None
        if position:
            self.position.setText("未标定" if opening is None else f"{opening:.1f}%")
            self.position.update()
        else:
            self.position.setText("—")
        available = opening is not None
        if self.opening.property("available") != available:
            self.opening.setProperty("available", available)
            self.opening.style().unpolish(self.opening)
            self.opening.style().polish(self.opening)
        self.opening.setValue(min(100, max(0, round(opening))) if available else 0)
        data = health.data if health else None
        if self.ros_feedback:
            raw = position.data.position_raw if position else None
            self.fields["position_raw"].setText(str(raw) if raw is not None else "—")
            state = data.axis_states[0] if data and data.axis_states else None
            text = f"{state}（{GRIPPER_STATES[state]}）" if state in GRIPPER_STATES else str(state)
            self.fields["gripper_state"].setText("—" if state is None else text)
            return
        encoder = position.data.encoder if position else None
        self.fields["encoder"].setText(str(encoder) if encoder is not None else "—")
        self.fields["temperature"].setText(f"{data.temperature_c:g} °C"
                                           if data and data.temperature_c is not None else "—")
        self.fields["current"].setText(str(data.current_raw) if data and data.current_raw is not None else "—")
        codes = " / ".join(f"0x{code:X}" for code in data.raw_codes) if data else ""
        self.fields["fault"].setText(codes or "—")


class ToolsPage(QWidget):
    def __init__(self, tool_states, record_display, request_action):
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        self.cards = {}
        for device_id, state in tool_states.items():
            card = ToolCard(device_id, state["source"], record_display, request_action)
            self.cards[device_id] = card
            layout.addWidget(card, 5 if card.gripper else 6)

    def refresh(self, states):
        for device_id, card in self.cards.items():
            card.refresh(states[device_id])
