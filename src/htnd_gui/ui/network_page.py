"""The Network screen: figures about the Hoosat network as the node sees them."""

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from htnd_gui import ctl, node
from htnd_gui.background import run_in_background
from htnd_gui.ui import theme
from htnd_gui.ui.widgets import StatCard, card, label, number

REFRESH_MS = 10_000


class NetworkPage(QScrollArea):
    def __init__(self, manager: node.NodeManager) -> None:
        super().__init__()
        self.manager = manager
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self._busy = False
        body = QWidget()
        self.setWidget(body)
        page = QVBoxLayout(body)
        page.setContentsMargins(40, 22, 40, 18)
        page.setSpacing(14)

        self.empty = label("Start the node to see figures about the network.", "hint")
        page.addWidget(self.empty)

        self.content = QWidget()
        content = QVBoxLayout(self.content)
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(14)
        top = QHBoxLayout()
        top.setSpacing(12)
        self.hashrate = StatCard("Network hashrate")
        self.difficulty = StatCard("Difficulty")
        self.network = StatCard("Network")
        for item in (self.hashrate, self.difficulty, self.network):
            top.addWidget(item, 1)
        content.addLayout(top)
        supply = QHBoxLayout()
        supply.setSpacing(12)
        self.circulating = StatCard("Circulating supply")
        self.maximum = StatCard("Maximum supply")
        supply.addWidget(self.circulating, 1)
        supply.addWidget(self.maximum, 1)
        content.addLayout(supply)

        self.details = card()
        grid = QGridLayout(self.details)
        grid.setContentsMargins(18, 14, 18, 14)
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(10)
        self.rows: dict[str, object] = {}
        for index, name in enumerate(["DAA score", "Current tips", "Waiting transactions", "UTXO set verified", "UTXO index", "Pruning point"]):
            grid.addWidget(label(name, "muted"), index, 0)
            value = label("–")
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            if name == "Pruning point":
                value.setStyleSheet("font-family: Consolas, monospace; font-size: 12.5px;")
            grid.addWidget(value, index, 1)
            self.rows[name] = value
        grid.setColumnStretch(1, 1)
        content.addWidget(self.details)
        page.addWidget(self.content)
        page.addStretch()

        self.timer = QTimer(self)
        self.timer.setInterval(REFRESH_MS)
        self.timer.timeout.connect(self.refresh)
        manager.state_changed.connect(lambda _: self.refresh())
        self._show_content(False)

    def _show_content(self, shown: bool) -> None:
        self.content.setVisible(shown)
        self.empty.setVisible(not shown)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.timer.start()
        self.refresh()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self.timer.stop()

    def refresh(self) -> None:
        if not self.isVisible() or self._busy:
            return
        poll = self.manager.last_poll
        if self.manager.state not in (node.RUNNING, node.EXTERNAL) or not (poll and poll.ok):
            self._show_content(False)
            return
        htnctl, server = self.manager.settings().htnctl_exe(), self.manager.rpc()
        self._busy = True
        run_in_background(lambda: ctl.network_stats(htnctl, server), self._got, self._failed)

    def _failed(self, error: Exception) -> None:
        self._busy = False

    def _got(self, stats: ctl.NetworkStats) -> None:
        self._busy = False
        self._show_content(True)
        self.hashrate.set_content("Network hashrate", ctl.hashrate_text(stats.hashrate), "", False)
        self.difficulty.set_content("Difficulty", f"{stats.difficulty:,.0f}", "", False)
        self.network.set_content("Network", stats.network or "–", "", False)
        none = "Needs the UTXO index"
        self.circulating.set_content(
            "Circulating supply", f"{stats.circulating_htn:,.0f} HTN" if stats.circulating_htn is not None else "–", "" if stats.circulating_htn is not None else none, False
        )
        self.maximum.set_content("Maximum supply", f"{stats.max_htn:,.0f} HTN" if stats.max_htn is not None else "–", "" if stats.max_htn is not None else none, False)
        values = {
            "DAA score": number(stats.daa_score),
            "Current tips": number(stats.tips),
            "Waiting transactions": number(stats.mempool),
            "UTXO set verified": "Yes" if stats.utxo_verified else "Not yet",
            "UTXO index": "On" if stats.utxo_indexed else "Off",
            "Pruning point": stats.pruning_point or "–",
        }
        for name, text in values.items():
            self.rows[name].setText(text)
        self.rows["UTXO set verified"].setStyleSheet(f"color: {theme.OK};" if stats.utxo_verified else "")
