"""The two cards on the left of the ring: the sync steps while synchronising, and details of the node otherwise."""

from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QVBoxLayout

from htnd_gui import logparse
from htnd_gui.ui import theme
from htnd_gui.ui.widgets import card, label


class SyncCard(QFrame):
    """Five steps one under another, of a first sync or of a Quick sync. The current one shows its percentage."""

    def __init__(self, title: str = "SYNC", steps: tuple[str, ...] = logparse.STEPS) -> None:
        super().__init__()
        self.steps = steps
        self.setObjectName("card")
        column = QVBoxLayout(self)
        column.setContentsMargins(18, 14, 18, 14)
        column.setSpacing(2)
        column.addWidget(label(title, "caps"))
        column.addSpacing(6)
        self.rows = []
        for _name in steps:
            row = QHBoxLayout()
            mark, name, percent = label(""), label(""), label("")
            mark.setFixedWidth(18)
            row.addWidget(mark)
            row.addWidget(name)
            row.addStretch()
            row.addWidget(percent)
            column.addLayout(row)
            column.addSpacing(5)
            self.rows.append((mark, name, percent))

    def show_step(self, current: int, percent: int | None) -> None:
        for index, (mark, name, percent_label) in enumerate(self.rows):
            title = self.steps[index]
            if index < current:
                colour, glyph, weight = theme.FG, "✓", "400"
            elif index == current:
                colour, glyph, weight = theme.ACCENT, "●", "600"
            else:
                colour, glyph, weight = theme.DIM, "○", "400"
            style = f"color: {colour}; font-weight: {weight}; background: transparent;"
            for widget in (mark, name, percent_label):
                widget.setStyleSheet(style)
            mark.setText(glyph)
            name.setText(title)
            percent_label.setText(f"{percent}%" if index == current and percent is not None else "")


class NodeCard(QFrame):
    """Details that are not in the header: how long it has run, the size of its data, its memory limit, its RPC address."""

    ROWS = ("Running for", "Data on disk", "Memory limit", "RPC address")

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("card")
        column = QVBoxLayout(self)
        column.setContentsMargins(18, 14, 18, 14)
        column.setSpacing(8)
        column.addWidget(label("NODE", "caps"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(9)
        self.values = {}
        for index, name in enumerate(self.ROWS):
            grid.addWidget(label(name, "muted"), index, 0)
            value = label("–")
            self.values[name] = value
            grid.addWidget(value, index, 1)
        grid.setColumnStretch(1, 1)
        column.addLayout(grid)

    def show_values(self, values: dict[str, str]) -> None:
        for name, widget in self.values.items():
            widget.setText(values.get(name, "–"))


def blank() -> QFrame:
    """A placeholder that keeps the ring in the middle when there is no card on its left."""
    frame = card()
    frame.setStyleSheet("background: transparent; border: 0;")
    return frame
