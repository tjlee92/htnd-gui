"""Small building blocks shared by the screens. The window frame parts are adapted from guiwallet."""

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from htnd_gui.ui import theme


def label(text: str = "", name: str | None = None, wrap: bool = False) -> QLabel:
    widget = QLabel(text)
    if name:
        widget.setObjectName(name)
    if wrap:
        widget.setWordWrap(True)
    return widget


class AccentButton(QPushButton):
    """A button whose colours come from the accent. It paints itself, so it follows a theme that changes colour
    (Cycle) without the style sheet being applied again, which is slow.

    The kinds: "primary" is filled with the accent, "accentOutline" has an accent outline, "small" is a small
    button that is filled with the accent while it is checked.
    """

    def __init__(self, text: str, kind: str) -> None:
        super().__init__(text)
        self.kind = kind
        self.setObjectName(kind)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        enabled, hover, pressed = self.isEnabled(), self.underMouse(), self.isDown()
        filled = self.kind == "primary" or (self.kind == "small" and self.isChecked())
        if filled:
            fill = QColor(theme.ACCENT)
            if not enabled:
                fill = QColor(theme.mix(theme.ACCENT, theme.BG, 0.62))
            elif pressed:
                fill = QColor(theme.mix(theme.ACCENT, "#000000", 0.12))
            elif hover:
                fill = QColor(theme.mix(theme.ACCENT, "#ffffff", 0.18))
            border, text = fill, QColor(theme.ON_ACCENT if enabled else theme.BG)
        else:
            fill = QColor(theme.BG if pressed else theme.PANEL)
            border = QColor(theme.ACCENT if self.kind == "accentOutline" else ("#55555c" if hover else theme.LINE))
            text = QColor(theme.ACCENT if self.kind == "accentOutline" else (theme.FG if enabled else "#66666c"))
        painter.setPen(QPen(border, 1))
        painter.setBrush(fill)
        painter.drawRoundedRect(rect, 6, 6)
        font = self.font()
        font.setBold(filled)
        painter.setFont(font)
        painter.setPen(text)
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.text())

    def sizeHint(self):
        # Wide enough for bold text, which is what a filled button is drawn in.
        hint = super().sizeHint()
        font = self.font()
        font.setBold(True)
        extra = QFontMetrics(font).horizontalAdvance(self.text()) - QFontMetrics(self.font()).horizontalAdvance(self.text())
        return hint.expandedTo(hint.__class__(hint.width() + max(0, extra), hint.height()))


class TabButton(QPushButton):
    """A tab. The line under the chosen one is painted here, in the accent colour."""

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.setObjectName("tab")

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self.isChecked():
            painter = QPainter(self)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.ACCENT))
            painter.drawRect(QRectF(0, self.height() - 3, self.width(), 3))


def button(text: str, name: str | None = None) -> QPushButton:
    widget = AccentButton(text, name) if name in ("primary", "accentOutline", "small") else QPushButton(text)
    if name and not isinstance(widget, AccentButton):
        widget.setObjectName(name)
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    return widget


def card() -> QFrame:
    frame = QFrame()
    frame.setObjectName("card")
    return frame


