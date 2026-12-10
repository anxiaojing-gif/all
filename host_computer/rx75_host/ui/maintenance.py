import os
from pathlib import Path
from time import monotonic

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..configuration import load_settings
from ..models import TOOL_LABELS
from ..services.reports import export_configuration, export_report
from ..sources.standard_topics import ARM_TOPICS, TOOL_TOPICS, host_topic
from ..sources.tools.arm_rs485 import BACKEND, SERVICE
from ..sources.tools.ros_topics import ROS_TOPICS_BACKEND
from ..topic_mapping import driver_topic, status_topic
from .overview import ARM_LABELS, STREAM_STATUS


STREAM_LABELS = {
    "joints": "关节反馈", "wrench": "六维力", "joint_errors": "关节故障",
    "arm_errors": "整臂故障", "electrical_voltage": "关节电压",
    "electrical_current": "关节电流", "electrical_temperature": "关节温度",
}
GROUP_LABELS = {"position": "末端位置", "health": "状态反馈", "force": "执行器力"}


def _panel(title, layout):
    frame = QFrame()
    frame.setObjectName("panel")
    body = QVBoxLayout(frame)
    body.setContentsMargins(17, 14, 17, 15)
    body.setSpacing(10)
    heading = QLabel(title)
    heading.setObjectName("panelTitle")
    body.addWidget(heading)
    layout.addWidget(frame, 1)
    return body


