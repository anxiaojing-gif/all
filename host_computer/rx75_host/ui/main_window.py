# 组织上位机桌面页面和导航，并定时读取监控快照以刷新界面。

from functools import partial

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .diagnostics import DiagnosticsPage
from .maintenance import MaintenancePage
from .overview import OverviewPage
from .telemetry import TelemetryPage
from .theme import STYLESHEET, navigation_icon
from .tools import ToolsPage


SCENARIOS = (
    ("normal", "双臂正常"),
    ("left_offline", "左臂掉线"),
    ("right_offline", "右臂掉线"),
    ("left_joint_fault", "左臂关节故障"),
    ("left_near_limit", "左臂接近限位"),
    ("right_force_loss", "右臂六维力中断"),
    ("left_gripper_offline", "左夹爪掉线"),
    ("right_hand_offline", "右灵巧手掉线"),
    ("right_hand_fault", "右灵巧手设备故障"),
)
PAGES = {
    "overview": "系统总览",
    "telemetry": "关节与六维力",
    "tools": "末端与通信",
    "diagnostics": "自检与故障",
    "maintenance": "工程维护",
}
LINK_STATUS = {
    "online": "在线", "receiving": "收到话题", "stale": "超时", "waiting": "等待反馈",
}


def text_label(text, name=""):
    label = QLabel(text)
    label.setObjectName(name)
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label