def clear(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().deleteLater()
        elif item.layout():
            clear(item.layout())


def number(value: int) -> str:
    return f"{value:,}"


def duration(seconds: float) -> str:
    seconds = int(max(0, seconds))
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    minutes = rest // 60
    if days:
        return f"{days} d {hours} h"
    if hours:
        return f"{hours} h {minutes:02d} min"
    if minutes:
        return f"{minutes} min"
    return f"{seconds} s"


class StatusDot(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(9, 9)
        self.colour = QColor(theme.DIM)

    def set_colour(self, colour: str) -> None:
        self.colour = QColor(colour)
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self.colour)
        painter.drawEllipse(self.rect())


class Badge(QWidget):
    """The small round tick, cross or waiting mark inside a pill."""

    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(22, 22)
        self.kind = "ok"

    def set_kind(self, kind: str) -> None:
        self.kind = kind
        self.update()

    def paintEvent(self, _event) -> None:
        colour = QColor({"ok": theme.OK, "bad": theme.BAD}.get(self.kind, theme.WARN))
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        fill = QColor(colour)
        fill.setAlpha(42)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawEllipse(self.rect())
        painter.setPen(QPen(colour, 1.8, c=Qt.PenCapStyle.RoundCap, j=Qt.PenJoinStyle.RoundJoin))
        x, y = self.width() / 2, self.height() / 2
        if self.kind == "ok":
            painter.drawPolyline([QPointF(x - 4, y), QPointF(x - 1, y + 3), QPointF(x + 4.5, y - 3)])
        elif self.kind == "bad":
            painter.drawLine(QPointF(x - 3.5, y - 3.5), QPointF(x + 3.5, y + 3.5))
            painter.drawLine(QPointF(x - 3.5, y + 3.5), QPointF(x + 3.5, y - 3.5))
        else:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(colour)
            for dx in (-5, 0, 5):
                painter.drawEllipse(QPointF(x + dx, y), 1.4, 1.4)


class Pill(QFrame):
    """A rounded status label with a mark in front of it, such as "Wallet RPC"."""

    def __init__(self, text: str) -> None:
        super().__init__()
        self.setObjectName("pill")
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 5, 16, 5)
        row.setSpacing(9)
        self.badge = Badge()
        self.text = label(text)
        row.addWidget(self.badge)
        row.addWidget(self.text)

    def set_kind(self, kind: str, tip: str = "") -> None:
        self.badge.set_kind(kind)
        self.setToolTip(tip)


VALUE_STYLE = "font-size: 22px; font-weight: 600; background: transparent;"


class StatCard(QFrame):
    def __init__(self, title: str, note: str = "") -> None:
        super().__init__()
        self.setObjectName("card")
        column = QVBoxLayout(self)
        column.setContentsMargins(18, 14, 18, 14)
        column.setSpacing(2)
        self.title = label(title, "muted")
        self.value = label("–")
        self.value.setStyleSheet(VALUE_STYLE)
        self.note = label(note, "note")
        column.addWidget(self.title)
        column.addWidget(self.value)
        column.addWidget(self.note)

    def set_content(self, title: str, value: str, note: str, warn: bool = False) -> None:
        self.title.setText(title)
        self.value.setText(value)
        self.value.setStyleSheet(VALUE_STYLE + (f" color: {theme.WARN};" if warn else ""))
        self.note.setText(note)


class Switch(QWidget):
    """The on/off switch from the Settings mockup."""

    toggled = Signal(bool)

    def __init__(self, on: bool = False) -> None:
        super().__init__()
        self.on = on
        self.setFixedSize(38, 21)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def set_on(self, on: bool) -> None:
        if on != self.on:
            self.on = on
            self.update()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.flip()

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return):
            self.flip()

    def flip(self) -> None:
        self.on = not self.on
        self.update()
        self.toggled.emit(self.on)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.ACCENT if self.on else theme.LINE))
        painter.drawRoundedRect(QRectF(self.rect()), 10.5, 10.5)
        painter.setBrush(QColor("#1b1b1d" if self.on else theme.DIM))
        painter.drawEllipse(QPointF(30 if self.on else 10.5, 10.5), 7.5, 7.5)
        if self.hasFocus():
            painter.setPen(QPen(QColor(theme.FG), 1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 10, 10)


class Meter(QWidget):
    """A thin bar: the whole PC's share in grey, the node's share in the accent colour on top, and a tick for a limit.

    The node's share glows in themes that glow.
    """

    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(18)
        self.total = 1.0
        self.pc = 0.0
        self.node = 0.0
        self.tick: float | None = None
        self.node_colour = ""

    def set_values(self, total: float, pc: float, node: float, tick: float | None = None, node_colour: str = "") -> None:
        self.total, self.pc, self.node, self.tick, self.node_colour = max(total, 1e-9), pc, node, tick, node_colour
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width, top, height = self.width(), 5.0, 8.0

        def share(value: float) -> float:
            return max(0.0, min(1.0, value / self.total)) * width

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.LINE))
        painter.drawRoundedRect(QRectF(0, top, width, height), 4, 4)
        painter.setBrush(QColor("#5b5b63"))
        painter.drawRoundedRect(QRectF(0, top, share(self.pc), height), 4, 4)
        accent = QColor(self.node_colour or theme.ACCENT)
        node_width = share(self.node)
        if node_width > 0:
            if theme.GLOW > 1.0:  # A faint halo for the themes that glow.
                for step in (3, 2, 1):
                    halo = QColor(accent)
                    halo.setAlphaF(min(1.0, 0.07 * theme.GLOW) * (4 - step) / 3)
                    painter.setBrush(halo)
                    painter.drawRoundedRect(QRectF(-step, top - step, node_width + 2 * step, height + 2 * step), 4 + step, 4 + step)
            painter.setBrush(accent)
            painter.drawRoundedRect(QRectF(0, top, node_width, height), 4, 4)
        if self.tick is not None:
            x = share(self.tick)
            painter.setPen(QPen(QColor(theme.FG), 2, c=Qt.PenCapStyle.RoundCap))
            painter.drawLine(QPointF(x, 1), QPointF(x, 17))


