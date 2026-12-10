from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QFrame,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..models import TOOL_LABELS
from ..services.recording import export_csv
from .overview import ARM_LABELS, CHECK_STATUS
from .tools import ACTION_STATUS


DEVICE_LABELS = {**{f"{side}_arm": name for side, name in ARM_LABELS.items()}, **TOOL_LABELS}
EVENT_ACTION = {
    "raised": "触发",
    "updated": "更新",
    "cleared": "恢复",
    **ACTION_STATUS,
    **CHECK_STATUS,
}
EVENT_FILTERS = (
    ("全部事件", None),
    ("告警触发 / 更新", "active_fault"),
    ("告警恢复", "cleared"),
    ("静态自检", "SELF-CHECK"),
    ("动作自检", "TOOL-ACTION"),
)
CHECK_LABELS = {
    "joints": "关节反馈",
    "wrench": "六维力",
    "joint_errors": "关节故障",
    "arm_errors": "整臂故障",
}
GROUP_LABELS = {"position": "位置", "health": "状态", "force": "受力"}
GROUP_STATES = {"valid": "有效", "stale": "过期", "waiting": "等待", "unsupported": "未配置"}
CHECK_RESULTS = {**CHECK_STATUS, "skipped": "未启用"}
FAULT_GUIDANCE = {
    "ARM-001": ("故障", "检查该臂控制器网络、驱动连接和关节 ROS 2 话题。"),
    "ARM-002": ("预警", "核对对应关节的实际角度和配置限位。"),
    "ARM-003": ("故障", "核对轴序、角度单位与关节上下限，并确认现场关节状态。"),
    "ARM-004": ("故障", "按关节和厂家原始码查阅控制器故障说明。"),
    "ARM-005": ("故障", "核对控制器告警记录，并保留厂家原始码。"),
    "ARM-006": ("故障", "检查整臂及关节故障话题的发布状态。"),
    "FT-001": ("故障", "核对六维力话题、传感器连接和该臂的力反馈配置。"),
    "TOOL-001": ("故障", "核对末端供电、通信链路和读取超时。"),
    "TOOL-002": ("故障", "按末端型号查询厂家原始故障码。"),
    "TOOL-003": ("预警", "在末端与通信页检查过期的反馈项及更新时间。"),
}

DIAGNOSTICS_STYLE = """
QLabel#diagnosticBadge {
    background: #E9EEF5;
    color: #465973;
    border-radius: 4px;
    padding: 3px 7px;
    font-size: 11px;
    font-weight: 700;
}
QLabel#diagnosticBadge[state="pass"] { background: #E5F4ED; color: #116248; }
QLabel#diagnosticBadge[state="fail"] { background: #FDE9E7; color: #9B2831; }
QLabel#diagnosticBadge[state="unverified"] { background: #FFF1D7; color: #744A0D; }
QLabel#diagnosticDevice { font-size: 14px; font-weight: 700; }
QLabel#diagnosticEmpty { color: #536781; padding: 4px 0; }
QLabel#diagnosticHint { color: #465973; font-size: 12px; }
QFrame#diagnosticPanel { background: white; border: 1px solid #DDE5ED; border-radius: 8px; }
QLabel#diagnosticMeta { color: #526683; font-size: 11px; }
"""


def format_raw_codes(codes):
    return ", ".join(f"0x{code:X}" for code in codes) or "—"


def _event_device(event):
    return event.get("device_id") or f"{event.get('arm', '')}_arm"


def _event_time(timestamp):
    _, separator, clock = timestamp.partition("T")
    return clock[:12] if separator else timestamp


class EventTable(QTableWidget):
    def __init__(self, headers, widths, stretch_column):
        super().__init__(0, len(headers))
        self._rows = ()
        self.setHorizontalHeaderLabels(headers)
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(30)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setAlternatingRowColors(True)
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.setCornerButtonEnabled(False)
        header = self.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        for column, width in enumerate(widths):
            self.setColumnWidth(column, width)
        header.setSectionResizeMode(stretch_column, QHeaderView.ResizeMode.Stretch)

    def update_rows(self, rows, emphasis=None):
        rows = tuple(rows)
        if rows == self._rows:
            return
        self._rows = rows
        self.setUpdatesEnabled(False)
        try:
            self.setRowCount(len(rows))
            for row, cells in enumerate(rows):
                for column, cell in enumerate(cells):
                    text, tooltip = cell if isinstance(cell, tuple) else (cell, cell)
                    item = self.item(row, column)
                    if item is None:
                        item = QTableWidgetItem()
                        self.setItem(row, column, item)
                    item.setText(text)
                    item.setToolTip(tooltip)
                    if emphasis and column == emphasis[0]:
                        color = emphasis[1].get(text, "#536781")
                        item.setForeground(QColor(color))
                        font = item.font()
                        font.setBold(True)
                        item.setFont(font)
        finally:
            self.setUpdatesEnabled(True)


