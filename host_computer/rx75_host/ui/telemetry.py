from collections import deque
from math import degrees
from time import monotonic_ns

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QComboBox,
    QFrame,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .overview import ARM_LABELS, describe_stream


HISTORY_SECONDS = 10
HISTORY_OPTIONS = (5, 10, 30)
COLORS = ("#165DE8", "#087D71", "#A55119")
DASH_PATTERNS = (
    Qt.PenStyle.SolidLine,
    Qt.PenStyle.DashLine,
    Qt.PenStyle.DotLine,
)
TABLE_COLUMNS = (
    ("joints", "角度 (°)", lambda value: f"{degrees(value):.1f}"),
    ("electrical_voltage", "电压 (V)", lambda value: f"{value:.2f}"),
    ("electrical_current", "电流 (mA)", lambda value: f"{value:.1f}"),
    ("electrical_temperature", "温度 (°C)", lambda value: f"{value:.1f}"),
    ("joint_errors", "故障码", lambda value: f"0x{value:04X}"),
)


class JointTable(QTableWidget):
    def __init__(self, on_painted, joint_count):
        super().__init__(joint_count, len(TABLE_COLUMNS))
        self._on_painted = on_painted
        self._sample = {}
        self.setObjectName("jointTelemetry")
        self.setHorizontalHeaderLabels([label for _, label, _ in TABLE_COLUMNS])
        self.setVerticalHeaderLabels([f"J{index + 1}" for index in range(joint_count)])
        self.setAlternatingRowColors(True)
        self.horizontalHeader().setMinimumSectionSize(44)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.horizontalHeader().setFixedHeight(29)
        self.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.verticalHeader().setDefaultSectionSize(25)
        self.verticalHeader().setFixedWidth(35)
        self.verticalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFixedHeight(31 + 25 * joint_count)
        self._cells = []
        for row in range(joint_count):
            cells = []
            for column in range(len(TABLE_COLUMNS)):
                cell = QTableWidgetItem("—")
                cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                cell.setForeground(QColor("#5B6E85"))
                self.setItem(row, column, cell)
                cells.append(cell)
            self._cells.append(cells)

    def refresh(self, streams):
        self._sample = streams.get("joints", {})
        for column, (stream, _, format_value) in enumerate(TABLE_COLUMNS):
            sample = streams.get(stream, {})
            values = sample.get("values", ())
            valid = sample.get("status") == "valid" and len(values) == self.rowCount()
            header = self.horizontalHeaderItem(column)
            tooltip = describe_stream(sample)
            if header.toolTip() != tooltip:
                header.setToolTip(tooltip)
            for row, cells in enumerate(self._cells):
                cell = cells[column]
                value = format_value(values[row]) if valid else "—"
                if cell.text() == value:
                    continue
                cell.setText(value)
                fault = stream == "joint_errors" and valid and values[row] != 0
                if fault:
                    color = "#A72F37"
                else:
                    color = "#14243A" if valid else "#5B6E85"
                cell.setForeground(QColor(color))
        self.viewport().update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self._sample.get("status") == "valid":
            self._on_painted("joints", self._sample)


