"""The big ring: shows what the node is doing, and is the start/stop button.

Drawn by hand so it can have the thin rounded ring, the soft glow and the raised disc of the approved mockups.
"""

import math
from dataclasses import dataclass

from PySide6.QtCore import QEasingCurve, QPoint, QPointF, QRectF, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

from htnd_gui.ui import theme

ACCENT = "accent"  # Where a RingView names this instead of a colour, the theme's current accent is used, so the ring
# follows a theme that changes colour (Cycle) without anyone having to describe it again.

DIAMETER = 231  # About 10% larger than the first mockups.
MARGIN = 18  # Room around the ring for its glow.
STROKE = 7.7
DISC_INSET = 18.7

def hover_fill(kind: str) -> tuple[str, str, str]:
    """Colours of the disc when the mouse is over a button ring: top, middle, bottom."""
    if kind == "go":
        return (theme.mix(theme.ACCENT, "#ffffff", 0.22), theme.ACCENT, theme.mix(theme.ACCENT, "#000000", 0.14))
    return ("#f09a93", "#e5736b", "#d65c54")


@dataclass(frozen=True)
class RingView:
    colour: str
    fraction: float | None = None  # None draws a full ring. Otherwise how much of it is filled, 0 to 1.
    spin: bool = False  # A short arc that turns, for "working, no percentage".
    icon: str = ""  # "play", "stop", "check", "retry"
    icon_colour: str = theme.FG
    big: str = ""  # Large light text: a percentage or a countdown.
    label: str = ""  # Small capitals under the icon.
    sub: str = ""  # Small dim text.
    hover: str = ""  # "go" or "halt": the colour the disc turns under the mouse. Empty: not a button.
    hover_icon: str = ""
    hover_label: str = ""
    tip: str = ""