class WindowButton(QPushButton):
    """The title bar's minimise, maximise and close buttons, which draw their own symbols."""

    def __init__(self, kind: str, tooltip: str) -> None:
        super().__init__()
        self.kind = kind
        self.setObjectName("windowCloseButton" if kind == "close" else "windowButton")
        self.setFixedSize(32, 26)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setToolTip(tooltip)
        self.setAccessibleName(tooltip)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        hot = self.kind == "close" and self.underMouse()
        painter.setPen(QPen(QColor("#FFFFFF" if hot else theme.DIM), 1.4))
        x, y = self.width() / 2, self.height() / 2
        if self.kind == "close":
            painter.drawLine(QPointF(x - 4.5, y - 4.5), QPointF(x + 4.5, y + 4.5))
            painter.drawLine(QPointF(x - 4.5, y + 4.5), QPointF(x + 4.5, y - 4.5))
        elif self.kind == "maximise":
            painter.drawRect(QRectF(x - 4.5, y - 4.5, 9, 9))
        else:
            painter.drawLine(QPointF(x - 5, y), QPointF(x + 5, y))


class TitleBar(QFrame):
    """Replaces the Windows title bar: the app's name, minimise, maximise, close, and drag to move."""

    def __init__(self, title: str) -> None:
        super().__init__()
        self.setObjectName("titleBar")
        self.setFixedHeight(38)
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 0, 8, 0)
        row.setSpacing(4)
        row.addWidget(label(title, "appName"))
        row.addStretch()
        self.minimise = WindowButton("minimise", "Minimize")
        self.maximise = WindowButton("maximise", "Maximize")
        self.close_button = WindowButton("close", "Close")
        for widget in (self.minimise, self.maximise, self.close_button):
            row.addWidget(widget)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.window().windowHandle().startSystemMove()

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.maximise.click()


class ResizeGrip(QWidget):
    """An invisible strip along one edge or corner of the window, for dragging it to a new size."""

    def __init__(self, parent: QWidget, edges: Qt.Edge, cursor: Qt.CursorShape) -> None:
        super().__init__(parent)
        self.edges = edges
        self.setCursor(cursor)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.window().windowHandle().startSystemResize(self.edges)


def make_table(headers: list[str]) -> QTableWidget:
    """A plain list: no grid, no selection, rows 40 px high. Call fit_height after filling it."""
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(40)
    table.setShowGrid(False)
    table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    table.horizontalHeader().setStretchLastSection(False)
    table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
    for column in range(1, len(headers)):
        table.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
    header = table.horizontalHeader()
    header.setHighlightSections(False)
    header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    if headers[-1] == "":  # A column of buttons: wide enough for the button, whatever the header says.
        header.setSectionResizeMode(len(headers) - 1, QHeaderView.ResizeMode.Fixed)
        table.setColumnWidth(len(headers) - 1, 92)
    return table


def button_cell(table: QTableWidget, row: int, column: int, widget: QPushButton) -> None:
    """Put a button in a table cell, right-aligned and without a background of its own."""
    holder = QWidget()
    holder.setStyleSheet("background: transparent;")
    cell = QHBoxLayout(holder)
    cell.setContentsMargins(8, 0, 0, 0)
    cell.addStretch()
    cell.addWidget(widget)
    table.setCellWidget(row, column, holder)


def fit_height(table: QTableWidget) -> None:
    table.setFixedHeight(table.horizontalHeader().height() + 8 + table.rowCount() * table.verticalHeader().defaultSectionSize())


def table_text(table: QTableWidget, row: int, column: int, text: str, dim: bool = False) -> None:
    item = QTableWidgetItem(text)
    if dim:
        item.setForeground(QColor(theme.DIM))
    table.setItem(row, column, item)