class CheckCard(QFrame):
    def __init__(self, title):
        super().__init__()
        self.setObjectName("diagnosticPanel")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 9, 10, 8)
        layout.setSpacing(4)
        heading = QHBoxLayout()
        name = QLabel(title)
        name.setObjectName("diagnosticDevice")
        self.badge = QLabel()
        self.badge.setObjectName("diagnosticBadge")
        heading.addWidget(name)
        heading.addStretch()
        heading.addWidget(self.badge)
        layout.addLayout(heading)
        self.details = QLabel()
        self.details.setObjectName("diagnosticMeta")
        self.details.setWordWrap(True)
        layout.addWidget(self.details)
        layout.addStretch()

    def refresh(self, state):
        result = state.get("self_check", "skipped")
        if self.badge.property("state") != result:
            self.badge.setText(CHECK_RESULTS.get(result, result))
            self.badge.setProperty("state", result)
            self.badge.style().unpolish(self.badge)
            self.badge.style().polish(self.badge)
        if "self_check_items" in state:
            items = [
                f"{CHECK_LABELS.get(key, key)} {CHECK_RESULTS.get(value, value)}"
                for key, value in state["self_check_items"].items()
            ]
            description = "\n".join("  ·  ".join(items[i:i + 2]) for i in range(0, len(items), 2))
        else:
            description = "  ·  ".join(
                f"{GROUP_LABELS.get(key, key)} {GROUP_STATES.get(data['status'], data['status'])}"
                for key, data in state.get("groups", {}).items()
            ) or ("等待设备反馈" if state.get("status") == "waiting" else "本模式下未启用")
        self.details.setText(description)