class WrenchPlot(QWidget):
    def __init__(self, on_painted):
        super().__init__()
        self._on_painted = on_painted
        self._sample = {}
        self._last_received_ns = None
        self._history = deque(maxlen=HISTORY_OPTIONS[-1] * 120 + 1)
        self._frozen = None
        self.history_seconds = HISTORY_SECONDS
        self.setMinimumHeight(270)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_paused(self, paused):
        if paused and self._frozen is None:
            self._frozen = (monotonic_ns(), tuple(self._history), self._sample)
        elif not paused:
            self._frozen = None
        self.update()

    def set_history_seconds(self, duration):
        self.history_seconds = duration
        self.update()

    def refresh(self, sample):
        now = monotonic_ns()
        self._sample = sample
        received_ns = sample.get("received_ns")
        values = sample.get("values", ())
        if sample.get("status") == "valid" and received_ns is not None and len(values) == 6:
            if self._last_received_ns is None or received_ns > self._last_received_ns:
                self._history.append((received_ns, values))
                self._last_received_ns = received_ns
        elif self._history and self._history[-1][1] is not None:
            self._history.append((now, None))

        start_ns = now - HISTORY_OPTIONS[-1] * 1_000_000_000
        while self._history and self._history[0][0] < start_ns:
            self._history.popleft()
        if self._frozen is None:
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self._frozen is None:
            end_ns, history, sample = monotonic_ns(), self._history, self._sample
        else:
            end_ns, history, sample = self._frozen
        span_ns = self.history_seconds * 1_000_000_000
        start_ns = end_ns - span_ns
        points = [(stamp, values) for stamp, values in history if stamp >= start_ns]
        latest = sample.get("values", ()) if sample.get("status") == "valid" else ()
        section_height = self.height() / 2
        self._draw_section(painter, 0, section_height, points, latest, start_ns, span_ns, 0)
        self._draw_section(painter, section_height, section_height, points, latest, start_ns, span_ns, 3)
        painter.end()
        if self._frozen is None and len(latest) == 6:
            self._on_painted("wrench", self._sample)

    def _draw_section(self, painter, top, height, points, latest, start_ns, span_ns, offset):
        title, axes = ("力 (N)", ("Fx", "Fy", "Fz")) if offset == 0 else (
            "力矩 (N·m)", ("Mx", "My", "Mz")
        )
        area = QRectF(47, top + 29, self.width() - 56, height - 52)
        if area.width() <= 0 or area.height() <= 0:
            return

        painter.setPen(QColor("#14243A"))
        painter.drawText(QPointF(3, top + 17), title)
        self._draw_legend(painter, area.right(), top, axes, latest[offset:offset + 3])

        painter.fillRect(area, QColor("#F6F8FC"))
        maximum = max(
            (abs(value) for _, values in points if values is not None for value in values[offset:offset + 3]),
            default=0,
        )
        scale = max(1.0, maximum * 1.1)
        self._draw_grid(painter, area, scale)

        painter.save()
        painter.setClipRect(area)
        for index in range(3):
            self._draw_trace(painter, area, points, start_ns, span_ns, scale, offset, index)
        painter.restore()

    def _draw_legend(self, painter, right, top, axes, latest):
        if latest:
            labels = [f"{axis} {value:.3g}" for axis, value in zip(axes, latest)]
        else:
            labels = axes
        metrics = painter.fontMetrics()
        left = right - sum(metrics.horizontalAdvance(label) + 25 for label in labels)
        for index, label in enumerate(labels):
            painter.setPen(QPen(QColor(COLORS[index]), 1.7, DASH_PATTERNS[index]))
            painter.drawLine(QPointF(left, top + 12), QPointF(left + 13, top + 12))
            painter.drawText(QPointF(left + 17, top + 17), label)
            left += metrics.horizontalAdvance(label) + 25

    def _draw_grid(self, painter, area, scale):
        for index in range(5):
            fraction = index / 4
            x = area.left() + fraction * area.width()
            y = area.top() + fraction * area.height()
            painter.setPen(QColor("#DDE5ED"))
            painter.drawLine(QPointF(x, area.top()), QPointF(x, area.bottom()))
            if index == 2:
                painter.setPen(QColor("#AAB8CA"))
            painter.drawLine(QPointF(area.left(), y), QPointF(area.right(), y))
            painter.setPen(QColor("#5B6E85"))
            label = QRectF(1, y - 10, area.left() - 6, 20)
            alignment = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            painter.drawText(label, alignment, f"{scale * (1 - index / 2):.3g}")

        painter.setPen(QColor("#5B6E85"))
        painter.drawText(QPointF(area.left(), area.bottom() + 16), f"−{self.history_seconds} s")
        painter.drawText(QRectF(area.right() - 32, area.bottom(), 32, 20),
                         Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, "0 s")

    def _draw_trace(self, painter, area, points, start_ns, span_ns, scale, offset, index):
        path = QPainterPath()
        last = None
        for received_ns, values in points:
            if values is None:
                last = None
                continue
            x = area.left() + (received_ns - start_ns) / span_ns * area.width()
            y = area.center().y() - values[offset + index] / scale * area.height() / 2
            point = QPointF(x, y)
            if last is None:
                path.moveTo(point)
            else:
                path.lineTo(point)
            last = point

        color = QColor(COLORS[index])
        painter.setPen(QPen(color, 1.65, DASH_PATTERNS[index]))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
        if last is not None:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            painter.drawEllipse(last, 2.3, 2.3)