class MaintenancePage(QWidget):
    def __init__(self, monitor, settings):
        super().__init__()
        self.monitor = monitor
        self.settings = settings
        self.ros = monitor.mode == "ros2"
        self._next_refresh = 0.0
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        top = QHBoxLayout()
        top.setSpacing(14)
        layout.addLayout(top)

        runtime = _panel("运行参数", top)
        form = QFormLayout()
        form.setVerticalSpacing(7)
        form.addRow("显示刷新目标", QLabel(f"{settings['display_hz']:g} Hz"))
        form.addRow("机械臂反馈超时", QLabel(f"{settings['timeout_ms']:g} ms"))
        if self.ros:
            form.addRow("ROS 域 ID", QLabel(os.environ.get("ROS_DOMAIN_ID") or "0（默认）"))
            localhost = os.environ.get("ROS_LOCALHOST_ONLY") == "1"
            form.addRow("ROS 通信范围", QLabel("仅本机" if localhost else "当前 ROS 网络"))
        else:
            form.addRow("模拟采样目标", QLabel(f"{settings['sample_hz']:g} Hz"))
        runtime.addLayout(form)
        runtime.addStretch(1)

        config = _panel("配置与联调记录", top)
        row = QHBoxLayout()
        self.validation_mode = QComboBox()
        self.validation_mode.addItem("按模拟模式校验", "simulator")
        self.validation_mode.addItem("按 ROS 2 模式校验", "ros2")
        self.validation_mode.setCurrentIndex(int(self.ros))
        row.addWidget(self.validation_mode)
        validate = QPushButton("校验 JSON")
        validate.clicked.connect(self._validate_configuration)
        row.addWidget(validate, 1)
        config.addLayout(row)

        row = QHBoxLayout()
        save_config = QPushButton("保存配置副本")
        save_config.clicked.connect(self._save_configuration)
        row.addWidget(save_config, 1)
        save_report = QPushButton("导出联调快照")
        save_report.setObjectName("primaryButton")
        save_report.clicked.connect(self._save_report)
        row.addWidget(save_report, 1)
        config.addLayout(row)
        self.feedback = QLabel("")
        self.feedback.setObjectName("muted")
        self.feedback.setTextFormat(Qt.TextFormat.PlainText)
        self.feedback.setWordWrap(True)
        self.feedback.hide()
        config.addWidget(self.feedback)
        config.addStretch(1)

        mapping = _panel("数据通道", layout)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(("设备", "数据", "输入来源", "上位机话题", "状态", "数据年龄", "接收率"))
        self.table.horizontalHeaderItem(6).setToolTip("按最近两秒内的有效接收时间估算，单位 Hz")
        self.table.setColumnHidden(3, not self.ros)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setStyleSheet("QTableWidget::item { padding: 3px 7px; }")
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(30)
        header = self.table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        for column, width in enumerate((76, 94, 200, 200, 76, 76, 70)):
            self.table.setColumnWidth(column, width)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        mapping.addWidget(self.table, 1)

    def _show_feedback(self, text, successful=True):
        self.feedback.setObjectName("muted" if successful else "recordingError")
        self.feedback.style().unpolish(self.feedback)
        self.feedback.style().polish(self.feedback)
        self.feedback.setText(text)
        self.feedback.show()

    def _validate_configuration(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择需要校验的配置", "", "JSON (*.json)")
        if not path:
            return
        try:
            load_settings(self.validation_mode.currentData(), Path(path))
        except (OSError, ValueError) as exc:
            self._show_feedback(f"校验失败 · {exc}", False)
        else:
            self._show_feedback(f"{Path(path).name} 校验通过，可在启动时通过 --config 加载。")

    def _save_configuration(self):
        path, _ = QFileDialog.getSaveFileName(self, "保存配置副本", "rx75-config.json", "JSON (*.json)")
        if not path:
            return
        try:
            export_configuration(path, self.settings)
        except (OSError, ValueError) as exc:
            self._show_feedback(f"保存失败 · {exc}", False)
        else:
            self._show_feedback(f"已保存 {Path(path).name}。")

    def _save_report(self):
        path, _ = QFileDialog.getSaveFileName(self, "导出联调快照", "rx75-snapshot.json", "JSON (*.json)")
        if not path:
            return
        try:
            export_report(path, self.monitor.snapshot(), self.monitor.display_statistics(), self.monitor.receive_rates())
        except (OSError, ValueError, TypeError) as exc:
            self._show_feedback(f"导出失败 · {exc}", False)
        else:
            self._show_feedback(f"已导出 {Path(path).name}，包含反馈、事件和绘制时延。")

    def refresh(self, snapshot):
        now = monotonic()
        if now < self._next_refresh:
            return
        self._next_refresh = now + 0.2
        rates = self.monitor.receive_rates()
        rows = []
        for side, arm in snapshot["arms"].items():
            config = self.settings["arms"][side]
            for stream, state in arm["streams"].items():
                source, output = "内置模拟器", "—"
                if self.ros:
                    topic = status_topic(config, stream) if state["status"] != "unsupported" else None
                    source = topic or "—"
                    if topic:
                        output = host_topic(side, ARM_TOPICS[stream])
                rows.append(self._row(ARM_LABELS[side], STREAM_LABELS[stream], source, output, state,
                                      rates.get(side, {}).get(stream)))
        for device_id, device in snapshot["tools"].items():
            groups = device["groups"]
            source = device["source"]
            side = device["arm"]
            namespace = self.settings["arms"][side]["namespace"]
            if self.ros and source == BACKEND:
                source = driver_topic(namespace, SERVICE)
            if not groups:
                rows.append((TOOL_LABELS[device_id], "末端状态", source, "—", "未启用", "—", "—"))
            for group, state in groups.items():
                topic, output = source, "—"
                if self.ros and source == ROS_TOPICS_BACKEND:
                    route_name = group if device_id == "left_gripper" else "status"
                    route = self.settings["tools"][device_id]["topics"][route_name]
                    topic = driver_topic(namespace, route["topic"])
                    output = "\n".join(host_topic(side, path) for path in TOOL_TOPICS[device_id][group])
                rows.append(self._row(TOOL_LABELS[device_id], GROUP_LABELS[group], topic, output, state,
                                      rates.get(device_id, {}).get(group)))

        if self.table.rowCount() != len(rows):
            self.table.setRowCount(len(rows))
        for row, values in enumerate(rows):
            for column, value in enumerate(values):
                item = self.table.item(row, column)
                if item is None:
                    item = QTableWidgetItem()
                    if column >= 4:
                        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    self.table.setItem(row, column, item)
                if item.text() != value:
                    item.setText(value)
                    item.setToolTip(value)
            self.table.setRowHeight(row, 44 if "\n" in values[3] else 30)

    @staticmethod
    def _row(device, stream, source, output, state, rate):
        status = STREAM_STATUS[state["status"]]
        age = "—" if state["age_ms"] is None else f"{state['age_ms']:.0f} ms"
        frequency = f"{rate:.1f} Hz" if rate is not None and state["status"] == "valid" else "—"
        return device, stream, source, output, status, age, frequency
