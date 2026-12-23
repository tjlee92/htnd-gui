"""The Log screen: htnd's output, with filters and a search box."""

import html
import os
import re

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QLineEdit, QPlainTextEdit, QVBoxLayout, QWidget

from htnd_gui import logparse, node, nodeargs
from htnd_gui.ui import theme
from htnd_gui.ui.widgets import button, label

LEVELS = {"all": None, "warnings": {"WRN", "ERR", "CRT"}, "errors": {"ERR", "CRT"}}
TAIL_BYTES = 96 * 1024
COLOURS = {"WRN": theme.WARN, "ERR": theme.BAD, "CRT": theme.BAD}
LONG_HASH = re.compile(r"\b([0-9a-f]{8})[0-9a-f]{40,}([0-9a-f]{8})\b")


def shorten_hashes(text: str) -> str:
    """A 64-character hash shown as its first and last eight, so a line fits the window. Only the display is shortened:
    search and the log file keep the whole hash."""
    return LONG_HASH.sub(lambda found: f"{found.group(1)}…{found.group(2)}", text)


class LogPage(QWidget):
    def __init__(self, manager: node.NodeManager) -> None:
        super().__init__()
        self.manager = manager
        self.mode = "all"
        page = QVBoxLayout(self)
        page.setContentsMargins(16, 22, 16, 18)  # Wide, so that a line of the log fits without scrolling.
        page.setSpacing(14)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.group = QButtonGroup(self)
        for key, text in (("all", "All"), ("warnings", "Warnings"), ("errors", "Errors")):
            filter_button = button(text, "small")
            filter_button.setCheckable(True)
            filter_button.setChecked(key == "all")
            filter_button.clicked.connect(lambda _=False, k=key: self._mode(k))
            self.group.addButton(filter_button)
            row.addWidget(filter_button)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search the log")
        self.search.textChanged.connect(lambda _: self._rebuild())
        self.open_folder = button("Open log folder")
        self.open_folder.clicked.connect(self.open_log_folder)
        row.addWidget(self.search, 1)
        row.addWidget(self.open_folder)
        page.addLayout(row)

        self.view = QPlainTextEdit()
        self.view.setObjectName("logView")
        self.view.setReadOnly(True)
        self.view.setMaximumBlockCount(node.LOG_LINES)
        self.view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        page.addWidget(self.view, 1)
        self.note = label("", "hint")
        page.addWidget(self.note)

        manager.log_line.connect(self._added)
        manager.state_changed.connect(lambda _: self._rebuild())
        # A node the app did not start has no captured output, so its log file is read now and then.
        self.timer = QTimer(self)
        self.timer.setInterval(3000)
        self.timer.timeout.connect(self._refresh_from_file)
        self._from_file = False
        self._rebuild()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.timer.start()
        self._rebuild()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self.timer.stop()

    def _refresh_from_file(self) -> None:
        if self._from_file and self.manager.state == node.EXTERNAL:
            self._rebuild()

    def _file_tail(self) -> list[str]:
        """The end of htnd's own log file: what a node started elsewhere wrote, or the last run's output."""
        path = nodeargs.log_folder(self.manager.settings()) / "htnd.log"
        try:
            with path.open("rb") as handle:
                handle.seek(0, os.SEEK_END)
                size = handle.tell()
                handle.seek(max(0, size - TAIL_BYTES))
                text = handle.read().decode("utf-8", errors="replace")
        except OSError:
            return []
        lines = text.splitlines()
        return lines[1:] if size > TAIL_BYTES else lines  # The first line of a cut is only a fragment.

    def _mode(self, key: str) -> None:
        self.mode = key
        self._rebuild()

    def _wanted(self, text: str) -> bool:
        levels = LEVELS[self.mode]
        if levels is not None:
            parsed = logparse.parse_line(text)
            if not parsed or parsed[1] not in levels:
                return False
        needle = self.search.text().strip().lower()
        return not needle or needle in text.lower()

    def _format(self, text: str) -> str:
        text = shorten_hashes(text)
        parsed = logparse.parse_line(text)
        if not parsed:
            return f'<span style="color:{theme.DIM}">{html.escape(text)}</span>'
        stamp, level, message = parsed
        colour = COLOURS.get(level, theme.DIM)
        return (
            f'<span style="color:{theme.DIM}">{html.escape(stamp)}</span> '
            f'<span style="color:{colour}">[{level}]</span> '
            f'<span style="color:{theme.FG if level in COLOURS else "#c8c8cd"}">{html.escape(message)}</span>'
        )

    def _added(self, text: str) -> None:
        if self._wanted(text):
            scroll = self.view.verticalScrollBar()
            at_end = scroll.value() >= scroll.maximum() - 4
            self.view.appendHtml(self._format(text))
            if at_end:
                scroll.setValue(scroll.maximum())

    def _rebuild(self) -> None:
        self.view.clear()
        source = list(self.manager.lines)
        self._from_file = not source
        if self._from_file:
            source = self._file_tail()
        lines = [self._format(line) for line in source if self._wanted(line)]
        if lines:
            self.view.appendHtml("<br>".join(lines))
            scroll = self.view.verticalScrollBar()
            scroll.setValue(scroll.maximum())
        self._update_note()

    def _update_note(self) -> None:
        if self.manager.lines:
            self.note.setText("")
        elif self.manager.state == node.EXTERNAL:
            self.note.setText("This node was not started by HTND-gui. Showing the end of its log file.")
        elif self.view.document().isEmpty():
            self.note.setText("The log appears here once the node has started.")
        else:
            self.note.setText("Showing the end of the log file from an earlier run.")

    def open_log_folder(self) -> None:
        folder = nodeargs.log_folder(self.manager.settings())
        folder.mkdir(parents=True, exist_ok=True)
        os.startfile(folder)  # Opens it in Explorer. This app is for Windows.
