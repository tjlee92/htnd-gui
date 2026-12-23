"""A strip under the tabs that tells the user something needs attention, like an "update available" bar.

Its colours are fixed (amber for a warning, red for trouble), so it does not depend on the theme and needs no repaint
while the Cycle theme turns.
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from htnd_gui.ui import theme

KINDS = {"warn": theme.WARN, "bad": theme.BAD, "info": theme.OK}  # "info": good news, such as an update.


class NoticeStrip(QFrame):
    action_clicked = Signal()
    dismissed = Signal()

    def __init__(self, kind: str, action_text: str | None = None, icon: str = "!") -> None:
        super().__init__()
        colour = KINDS[kind]
        self.setObjectName("noticeStrip")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(
            f"#noticeStrip {{ background: {_tint(colour, 0.12)}; border: none; border-bottom: 1px solid {_tint(colour, 0.38)}; }}"
            f"#noticeStrip QLabel {{ background: transparent; }}"
            f"#noticeIcon {{ border: 2px solid {colour}; border-radius: 13px; color: {colour}; font-weight: 700; font-size: 15px; }}"
            f"#noticeTitle {{ font-size: 14px; font-weight: 600; }}"
            f"#noticeDetail {{ font-size: 12.5px; color: {theme.DIM}; }}"
            f"#noticeAction {{ background: transparent; border: 1px solid {colour}; color: {colour}; border-radius: 7px; padding: 6px 14px; font-size: 13px; font-weight: 600; }}"
            f"#noticeAction:hover {{ background: {_tint(colour, 0.16)}; }}"
            f"#noticeDismiss {{ background: transparent; border: none; color: {theme.DIM}; text-decoration: underline; padding: 6px 4px; font-size: 13px; }}"
            f"#noticeDismiss:hover {{ color: {theme.FG}; }}"
        )
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 9, 16, 9)
        row.setSpacing(14)
        mark = QLabel(icon)
        mark.setObjectName("noticeIcon")
        mark.setFixedSize(26, 26)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(mark)
        column = QVBoxLayout()
        column.setSpacing(2)
        self.title = QLabel()
        self.title.setObjectName("noticeTitle")
        self.detail = QLabel()
        self.detail.setObjectName("noticeDetail")
        self.detail.setWordWrap(True)
        column.addWidget(self.title)
        column.addWidget(self.detail)
        row.addLayout(column, 1)
        self.action = QPushButton(action_text or "")
        self.action.setObjectName("noticeAction")
        self.action.setCursor(Qt.CursorShape.PointingHandCursor)
        self.action.setVisible(bool(action_text))
        self.action.clicked.connect(self.action_clicked.emit)
        row.addWidget(self.action)
        dismiss = QPushButton("Dismiss")
        dismiss.setObjectName("noticeDismiss")
        dismiss.setCursor(Qt.CursorShape.PointingHandCursor)
        dismiss.clicked.connect(self.dismissed.emit)
        row.addWidget(dismiss)
        self.setVisible(False)

    def set_text(self, title: str, detail: str) -> None:
        self.title.setText(title)
        self.detail.setText(detail)


def _tint(colour: str, strength: float) -> str:
    """The colour as a see-through overlay, so it sits on the window background."""
    r, g, b = int(colour[1:3], 16), int(colour[3:5], 16), int(colour[5:7], 16)
    return f"rgba({r},{g},{b},{strength})"