class DiagnosticsPage(QWidget):
    def __init__(self, export_events):
        super().__init__()
        self._export_events = export_events
        self._snapshot = None
        self._active_faults = ()
        self._filtered_events = ()
        self._event_view = None
        self.setStyleSheet(DIAGNOSTICS_STYLE)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(10)

        self.summary = QLabel("静态自检")
        self.summary.setObjectName("sectionTitle")
        layout.addWidget(self.summary)
        check_row = QHBoxLayout()
        check_row.setSpacing(8)
        self.check_cards = {}
        for device_id, name in DEVICE_LABELS.items():
            card = CheckCard(name)
            check_row.addWidget(card, 1)
            self.check_cards[device_id] = card
        layout.addLayout(check_row)

        active_panel = QFrame()
        active_panel.setObjectName("diagnosticPanel")
        active_layout = QVBoxLayout(active_panel)
        active_layout.setContentsMargins(12, 9, 12, 9)
        active_layout.setSpacing(5)
        header = QHBoxLayout()
        title = QLabel("活动告警")
        title.setObjectName("sectionTitle")
        self.active_count = QLabel()
        self.active_count.setObjectName("muted")
        header.addWidget(title)
        header.addStretch()
        header.addWidget(self.active_count)
        active_layout.addLayout(header)
        self.faults = EventTable(
            ("级别", "设备", "项目码", "详情", "原始码"),
            (61, 85, 99, 220, 102), 3,
        )
        self.faults.currentCellChanged.connect(self._show_guidance)
        active_layout.addWidget(self.faults)
        self.active_empty = QLabel()
        self.active_empty.setObjectName("diagnosticEmpty")
        active_layout.addWidget(self.active_empty)
        self.guidance = QLabel()
        self.guidance.setTextFormat(Qt.TextFormat.PlainText)
        self.guidance.setObjectName("diagnosticHint")
        self.guidance.setWordWrap(True)
        active_layout.addWidget(self.guidance)
        layout.addWidget(active_panel)

        history_panel = QFrame()
        history_panel.setObjectName("diagnosticPanel")
        history_layout = QVBoxLayout(history_panel)
        history_layout.setContentsMargins(12, 9, 12, 9)
        history_layout.setSpacing(7)

        history_header = QHBoxLayout()
        title = QLabel("事件记录")
        title.setObjectName("sectionTitle")
        self.event_count = QLabel()
        self.event_count.setObjectName("muted")
        export_button = QPushButton("导出 CSV")
        export_button.setAccessibleName("导出事件 CSV")
        export_menu = QMenu(export_button)
        self.export_filtered = export_menu.addAction("导出当前筛选结果")
        self.export_filtered.triggered.connect(lambda: self._choose_export_path(filtered=True))
        self.export_session = export_menu.addAction("导出本次会话全部事件")
        self.export_session.triggered.connect(lambda: self._choose_export_path())
        export_button.setMenu(export_menu)
        history_header.addWidget(title)
        history_header.addWidget(self.event_count)
        history_header.addStretch()
        history_header.addWidget(export_button)
        history_layout.addLayout(history_header)

        filters = QHBoxLayout()
        filters.setSpacing(8)
        self.device_filter = QComboBox()
        self.device_filter.setAccessibleName("筛选设备")
        self.device_filter.addItem("全部设备", None)
        for device_id, label in DEVICE_LABELS.items():
            self.device_filter.addItem(label, device_id)
        self.event_filter = QComboBox()
        self.event_filter.setAccessibleName("筛选事件类型")
        for label, value in EVENT_FILTERS:
            self.event_filter.addItem(label, value)
        self.query = QLineEdit()
        self.query.setAccessibleName("搜索项目码、原始码或详情")
        self.query.setPlaceholderText("搜索项目码、原始码或详情")
        self.query.setClearButtonEnabled(True)
        filters.addWidget(self.device_filter)
        filters.addWidget(self.event_filter)
        filters.addWidget(self.query, 1)
        history_layout.addLayout(filters)

        self.events = EventTable(
            ("本地时间", "设备", "项目码", "状态", "详情", "原始码"),
            (103, 85, 109, 69, 220, 102), 4,
        )
        self.events.setMinimumHeight(104)
        history_layout.addWidget(self.events, 1)
        self.event_empty = QLabel()
        self.event_empty.setObjectName("diagnosticHint")
        self.event_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        history_layout.addWidget(self.event_empty)
        layout.addWidget(history_panel, 1)

        self.latency = QLabel()
        self.latency.setWordWrap(True)
        self.latency.setObjectName("diagnosticMeta")
        layout.addWidget(self.latency)
        self.refresh_statistics({})
        self.faults.hide()
        self.guidance.hide()
        self.export_filtered.setEnabled(False)
        self.export_session.setEnabled(False)
        self.device_filter.currentIndexChanged.connect(self._apply_filters)
        self.event_filter.currentIndexChanged.connect(self._apply_filters)
        self.query.textChanged.connect(self._apply_filters)

    def set_device_filter(self, device_id):
        if device_id in ARM_LABELS:
            device_id = f"{device_id}_arm"
        index = self.device_filter.findData(device_id)
        self.device_filter.setCurrentIndex(max(0, index))

    def refresh(self, snapshot):
        self._snapshot = snapshot
        for device_id, state in self._device_states().items():
            self.check_cards[device_id].refresh(state)
        self._apply_filters()

    def _device_states(self):
        return {
            **{f"{side}_arm": state for side, state in self._snapshot["arms"].items()},
            **{device_id: state for device_id, state in self._snapshot["tools"].items() if device_id in DEVICE_LABELS},
        }

    def _apply_filters(self):
        if self._snapshot is None:
            return
        device_filter = self.device_filter.currentData()
        query = self.query.text().strip().casefold()
        self._update_faults(device_filter, query)
        self._update_events(device_filter, query)

    def _update_faults(self, device_filter, query):
        faults = []
        for device, state in self._device_states().items():
            if device_filter and device != device_filter:
                continue
            for fault in state["faults"]:
                severity, recommendation = FAULT_GUIDANCE.get(fault["code"], ("告警", "核对对应设备反馈及厂家记录。"))
                raw_codes = format_raw_codes(fault.get("raw_codes", ()))
                searchable = f"{DEVICE_LABELS[device]} {fault['code']} {fault['detail']} {raw_codes}"
                if query in searchable.casefold():
                    faults.append((severity, device, fault, raw_codes, recommendation))
        faults.sort(key=lambda row: row[0] == "预警")
        self.active_count.setText(f"{len(faults)} 项")
        self.active_empty.setText("没有符合筛选条件的告警" if device_filter or query else "当前没有活动告警")
        self.active_empty.setVisible(not faults)
        self.faults.setVisible(bool(faults))
        self.guidance.setVisible(bool(faults))
        if tuple(faults) == self._active_faults:
            return
        self._active_faults = tuple(faults)
        visible_rows = min(3, len(faults))
        self.faults.setFixedHeight(
            self.faults.horizontalHeader().height()
            + self.faults.verticalHeader().defaultSectionSize() * visible_rows
            + self.faults.frameWidth() * 2
        )
        self.faults.update_rows(
            ((level, DEVICE_LABELS[device], fault["code"], fault["detail"], raw)
             for level, device, fault, raw, _ in faults),
            emphasis=(0, {"故障": "#A62F38", "预警": "#835211"}),
        )
        if faults and self.faults.currentRow() < 0:
            self.faults.setCurrentCell(0, 0)
        self._show_guidance(self.faults.currentRow())

    def _show_guidance(self, row, *_):
        if not self._active_faults:
            return
        selected = row if 0 <= row < len(self._active_faults) else 0
        _, _, fault, _, recommendation = self._active_faults[selected]
        self.guidance.setText(f"{fault['code']}  ·  {recommendation}")

    def _update_events(self, device_filter, query):
        events = self._snapshot["events"]
        category = self.event_filter.currentData()
        view = (events, device_filter, category, query)
        if view == self._event_view:
            return
        self._event_view = view
        self._filtered_events = tuple(
            event for event in events if self._matches_event(event, device_filter, category, query)
        )
        rows = (
            (
                (_event_time(event["timestamp"]), event["timestamp"]),
                DEVICE_LABELS.get(_event_device(event), event.get("arm", "—")),
                event["code"],
                EVENT_ACTION.get(event["action"], event["action"]),
                event["detail"],
                format_raw_codes(event.get("raw_codes", ())),
            )
            for event in reversed(self._filtered_events)
        )
        self.events.update_rows(
            rows,
            emphasis=(3, {"恢复": "#116248", "触发": "#A62F38", "更新": "#835211", "未通过": "#A62F38"}),
        )
        count = len(self._filtered_events)
        self.event_count.setText(f"{count} 条" if count == len(events) else f"{count} / {len(events)} 条")
        self.event_empty.setText("没有符合筛选条件的事件" if events else "本次会话暂无事件")
        self.event_empty.setVisible(not count)
        self.export_filtered.setEnabled(bool(count))
        self.export_session.setEnabled(bool(events))

    @staticmethod
    def _matches_event(event, device_filter, category, query):
        device = _event_device(event)
        if device_filter and device != device_filter:
            return False
        action = event["action"]
        code = event["code"]
        if category == "active_fault" and action not in ("raised", "updated"):
            return False
        if category == "cleared" and action != "cleared":
            return False
        if category in ("SELF-CHECK", "TOOL-ACTION") and code != category:
            return False
        display = DEVICE_LABELS.get(device, device)
        raw_codes = format_raw_codes(event.get("raw_codes", ()))
        return query in f"{display} {code} {event['detail']} {raw_codes}".casefold()

    def refresh_statistics(self, statistics):
        labels = {**ARM_LABELS, **DEVICE_LABELS}
        parts = []
        details = []
        for device, metrics in statistics.items():
            name = labels.get(device, device)
            parts.append(f"{name} P95 {metrics['p95_ms']:.1f} ms")
            details.append(
                f"{name}：{metrics['count']} 样本，P95 {metrics['p95_ms']:.1f} ms，"
                f"最大 {metrics['max_ms']:.1f} ms"
            )
        reading = "   ·   ".join(parts) or "打开遥测或末端页后采集样本"
        self.latency.setText(f"上位机接收至绘制   /   {reading}")
        self.latency.setToolTip("\n".join(details))

    def _choose_export_path(self, *, filtered=False):
        scope = "筛选结果" if filtered else "本次会话全部事件"
        default = "rx75-events-filtered.csv" if filtered else "rx75-events.csv"
        selected = self._filtered_events
        path, _ = QFileDialog.getSaveFileName(self, f"导出{scope}", default, "CSV 文件 (*.csv)")
        if not path:
            return
        try:
            if filtered:
                export_csv(path, selected)
            else:
                self._export_events(path)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "导出失败", str(error))