class RingButton(QWidget):
    clicked = Signal()
    menu_requested = Signal(QPoint)  # A right click on the ring (or the menu key), at this point of the screen.

    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(DIAMETER + 2 * MARGIN, DIAMETER + 2 * MARGIN)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.view = RingView(theme.LINE)
        self._hover = 0.0
        self._angle = 0.0
        self._animation = QVariantAnimation(self)
        self._animation.setDuration(160)
        self._animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._animation.valueChanged.connect(self._set_hover)
        self._spinner = QTimer(self)
        self._spinner.setInterval(16)
        self._spinner.timeout.connect(self._turn)

    # ---- state ----

    def set_view(self, view: RingView) -> None:
        if view == self.view:
            return
        self.view = view
        self.setCursor(Qt.CursorShape.PointingHandCursor if view.hover else Qt.CursorShape.ArrowCursor)
        self.setToolTip(view.tip)
        self.setAccessibleName(view.hover_label or view.label or view.sub)
        if view.spin and not self._spinner.isActive():
            self._spinner.start()
        elif not view.spin:
            self._spinner.stop()
        if not view.hover:
            self._hover = 0.0
        self.update()

    def _turn(self) -> None:
        self._angle = (self._angle + 4.0) % 360
        self.update()

    def _set_hover(self, value) -> None:
        self._hover = float(value)
        self.update()

    def _glide(self, target: float) -> None:
        self._animation.stop()
        self._animation.setStartValue(self._hover)
        self._animation.setEndValue(target)
        self._animation.start()

    # ---- the mouse and keyboard ----

    def _inside(self, point: QPointF) -> bool:
        centre = QPointF(self.width() / 2, self.height() / 2)
        return math.hypot(point.x() - centre.x(), point.y() - centre.y()) <= DIAMETER / 2

    def enterEvent(self, event) -> None:
        if self.view.hover:
            self._glide(1.0)

    def leaveEvent(self, event) -> None:
        self._glide(0.0)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.view.hover and self._inside(event.position()):
            self.clicked.emit()

    def contextMenuEvent(self, event) -> None:
        if event.reason() != event.Reason.Mouse or self._inside(QPointF(event.pos())):
            self.menu_requested.emit(event.globalPos())

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.view.hover:
            self.clicked.emit()
        else:
            super().keyPressEvent(event)

    # ---- drawing ----

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        centre = QPointF(self.width() / 2, self.height() / 2)
        view = self.view
        hot = self._hover if view.hover else 0.0

        ring_colour = QColor(theme.ACCENT if view.colour == ACCENT else view.colour)
        if hot and view.hover == "halt":
            ring_colour = _mix(ring_colour, QColor(theme.BAD), hot)
        self._draw_ring(painter, centre, ring_colour, hot)
        self._draw_disc(painter, centre, hot)
        self._draw_content(painter, centre, hot)
        if self.hasFocus():
            painter.setPen(QPen(QColor(theme.FG), 1, Qt.PenStyle.DotLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(centre, DIAMETER / 2 + 8, DIAMETER / 2 + 8)

    def _arc(self) -> tuple[float, float]:
        """Start angle and span, in 1/16 degrees as Qt wants them, or a full circle."""
        view = self.view
        if view.spin:
            return (90 - self._angle) * 16, -int(0.28 * 360 * 16)
        if view.fraction is None:
            return 90 * 16, -360 * 16
        return 90 * 16, -int(max(0.0, min(1.0, view.fraction)) * 360 * 16)

    def _draw_ring(self, painter: QPainter, centre: QPointF, colour: QColor, hot: float) -> None:
        radius = DIAMETER / 2 - STROKE / 2
        box = QRectF(centre.x() - radius, centre.y() - radius, 2 * radius, 2 * radius)
        start, span = self._arc()
        partial = self.view.fraction is not None or self.view.spin
        if partial:
            painter.setPen(QPen(QColor(theme.LINE), STROKE))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(box)
        # The glow: the same arc drawn wider and fainter, several times over. A neon theme has more layers, wider
        # and brighter, which makes it look lit.
        strength = theme.GLOW
        glow = (0.30 + 0.25 * hot) * min(strength, 2.6)
        layers = 7 if strength <= 1.5 else 11
        for step in range(layers, 0, -1):
            tone = QColor(colour)
            tone.setAlphaF(min(1.0, glow * 0.16 * (1 - step / (layers + 1)) ** 1.6))
            pen = QPen(tone, STROKE + step * (3.4 if strength <= 1.5 else 4.2), c=Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.drawArc(box, int(start), int(span))
        painter.setPen(QPen(colour, STROKE, c=Qt.PenCapStyle.RoundCap))
        painter.drawArc(box, int(start), int(span))

    def _draw_disc(self, painter: QPainter, centre: QPointF, hot: float) -> None:
        radius = DIAMETER / 2 - DISC_INSET
        painter.setPen(Qt.PenStyle.NoPen)
        # Shadow under the raised disc.
        shadow = QRadialGradient(QPointF(centre.x(), centre.y() + 10), radius + 12)
        shadow.setColorAt(0.78, QColor(0, 0, 0, 110))
        shadow.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setBrush(QBrush(shadow))
        painter.drawEllipse(QPointF(centre.x(), centre.y() + 10), radius + 12, radius + 12)
        # The disc itself, lit from above.
        base = QRadialGradient(QPointF(centre.x(), centre.y() - radius * 1.05), radius * 2.1)
        base.setColorAt(0.0, QColor("#323237"))
        base.setColorAt(0.58, QColor("#242427"))
        base.setColorAt(1.0, QColor("#1e1e20"))
        painter.setBrush(QBrush(base))
        painter.drawEllipse(centre, radius, radius)
        if hot > 0 and self.view.hover in ("go", "halt"):
            top, middle, bottom = (QColor(c) for c in hover_fill(self.view.hover))
            fill = QLinearGradient(QPointF(centre.x() - radius * 0.5, centre.y() - radius), QPointF(centre.x() + radius * 0.5, centre.y() + radius))
            fill.setColorAt(0.0, top)
            fill.setColorAt(0.55, middle)
            fill.setColorAt(1.0, bottom)
            painter.setOpacity(hot)
            painter.setBrush(QBrush(fill))
            painter.drawEllipse(centre, radius, radius)
            painter.setOpacity(1.0)
        # A thin light edge along the top.
        rim = QColor(255, 255, 255, int(20 + 60 * hot))
        painter.setPen(QPen(rim, 1.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawArc(QRectF(centre.x() - radius + 0.6, centre.y() - radius + 0.6, 2 * radius - 1.2, 2 * radius - 1.2), 35 * 16, 110 * 16)

    def _draw_content(self, painter: QPainter, centre: QPointF, hot: float) -> None:
        view = self.view
        dark = QColor(theme.ON_ACCENT if view.hover == "go" else "#1b1b1d")
        if view.hover and hot > 0:
            painter.setOpacity(1 - hot)
        icon_colour = QColor(theme.ACCENT if view.icon_colour == ACCENT else view.icon_colour)
        self._stack(painter, centre, view.icon, icon_colour, view.big, view.label, view.sub, QColor(theme.FG))
        if view.hover and hot > 0:
            painter.setOpacity(hot)
            self._stack(painter, centre, view.hover_icon, dark, "", view.hover_label, "", dark)
        painter.setOpacity(1.0)

    def _stack(self, painter, centre, icon, icon_colour, big, label, sub, text_colour) -> None:
        """Icon, big text, label and small text, stacked and centred as a group."""
        gap = 9
        parts = []  # (kind, height)
        icon_size = {"play": 46, "stop": 40, "check": 54, "retry": 44}.get(icon, 0)
        if icon_size:
            parts.append(("icon", icon_size))
        if big:
            parts.append(("big", 54))
        if label:
            parts.append(("label", 16))
        if sub:
            parts.append(("sub", 16))
        if not parts:
            return
        total = sum(height for _, height in parts) + gap * (len(parts) - 1)
        y = centre.y() - total / 2
        for kind, height in parts:
            if kind == "icon":
                _draw_icon(painter, icon, QPointF(centre.x(), y + height / 2), height, icon_colour)
            else:
                rect = QRectF(centre.x() - 95, y, 190, height)
                font = QFont(theme.FONT)
                if kind == "big":
                    font.setPixelSize(50)
                    font.setWeight(QFont.Weight.Light)
                    painter.setPen(text_colour)
                    text = big
                elif kind == "label":
                    font.setPixelSize(13)
                    font.setWeight(QFont.Weight.DemiBold)
                    font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.8)
                    painter.setPen(text_colour)
                    text = label.upper()
                else:
                    font.setPixelSize(12)
                    painter.setPen(QColor(theme.DIM) if text_colour != QColor("#1b1b1d") else text_colour)
                    text = sub
                painter.setFont(font)
                painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
            y += height + gap


def _mix(a: QColor, b: QColor, amount: float) -> QColor:
    return QColor(
        int(a.red() + (b.red() - a.red()) * amount),
        int(a.green() + (b.green() - a.green()) * amount),
        int(a.blue() + (b.blue() - a.blue()) * amount),
    )


def _draw_icon(painter: QPainter, kind: str, centre: QPointF, size: float, colour: QColor) -> None:
    cx, cy = centre.x(), centre.y()
    s = size
    painter.setBrush(Qt.BrushStyle.NoBrush)
    if kind == "play":
        path = QPainterPath()
        path.moveTo(cx - s * 0.20, cy - s * 0.30)
        path.lineTo(cx - s * 0.20, cy + s * 0.30)
        path.lineTo(cx + s * 0.34, cy)
        path.closeSubpath()
        painter.setPen(QPen(colour, s * 0.13, c=Qt.PenCapStyle.RoundCap, j=Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(colour)
        painter.drawPath(path)
    elif kind == "stop":
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(colour)
        painter.drawRoundedRect(QRectF(cx - s * 0.32, cy - s * 0.32, s * 0.64, s * 0.64), s * 0.15, s * 0.15)
    elif kind == "check":
        painter.setPen(QPen(colour, s * 0.09, c=Qt.PenCapStyle.RoundCap, j=Qt.PenJoinStyle.RoundJoin))
        painter.drawPolyline([QPointF(cx - s * 0.24, cy + s * 0.02), QPointF(cx - s * 0.06, cy + s * 0.20), QPointF(cx + s * 0.27, cy - s * 0.18)])
    elif kind == "retry":
        painter.setPen(QPen(colour, s * 0.10, c=Qt.PenCapStyle.RoundCap, j=Qt.PenJoinStyle.RoundJoin))
        box = QRectF(cx - s * 0.33, cy - s * 0.33, s * 0.66, s * 0.66)
        painter.drawArc(box, 70 * 16, -300 * 16)
        # Arrow head at the end of the arc, pointing along it.
        tip = QPointF(cx + s * 0.33 * math.cos(math.radians(70)), cy - s * 0.33 * math.sin(math.radians(70)))
        painter.drawPolyline([QPointF(tip.x() + s * 0.20, tip.y() - s * 0.02), tip, QPointF(tip.x() + s * 0.02, tip.y() + s * 0.20)])
