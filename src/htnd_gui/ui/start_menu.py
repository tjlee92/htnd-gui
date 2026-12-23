"""The ring's right-click menu: three ways to start, each with a line saying what it does."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QMenu, QVBoxLayout, QWidget, QWidgetAction

from htnd_gui.ui import theme
from htnd_gui.ui.widgets import label


class _Item(QFrame):
    def __init__(self, menu: QMenu, action: QWidgetAction, title: str, note: str, enabled: bool) -> None:
        super().__init__()
        self.menu = menu
        self.action = action
        self.setObjectName("startItem")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setMinimumWidth(260)
        column = QVBoxLayout(self)
        column.setContentsMargins(18, 7, 18, 7)
        column.setSpacing(1)
        heading, under = label(title), label(note, "note")
        if not enabled:
            heading.setStyleSheet("color: #66666c; background: transparent;")
        column.addWidget(heading)
        column.addWidget(under)
        self.setEnabled(enabled)
        self.highlight(False)

    def highlight(self, on: bool) -> None:
        self.setStyleSheet(f"#startItem {{ background: {theme.LINE if on else 'transparent'}; border-radius: 4px; }}")

    def enterEvent(self, event) -> None:
        self.menu.setActiveAction(self.action)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.menu.close()
            self.action.trigger()
        event.accept()


def start_menu(parent: QWidget, on_normal, on_quick, on_clean, quick_unavailable: str = "") -> QMenu:
    """`quick_unavailable` greys Quick sync and says why."""
    menu = QMenu(parent)
    items: list[_Item] = []

    def add(title: str, note: str, chosen, enabled: bool = True) -> None:
        action = QWidgetAction(menu)
        item = _Item(menu, action, title, note, enabled)
        action.setDefaultWidget(item)
        action.setEnabled(enabled)
        action.setText(title)  # For screen readers; the widget is what is drawn.
        action.triggered.connect(lambda _=False: chosen())
        menu.addAction(action)
        items.append(item)

    add("Normal sync", "Start the node with the data it has", on_normal)
    add("Quick sync…", quick_unavailable or "Download a recent copy of the data first", on_quick, not quick_unavailable)
    menu.addSeparator()
    add("Clean sync…", "Delete the data and sync from the start", on_clean)

    def highlight(active) -> None:  # Both the mouse and the arrow keys end up here.
        for item in items:
            item.highlight(item.action is active)

    menu.hovered.connect(highlight)
    return menu
