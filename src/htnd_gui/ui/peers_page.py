"""The Peers screen: who the node is connected to, adding a peer, banning and unbanning."""

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLineEdit, QScrollArea, QVBoxLayout, QWidget

from htnd_gui import ctl, nodeargs, node
from htnd_gui.background import run_in_background
from htnd_gui.ui import theme
from htnd_gui.ui.widgets import button, button_cell, card, duration, fit_height, label, make_table, table_text

REFRESH_MS = 5000


class PeersPage(QScrollArea):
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

        add_row = QHBoxLayout()
        self.address = QLineEdit()
        self.address.setPlaceholderText("Peer address, for example 203.0.113.5:42421")
        self.address.returnPressed.connect(self._add)
        self.add_button = button("Add peer")
        self.add_button.clicked.connect(self._add)
        add_row.addWidget(self.address, 1)
        add_row.addWidget(self.add_button)
        page.addLayout(add_row)
        self.message = label("", "hint", wrap=True)
        self.message.hide()
        page.addWidget(self.message)

        self.connected_card = card()
        connected = QVBoxLayout(self.connected_card)
        connected.setContentsMargins(18, 16, 18, 12)
        self.connected_title = label("Connected peers", "h")
        self.connected_table = make_table(["Address", "Direction", "Version", "Ping", "Connected", ""])
        self.connected_empty = label("", "hint")
        connected.addWidget(self.connected_title)
        connected.addSpacing(8)
        connected.addWidget(self.connected_table)
        connected.addWidget(self.connected_empty)
        page.addWidget(self.connected_card)

        self.banned_card = card()
        banned = QVBoxLayout(self.banned_card)
        banned.setContentsMargins(18, 16, 18, 12)
        self.banned_title = label("Banned", "h")
        self.banned_table = make_table(["Address", ""])
        self.banned_empty = label("", "hint")
        banned.addWidget(self.banned_title)
        banned.addSpacing(8)
        banned.addWidget(self.banned_table)
        banned.addWidget(self.banned_empty)
        page.addWidget(self.banned_card)
        page.addStretch()

        self.timer = QTimer(self)
        self.timer.setInterval(REFRESH_MS)
        self.timer.timeout.connect(self.refresh)
        manager.state_changed.connect(lambda _: self.refresh())

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.timer.start()
        self.refresh()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self.timer.stop()

    # ---- fetching ----

    def _active(self) -> bool:
        poll = self.manager.last_poll
        return self.manager.state in (node.RUNNING, node.EXTERNAL) and bool(poll and poll.ok)

    def refresh(self) -> None:
        if not self.isVisible() or self._busy:
            return
        if not self._active():
            self._fill([], [])
            self.connected_empty.setText("Start the node to see its peers.")
            self.add_button.setEnabled(False)
            return
        self.add_button.setEnabled(True)
        settings = self.manager.settings()
        htnctl, server = settings.htnctl_exe(), self.manager.rpc()
        self._busy = True
        run_in_background(
            lambda: (ctl.peer_list(htnctl, server), ctl.banned_list(htnctl, server)),
            self._got,
            self._failed,
        )

    def _got(self, result) -> None:
        self._busy = False
        self._fill(*result)

    def _say(self, text: str, error: bool = False) -> None:
        self.message.setStyleSheet(f"color: {theme.BAD};" if error else "")
        self.message.setText(text)
        self.message.setVisible(bool(text))

    def _failed(self, error: Exception) -> None:
        self._busy = False
        self._say(str(error), error=True)

    def _fill(self, peers: list[ctl.Peer], banned: list[str]) -> None:
        self.connected_title.setText(f"Connected peers ({len(peers)})")
        self.connected_table.setRowCount(len(peers))
        for row, peer in enumerate(peers):
            table_text(self.connected_table, row, 0, peer.address)
            table_text(self.connected_table, row, 1, "Outbound" if peer.outbound else "Inbound")
            table_text(self.connected_table, row, 2, peer.version.split("/")[1] if peer.version.count("/") >= 2 else peer.version)
            table_text(self.connected_table, row, 3, f"{peer.ping_ms} ms")
            table_text(self.connected_table, row, 4, duration(peer.connected_s))
            ban = button("Ban", "small")
            ban.clicked.connect(lambda _=False, a=peer.address: self._ban(a))
            button_cell(self.connected_table, row, 5, ban)
        fit_height(self.connected_table)
        self.connected_table.setVisible(bool(peers))
        self.connected_empty.setVisible(not peers)
        if not peers:
            self.connected_empty.setText("No peers are connected." if self._active() else self.connected_empty.text())

        self.banned_title.setText(f"Banned ({len(banned)})")
        self.banned_table.setRowCount(len(banned))
        for row, address in enumerate(banned):
            table_text(self.banned_table, row, 0, address)
            unban = button("Unban", "small")
            unban.clicked.connect(lambda _=False, a=address: self._unban(a))
            button_cell(self.banned_table, row, 1, unban)
        fit_height(self.banned_table)
        self.banned_table.setVisible(bool(banned))
        self.banned_empty.setVisible(not banned)
        self.banned_empty.setText("No addresses are banned.")

    # ---- actions ----

    def _run(self, command: str, argument: str, done: str) -> None:
        settings = self.manager.settings()
        htnctl, server = settings.htnctl_exe(), self.manager.rpc()
        self._say("")

        def finished(_) -> None:
            self._say(done)
            self.refresh()

        def failed(error: Exception) -> None:
            self._say(f"{command} failed: {error}", error=True)

        run_in_background(lambda: ctl.call(htnctl, server, command, *argument.split()), finished, failed)

    def _add(self) -> None:
        text = self.address.text().strip()
        if not text:
            return
        if ":" not in text:
            text = f"{text}:{nodeargs.network(self.manager.settings()).p2p_port}"
        self.address.clear()
        self._run("AddPeer", f"{text} false", f"Asked the node to connect to {text}.")

    def _ban(self, address: str) -> None:
        ip = ctl.ip_of(address)
        self._run("Ban", ip, f"Banned {ip}.")

    def _unban(self, address: str) -> None:
        self._run("Unban", address, f"Unbanned {address}.")