class MainWindow(QMainWindow):
    def __init__(self, monitor, source, settings):
        super().__init__()
        self.monitor = monitor
        self.setWindowTitle("RX75 双臂管理")
        self.resize(1360, 850)
        self.setMinimumSize(1040, 700)
        self.setStyleSheet(STYLESHEET)
        initial = monitor.snapshot()
        simulated = initial["mode"] == "simulator"

        central = QWidget()
        self.setCentralWidget(central)
        shell = QHBoxLayout(central)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)
        shell.addWidget(self._create_sidebar())

        workspace = QWidget()
        workspace.setObjectName("workspace")
        shell.addWidget(workspace, 1)
        layout = QVBoxLayout(workspace)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._create_header(initial, source, settings))

        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(22, 18, 22, 16)
        body_layout.setSpacing(10)
        layout.addWidget(body, 1)
        self.error = text_label("", "recordingError")
        self.error.setWordWrap(True)
        self.error.hide()
        body_layout.addWidget(self.error)

        request_action = None
        if simulated:
            def request_action(device_id, target):
                monitor.request_tool_action(device_id, target, source.set_tool_target)

        self.tabs = QStackedWidget()
        joint_counts = {side: len(config["joint_names"]) for side, config in settings["arms"].items()}
        self.overview = OverviewPage(self.navigate, joint_counts)
        self.telemetry = TelemetryPage(self._record_display, joint_counts)
        self.tools = ToolsPage(initial["tools"], monitor.record_tool_display, request_action)
        self.diagnostics = DiagnosticsPage(monitor.export_events)
        self.maintenance = MaintenancePage(monitor, settings)
        self.pages = dict(zip(PAGES, (self.overview, self.telemetry, self.tools, self.diagnostics, self.maintenance)))
        for widget in self.pages.values():
            self.tabs.addWidget(widget)
        self.tabs.currentChanged.connect(self._switch_page)
        body_layout.addWidget(self.tabs, 1)
        layout.addWidget(self._create_status_bar(settings))

        self._switch_page(0)
        self._updates = QTimer(self)
        self._updates.setTimerType(Qt.TimerType.PreciseTimer)
        self._updates.timeout.connect(self._refresh)
        self._updates.start(max(1, round(1000 / settings["display_hz"])))

        self._statistics = QTimer(self)
        self._statistics.timeout.connect(self._refresh_statistics)
        self._statistics.start(1000)

    def _create_sidebar(self):
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(196)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(16, 22, 16, 18)
        layout.setSpacing(7)
        layout.addWidget(text_label("RX75", "brandName"))
        layout.addWidget(text_label("双臂管理", "sectionCaption"))
        layout.addSpacing(14)
        separator = QFrame()
        separator.setObjectName("sidebarLine")
        separator.setFixedHeight(1)
        layout.addWidget(separator)
        layout.addSpacing(10)

        self.nav_buttons = {}
        group = QButtonGroup(self)
        for index, (key, title) in enumerate(PAGES.items(), start=1):
            button = QPushButton("  " + title)
            button.setObjectName("navigation")
            button.setCheckable(True)
            button.setIcon(navigation_icon(key))
            button.setIconSize(QSize(21, 21))
            button.setAccessibleName(title)
            key_sequence = QKeySequence(f"Alt+{index}")
            button.setToolTip(f"{title} · {key_sequence.toString(QKeySequence.SequenceFormat.NativeText)}")
            shortcut = QShortcut(key_sequence, self)
            shortcut.activated.connect(partial(self.navigate, key))
            group.addButton(button)
            button.clicked.connect(partial(self.navigate, key))
            self.nav_buttons[key] = button
            layout.addWidget(button)
        layout.addStretch(1)

        self.nav_status = text_label("", "sectionCaption")
        self.nav_status.setWordWrap(True)
        layout.addWidget(self.nav_status)
        return sidebar

    def _create_header(self, snapshot, source, settings):
        header = QFrame()
        header.setObjectName("workspaceHeader")
        layout = QHBoxLayout(header)
        layout.setContentsMargins(22, 13, 22, 13)
        layout.setSpacing(12)
        self.page_title = text_label(PAGES["overview"], "pageTitle")
        layout.addWidget(self.page_title)
        layout.addStretch(1)
        if snapshot["mode"] == "simulator":
            mode_label = "内置模拟"
        elif snapshot["ros2_offline"]:
            mode_label = "离线联调 · ROS 2 模拟话题"
        else:
            mode_label = "实机只读 · ROS 2"
        mode = text_label(mode_label, "mode")
        mode.setProperty("mode", "hardware" if snapshot["mode"] == "ros2" and not snapshot["ros2_offline"] else "simulator")
        layout.addWidget(mode)
        if snapshot["mode"] == "simulator":
            picker = QComboBox()
            picker.setObjectName("scenarioPicker")
            picker.setMinimumWidth(150)
            for scenario, label in SCENARIOS:
                picker.addItem(label, scenario)
            picker.setCurrentIndex(max(0, picker.findData(settings.get("scenario", "normal"))))
            label = text_label("模拟场景", "muted")
            label.setBuddy(picker)
            layout.addWidget(label)
            layout.addWidget(picker)
            picker.currentIndexChanged.connect(lambda index: source.set_scenario(picker.itemData(index)))
        return header

    def _create_status_bar(self, settings):
        footer = QFrame()
        footer.setObjectName("statusBar")
        layout = QHBoxLayout(footer)
        layout.setContentsMargins(22, 8, 22, 8)
        layout.setSpacing(9)
        self.arm_status = {}
        for key, label in (("left", "左臂"), ("right", "右臂")):
            layout.addWidget(text_label(label, "muted"))
            status = text_label("", "statusLabel")
            self.arm_status[key] = status
            layout.addWidget(status)
            layout.addSpacing(10)
        layout.addStretch(1)
        layout.addWidget(text_label(f"界面刷新目标 {settings['display_hz']:g} Hz", "muted"))
        return footer

    def navigate(self, page, device_id=None):
        self.tabs.setCurrentWidget(self.pages[page])
        if page == "diagnostics" and isinstance(device_id, str):
            self.diagnostics.set_device_filter(device_id)
        elif page == "telemetry" and device_id in ("left", "right"):
            self.telemetry.select_arm(device_id)

    def _switch_page(self, index):
        key = next(key for key, value in self.pages.items() if value is self.tabs.widget(index))
        self.page_title.setText(PAGES[key])
        self.nav_buttons[key].setChecked(True)
        self._refresh()
        self._refresh_statistics()

    def _refresh(self):
        self._update(self.monitor.snapshot())

    def _update(self, snapshot):
        arms = snapshot["arms"]
        current = self.tabs.currentWidget()
        self.telemetry.refresh(arms)
        if current is self.overview:
            self.overview.refresh(snapshot)
        elif current is self.tools:
            self.tools.refresh(snapshot["tools"])
        elif current is self.diagnostics:
            self.diagnostics.refresh(snapshot)
        elif current is self.maintenance:
            self.maintenance.refresh(snapshot)

        for key, widget in self.arm_status.items():
            status = arms[key]["status"]
            if widget.property("state") != status:
                widget.setProperty("state", status)
                widget.setText(LINK_STATUS[status])
                widget.style().unpolish(widget)
                widget.style().polish(widget)

        fault_count = sum(len(device["faults"]) for device in (*arms.values(), *snapshot["tools"].values()))
        self.nav_status.setText(f"当前告警  {fault_count} 项")
        error = snapshot["recording_error"]
        if error:
            self.error.setText(f"事件日志写入失败 · {error}")
        self.error.setVisible(bool(error))

    def _record_display(self, arm, stream, sample):
        self.monitor.record_display({"arms": {arm: {"streams": {stream: sample}}}})

    def _refresh_statistics(self):
        if self.tabs.currentWidget() is self.diagnostics:
            self.diagnostics.refresh_statistics(self.monitor.display_statistics())


def run_ui(monitor, source, settings):
    app = QApplication.instance() or QApplication(["rx75-host"])
    app.setStyle("Fusion")
    app.setApplicationName("RX75 双臂管理")
    window = MainWindow(monitor, source, settings)
    window.show()
    return app.exec()
