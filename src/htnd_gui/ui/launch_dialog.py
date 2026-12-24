"""The launch parameters dialog: the options typed after htnd.exe, with a preview of the whole command."""

import subprocess
from dataclasses import replace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QPlainTextEdit, QVBoxLayout, QWidget

from htnd_gui import nodeargs
from htnd_gui.settings import DEFAULT_ARGS, Settings
from htnd_gui.ui import theme
from htnd_gui.ui.widgets import button, card, label

MONO = "font-family: Consolas, monospace; font-size: 13px;"


def _box(height: int, locked: bool) -> QPlainTextEdit:
    box = QPlainTextEdit()
    box.setReadOnly(locked)
    box.setFixedHeight(height)
    box.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
    background = "#1d1d20" if locked else theme.CONSOLE
    box.setStyleSheet(f"{MONO} background: {background}; color: {theme.DIM if locked else theme.FG}; border: 1px solid {theme.LINE}; border-radius: 6px; padding: 6px 10px;")
    if locked:
        box.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    return box


class LaunchDialog(QDialog):
    def __init__(self, parent: QWidget, settings: Settings) -> None:
        super().__init__(parent)
        self.settings = settings
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setModal(True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        frame = card()
        frame.setFixedWidth(660)
        outer.addWidget(frame)
        column = QVBoxLayout(frame)
        column.setContentsMargins(24, 22, 24, 18)
        column.setSpacing(0)

        heading = label("Launch parameters", "h")
        heading.setStyleSheet("font-size: 19px; font-weight: 600;")
        column.addWidget(heading)
        column.addSpacing(8)
        column.addWidget(label("Extra options for htnd, written as you would type them after htnd. The peers listed at first are the defaults for mainnet. You can remove them.", "muted", wrap=True))

        column.addSpacing(14)
        column.addWidget(label("Always added by HTND-gui", "note"))
        column.addSpacing(5)
        self.locked = _box(54, locked=True)
        column.addWidget(self.locked)

        column.addSpacing(14)
        column.addWidget(label("Your options", "note"))
        column.addSpacing(5)
        self.edit = _box(70, locked=False)
        self.edit.setPlainText(settings.extra_args)
        self.edit.setPlaceholderText("For example: -a 203.0.113.5:42421 --maxinpeers=64")
        self.edit.textChanged.connect(self._update)
        column.addWidget(self.edit)
        self.problem = label("", "error")
        column.addWidget(self.problem)

        self.banner = QFrame()
        self.banner.setObjectName("banner")
        banner_row = QHBoxLayout(self.banner)
        banner_row.setContentsMargins(14, 10, 14, 10)
        self.banner_text = label("", wrap=True)
        banner_row.addWidget(self.banner_text)
        column.addSpacing(10)
        column.addWidget(self.banner)

        column.addSpacing(14)
        column.addWidget(label("The command that will run", "note"))
        column.addSpacing(5)
        self.preview = _box(78, locked=True)
        column.addWidget(self.preview)
        column.addSpacing(10)
        column.addWidget(label("Takes effect the next time the node starts. htnd also reads its usual htnd.conf, as it does when started from the command line.", "note", wrap=True))

        column.addSpacing(16)
        row = QHBoxLayout()
        reset = button("Reset to defaults", "link")
        reset.clicked.connect(lambda: self.edit.setPlainText(DEFAULT_ARGS))
        cancel = button("Cancel")
        cancel.clicked.connect(self.reject)
        self.save = button("Save", "primary")
        self.save.clicked.connect(self.accept)
        row.addWidget(reset)
        row.addStretch()
        row.addSpacing(10)
        row.addWidget(cancel)
        row.addWidget(self.save)
        column.addLayout(row)
        self._update()

    def text(self) -> str:
        """The options as typed, on one line."""
        return " ".join(self.edit.toPlainText().split())

    def _update(self) -> None:
        text = self.text()
        problem = nodeargs.parse_problem(text)
        self.problem.setText(problem)
        self.problem.setVisible(bool(problem))
        self.save.setEnabled(not problem)
        trial = replace(self.settings, extra_args=text)
        self.locked.setPlainText(subprocess.list2cmdline(nodeargs.locked_args(trial)))
        self.preview.setPlainText(nodeargs.command_preview(trial))

        arguments = nodeargs.extra_list(trial)
        notes = []
        if nodeargs.has_flag(arguments, "saferpc"):
            notes.append(
                f'<b style="color:{theme.FG}">--saferpc is set.</b> '
                f'<span style="color:{theme.DIM}">htnd then refuses the stop request, so HTND-gui stops it with an interrupt instead. '
                "Add peer, Ban and Unban will not work.</span>"
            )
        elif nodeargs.rpc_is_exposed(trial):
            notes.append(
                f'<b style="color:{theme.FG}">RPC is open to other computers.</b> '
                f'<span style="color:{theme.DIM}">The RPC interface has no password. Without --saferpc, anyone who can reach the port can also stop the node.</span>'
            )
        if nodeargs.has_flag(arguments, "reset-db"):
            notes.append(
                f'<b style="color:{theme.FG}">--reset-db is set.</b> '
                f'<span style="color:{theme.DIM}">htnd deletes the node data every time you start the node. Automatic restarts '
                "leave it out. To start over once, right-click the ring and choose Clean sync instead.</span>"
            )
        if nodeargs.appdir_overridden(trial):
            notes.append(
                f'<b style="color:{theme.FG}">--appdir is set.</b> '
                f'<span style="color:{theme.DIM}">It replaces the Data folder in Settings.</span>'
            )
        self.banner.setVisible(bool(notes))
        self.banner_text.setText("<br>".join(notes))