class ArmTelemetry(QFrame):
    def __init__(self, side, on_painted, joint_count):
        super().__init__()
        self._side = side
        self._on_painted = on_painted
        self.setObjectName("panel")
        panel = QVBoxLayout(self)
        panel.setContentsMargins(15, 15, 15, 9)
        panel.setSpacing(8)

        heading = QHBoxLayout()
        title = QLabel(ARM_LABELS[side])
        title.setObjectName("panelTitle")
        heading.addWidget(title)
        heading.addStretch(1)
        self.joint_label = QLabel("等待关节反馈")
        self.joint_label.setObjectName("muted")
        heading.addWidget(self.joint_label)
        panel.addLayout(heading)
        self.joints = JointTable(self._record, joint_count)
        panel.addWidget(self.joints)
        self.force_label = QLabel("六维力")
        self.force_label.setObjectName("muted")
        self.force_label.setTextFormat(Qt.TextFormat.PlainText)
        self.force_label.setWordWrap(True)
        panel.addWidget(self.force_label)
        self.wrench = WrenchPlot(self._record)
        panel.addWidget(self.wrench, 1)

    def _record(self, stream, sample):
        self._on_painted(self._side, stream, sample)

    def refresh(self, arm):
        streams = arm["streams"]
        self.joint_label.setText(describe_stream(streams.get("joints", {})))
        wrench = streams.get("wrench", {})
        force_status = f"六维力反馈 · {describe_stream(wrench)}"
        if wrench.get("frame"):
            force_status += f' · {wrench["frame"]}'
        self.force_label.setText(force_status)
        self.joints.refresh(streams)
        self.wrench.refresh(wrench)


class TelemetryPage(QWidget):
    def __init__(self, on_painted, joint_counts):
        super().__init__()
        self.cards = {}
        self.arm_buttons = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        filters = QButtonGroup(self)
        for label, side in (("双臂", None), ("左臂", "left"), ("右臂", "right")):
            button = QPushButton(label)
            button.setCheckable(True)
            button.setObjectName("armFilter")
            button.setChecked(side is None)
            button.clicked.connect(lambda _checked, selected=side: self.select_arm(selected))
            filters.addButton(button)
            self.arm_buttons[side] = button
            toolbar.addWidget(button)

        toolbar.addStretch(1)
        self.pause_status = QLabel("曲线已暂停 · 关节实时更新")
        self.pause_status.setObjectName("muted")
        self.pause_status.hide()
        toolbar.addWidget(self.pause_status)
        window_label = QLabel("时间窗")
        window_label.setObjectName("muted")
        picker = QComboBox()
        for duration in HISTORY_OPTIONS:
            picker.addItem(f"{duration} 秒", duration)
        picker.setCurrentIndex(picker.findData(HISTORY_SECONDS))
        picker.currentIndexChanged.connect(lambda _index: self._set_history_seconds(picker.currentData()))
        window_label.setBuddy(picker)
        toolbar.addWidget(window_label)
        toolbar.addWidget(picker)
        self.pause_button = QPushButton("暂停曲线")
        self.pause_button.setCheckable(True)
        self.pause_button.setObjectName("pauseCurves")
        self.pause_button.toggled.connect(self._set_paused)
        toolbar.addWidget(self.pause_button)
        layout.addLayout(toolbar)

        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setObjectName("telemetryScroll")
        scroll.viewport().setObjectName("telemetryViewport")
        workspace = QWidget()
        workspace.setObjectName("telemetryWorkspace")
        cards_layout = QHBoxLayout(workspace)
        cards_layout.setContentsMargins(0, 0, 0, 0)
        cards_layout.setSpacing(12)
        for side in ARM_LABELS:
            card = ArmTelemetry(side, on_painted, joint_counts[side])
            self.cards[side] = card
            cards_layout.addWidget(card, 1)
        scroll.setWidget(workspace)
        layout.addWidget(scroll, 1)
        self.setStyleSheet("""
            QScrollArea#telemetryScroll, QWidget#telemetryViewport,
            QWidget#telemetryWorkspace { background: transparent; }
            QPushButton#armFilter { min-width: 48px; padding: 5px 10px; }
            QPushButton#armFilter:checked, QPushButton#pauseCurves:checked {
                background: #E8F0FF; color: #0E4CBF; border: 1px solid #A8C3F5;
            }
            QTableWidget#jointTelemetry { font-size: 12px; }
            QTableWidget#jointTelemetry QHeaderView::section { padding: 2px; font-size: 11px; }
        """)

    def select_arm(self, side=None):
        self.arm_buttons[side].setChecked(True)
        for arm, card in self.cards.items():
            card.setVisible(side is None or arm == side)

    def _set_history_seconds(self, duration):
        for card in self.cards.values():
            card.wrench.set_history_seconds(duration)

    def _set_paused(self, paused):
        self.pause_status.setVisible(paused)
        self.pause_button.setText("继续曲线" if paused else "暂停曲线")
        for card in self.cards.values():
            card.wrench.set_paused(paused)

    def refresh(self, arms):
        for side, card in self.cards.items():
            if card.isVisible():
                card.refresh(arms[side])
            else:
                card.wrench.refresh(arms[side]["streams"].get("wrench", {}))
