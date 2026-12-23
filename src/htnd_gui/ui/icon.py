"""The app's icon, drawn in code: an amber ring around a dark disc."""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap

from htnd_gui.ui import theme


def make_icon() -> QIcon:
    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        stroke = max(1.6, size * 0.11)
        box = QRectF(stroke / 2 + 0.5, stroke / 2 + 0.5, size - stroke - 1, size - stroke - 1)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.BG))
        painter.drawEllipse(box)
        painter.setPen(QPen(QColor(theme.ACCENT), stroke, c=Qt.PenCapStyle.RoundCap))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(box)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.ACCENT))
        centre = QPointF(size / 2, size / 2)
        third = size * 0.17
        painter.drawPolygon([QPointF(centre.x() - third * 0.7, centre.y() - third), QPointF(centre.x() - third * 0.7, centre.y() + third), QPointF(centre.x() + third * 1.1, centre.y())])
        painter.end()
        icon.addPixmap(pixmap)
    return icon
