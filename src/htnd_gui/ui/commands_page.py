"""The Commands screen: run any htnctl command and read the answer."""

import shlex

from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QPlainTextEdit, QVBoxLayout, QWidget

from htnd_gui import ctl, node
from htnd_gui.background import run_in_background
from htnd_gui.ui.dialogs import ask
from htnd_gui.ui.widgets import button, label

COMMON = ["GetInfo", "GetBlockDagInfo", "GetConnectedPeerInfo", "GetCoinSupply"]

# Commands that change the node or the network instead of only reading from it.
CHANGES_THINGS = {
    "addpeer", "ban", "unban", "submitblock", "submittransaction", "resolvefinalityconflict", "shutdownrequest",
}


def changes_things(text: str) -> bool:
    return any(word.strip('{}":,').lower() in CHANGES_THINGS for word in text.replace("{", " ").split())


class CommandsPage(QWidget):
    def __init__(self, manager: node.NodeManager) -> None:
        super().__init__()
        self.manager = manager
        page = QVBoxLayout(self)
        page.setContentsMargins(40, 22, 40, 18)
        page.setSpacing(14)

        row = QHBoxLayout()
        self.command = QLineEdit()
        self.command.setPlaceholderText("A command, for example GetBlockDagInfo")
        self.command.setStyleSheet("font-family: Consolas, monospace;")
        self.command.returnPressed.connect(self.run)
        self.run_button = button("Run", "primary")
        self.run_button.clicked.connect(self.run)
        row.addWidget(self.command, 1)
        row.addWidget(self.run_button)
        page.addLayout(row)

        common = QHBoxLayout()
        common.addWidget(label("Common:", "muted"))
        for name in COMMON:
            quick = button(name, "small")
            quick.clicked.connect(lambda _=False, n=name: self._quick(n))
            common.addWidget(quick)
        common.addStretch()
        everything = button("All commands", "link")
        everything.clicked.connect(self._list)
        common.addWidget(everything)
        page.addLayout(common)

        self.output = QPlainTextEdit()
        self.output.setObjectName("output")
        self.output.setReadOnly(True)
        self.output.setPlaceholderText("The answer appears here.")
        page.addWidget(self.output, 1)

    def _quick(self, name: str) -> None:
        self.command.setText(name)
        self.run()

    def _tool(self) -> tuple:
        return self.manager.settings().htnctl_exe(), self.manager.rpc()

    def run(self) -> None:
        text = self.command.text().strip()
        if not text:
            return
        if self.manager.state not in (node.RUNNING, node.EXTERNAL):
            self.output.setPlainText("The node is not running. Start it to run commands.")
            return
        if changes_things(text):
            answer = ask(
                self.window(),
                "Run this command?",
                "This command changes the node or the network instead of only reading from it.",
                [("no", "Cancel", ""), ("yes", "Run command", "primary")],
            )
            if answer != "yes":
                return
        try:
            arguments = ["-j", text] if text.startswith("{") else shlex.split(text)
        except ValueError:
            self.output.setPlainText("The quotation marks in the command do not match.")
            return
        self._execute(arguments)

    def _list(self) -> None:
        self._execute(["--list-commands"])

    def _execute(self, arguments: list[str]) -> None:
        htnctl, server = self._tool()
        self.run_button.setEnabled(False)
        self.output.setPlainText("Running…")

        def finished(result) -> None:
            self.run_button.setEnabled(True)
            _code, text = result
            self.output.setPlainText(text or "The command returned no output.")

        def failed(error: Exception) -> None:
            self.run_button.setEnabled(True)
            self.output.setPlainText(str(error))

        run_in_background(lambda: ctl.run_text(htnctl, server, arguments), finished, failed)
