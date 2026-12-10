from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF


STYLESHEET = """
QWidget {
    color: #14243A;
    font-size: 13px;
}
QMainWindow, QWidget#workspace {
    background: #F0F3F7;
}
QFrame#sidebar {
    background: #12243A;
}
QFrame#sidebar QLabel {
    color: #C4D2E2;
}
QFrame#sidebar QLabel#brandName {
    color: #F7FBFF;
    font-size: 26px;
    font-weight: 700;
}
QFrame#sidebar QLabel#sectionCaption {
    color: #91A7BE;
    font-size: 12px;
}
QFrame#sidebar QFrame#sidebarLine {
    background: #2C4158;
    border: 0;
}
QPushButton#navigation {
    color: #C5D5E6;
    background: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    text-align: left;
    padding: 10px 8px;
    font-size: 14px;
}
QPushButton#navigation:hover {
    background: #1E3652;
    color: #FFFFFF;
}
QPushButton#navigation:checked {
    background: #244369;
    border-color: #385A81;
    color: #F8FBFF;
    font-weight: 700;
}
QPushButton#navigation:focus {
    border-color: #8CB7F8;
}
QFrame#workspaceHeader, QFrame#statusBar {
    background: #FFFFFF;
    border-bottom: 1px solid #DDE5ED;
}
QFrame#statusBar {
    border-top: 1px solid #DDE5ED;
    border-bottom: 0;
}
QLabel#pageTitle {
    font-size: 26px;
    font-weight: 700;
    color: #11243A;
}
QLabel#panelTitle {
    font-size: 18px;
    font-weight: 700;
}
QLabel#sectionTitle {
    font-size: 15px;
    font-weight: 700;
}
QLabel#metricValue {
    font-size: 30px;
    font-weight: 700;
}
QLabel#muted, QLabel#sectionCaption {
    color: #526781;
}
QFrame#panel {
    background: #FFFFFF;
    border: 1px solid #DDE5ED;
    border-radius: 10px;
}
QFrame#infoStrip {
    background: #F5F8FC;
    border: 1px solid #E0E8F1;
    border-radius: 6px;
}
QLabel#mode, QLabel#statusLabel {
    background: #EAF2FE;
    color: #234C82;
    border-radius: 5px;
    font-weight: 700;
    padding: 4px 8px;
}
QLabel#mode[mode="hardware"] {
    background: #FDF0DC;
    color: #7D470D;
}
QLabel#statusLabel[state="online"], QLabel#statusLabel[state="valid"] {
    background: #E1F4ED;
    color: #086849;
}
QLabel#statusLabel[state="receiving"] {
    background: #EAF2FE;
    color: #244E86;
}
QLabel#statusLabel[state="limited"], QLabel#statusLabel[state="waiting"] {
    background: #FCF0DB;
    color: #79430D;
}
QLabel#statusLabel[state="disabled"], QLabel#statusLabel[state="pending"] {
    background: #E9EEF4;
    color: #526781;
}
QLabel#statusLabel[state="stale"], QLabel#recordingError {
    background: #FCE9E6;
    color: #9E292C;
    border-radius: 5px;
    padding: 5px 8px;
}
QTableWidget {
    background: #FFFFFF;
    alternate-background-color: #F5F8FC;
    border: 1px solid #DDE5ED;
    gridline-color: #E4EAF2;
    selection-background-color: #DCEBFF;
    selection-color: #14243A;
}
QHeaderView::section {
    background: #EAF0F7;
    border: 0;
    border-right: 1px solid #DAE3ED;
    border-bottom: 1px solid #DAE3ED;
    padding: 8px 7px;
    font-weight: 700;
    color: #304968;
}
QComboBox, QLineEdit, QSpinBox, QPushButton {
    background: #FFFFFF;
    border: 1px solid #C5D3E1;
    border-radius: 6px;
    padding: 6px 10px;
}
QComboBox:focus, QLineEdit:focus, QSpinBox:focus, QPushButton:focus, QTableWidget:focus {
    border-color: #165DE8;
}
QComboBox QAbstractItemView {
    background: #FFFFFF;
    color: #14243A;
    selection-background-color: #DCEBFF;
    selection-color: #14243A;
}
QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 22px;
    border: 0;
}
QPushButton:hover {
    background: #EDF4FF;
}
QPushButton:checked, QPushButton#primaryButton {
    color: #FFFFFF;
    background: #165DE8;
    border-color: #165DE8;
    font-weight: 700;
}
QPushButton#primaryButton:hover {
    background: #0E4AC5;
}
QPushButton#primaryButton:focus {
    border-color: #082F80;
}
QPushButton:disabled {
    background: #EEF2F7;
    color: #72839A;
    border-color: #DDE5ED;
}
QProgressBar {
    background: #EAF0F7;
    border: 0;
    border-radius: 5px;
    min-height: 10px;
}
QProgressBar::chunk {
    background: #165DE8;
    border-radius: 5px;
}
QProgressBar[available="false"]::chunk {
    background: #EAF0F7;
}
QTabWidget::pane {
    border: 0;
}
QTabBar::tab {
    color: #425C7A;
    background: #E9EEF5;
    border: 1px solid transparent;
    border-radius: 5px;
    padding: 7px 14px;
    margin-right: 4px;
}
QTabBar::tab:selected {
    color: #103F88;
    background: #FFFFFF;
    border-color: #C5D3E1;
    font-weight: 700;
}
"""


def navigation_icon(page):
    pixmap = QPixmap(22, 22)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor("#C9DEF7"), 1.5))

    def polyline(points):
        painter.drawPolyline(QPolygonF([QPointF(x, y) for x, y in points]))

    if page == "overview":
        for x in (3.5, 12):
            for y in (3.5, 12):
                painter.drawRoundedRect(QRectF(x, y, 6.5, 6.5), 1.1, 1.1)
    elif page == "telemetry":
        polyline(((3, 18), (3, 4)))
        polyline(((3, 18), (19, 18)))
        polyline(((5, 14), (8, 10), (11, 13), (15, 6), (19, 9)))
    elif page == "tools":
        polyline(((4, 7), (8, 7), (8, 13), (5, 16)))
        polyline(((18, 7), (14, 7), (14, 13), (17, 16)))
        painter.drawLine(QPointF(8, 7), QPointF(14, 7))
        painter.drawLine(QPointF(11, 4), QPointF(11, 7))
    elif page == "diagnostics":
        polyline(((11, 3), (19.5, 18), (2.5, 18), (11, 3)))
        painter.drawLine(QPointF(11, 8), QPointF(11, 12.5))
        painter.drawPoint(QPointF(11, 15))
    else:
        polyline(((7, 3), (15, 3), (19, 7), (19, 19), (5, 19), (5, 3), (7, 3)))
        polyline(((15, 3), (15, 7), (19, 7)))
        painter.drawLine(QPointF(8, 11), QPointF(16, 11))
        painter.drawLine(QPointF(8, 14.5), QPointF(14, 14.5))
    painter.end()
    return QIcon(pixmap)
