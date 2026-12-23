"""The Status screen: the ring, a line about what is happening, and the numbers."""

import math
import time

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from htnd_gui import ctl, logparse, node, nodeargs, portowner, quicksync, sysstats
from htnd_gui.background import run_in_background
from htnd_gui.ui import theme
from htnd_gui.ui.pc_panel import PcPanel, size_text
from htnd_gui.ui.ring import ACCENT as ACCENT_RING
from htnd_gui.ui.ring import RingButton, RingView
from htnd_gui.ui.side_cards import NodeCard, SyncCard, blank
from htnd_gui.ui.start_menu import start_menu
from htnd_gui.ui.widgets import Pill, StatCard, StatusDot, button, card, clear, duration, label, number

NETWORK_NAMES = {"mainnet": "mainnet", "testnet": "testnet", "devnet": "devnet"}


def sync_ring(poll: ctl.PollData | None, progress: logparse.Progress) -> tuple[float | None, bool, str, str]:
    """What the ring shows while synchronising: (fraction, spinning, big text, small text).

    The percentage comes from htnd's log, so a node the app did not start has none. Then the share of
    headers whose block has been downloaded stands in for it.
    """
    if progress.step >= 0:
        if progress.percent is not None:
            return progress.percent / 100, False, f"{progress.percent}%", progress.label
        if progress.step <= 2:  # Preparing, the start of the headers, and the balances have no percentage of their own.
            return None, True, "", progress.label
    if poll and poll.ok and poll.peers == 0:  # Nothing can be downloading without a peer, whatever the counts say.
        return 0.0, False, "0%", "Waiting for peers"
    if poll and poll.ok and poll.headers > 0:
        percent = min(99, int(100 * poll.blocks / poll.headers))
        return percent / 100, False, f"{percent}%", "Downloading blocks"
    return None, True, "", "Connecting"


def sync_cards(poll: ctl.PollData, progress: logparse.Progress) -> list[tuple[str, str, str, bool]]:
    """The four cards while synchronising: (title, value, note, warn).

    On a first sync the node's own counts describe the old chain until the sync is committed, so while it is still
    downloading headers, the numbers come from the log instead.
    """
    peers = ("Peers", number(poll.peers), "Connected nodes", poll.peers == 0)
    if progress.staged and 0 <= progress.step < 3:
        if progress.headers is None:
            headers = ("Headers", "–", "Not started yet", False)
        else:
            if progress.step >= 2:
                note = "All downloaded"
            elif progress.headers_total:
                note = f"of about {number(progress.headers_total)}"
            else:
                note = "Downloaded so far"
            headers = ("Headers", number(progress.headers), note, False)
        return [peers, headers, ("Blocks", "–", "Starts after the headers", False), ("Chain position", "–", "DAA score, known after the headers", False)]
    return [
        peers,
        ("Headers", number(poll.headers), "Block headers received", False),
        ("Blocks", number(poll.blocks), "Downloaded and checked", False),
        ("Chain position", number(poll.daa_score), "Current DAA score", False),
    ]


MORE_STARTS = "Right-click for more start options"


def time_left(seconds: float) -> str:
    """Such as "42 s" or "3 min 12 s"."""
    whole = max(1, math.ceil(seconds))
    return f"{whole} s" if whole < 60 else f"{whole // 60} min {whole % 60:02d} s"


def copy_sub(status: node.CopyStatus) -> str:
    """The line under "Quick sync" in the header."""
    if status.cancelling:
        return "cancelling"
    if status.step == quicksync.DOWNLOADING and status.had_data:
        return "the old node data was removed; a recent copy is downloading"
    return {
        quicksync.CHECKING: "checking the server and the free space",
        quicksync.REMOVING: "removing the old node data",
        quicksync.DOWNLOADING: "a recent copy is downloading",
        quicksync.VERIFYING: "verifying the downloaded copy",
        quicksync.STARTING: "starting the node",
    }.get(status.step, "")


def copy_cards(status: node.CopyStatus) -> list[tuple[str, str, str, bool]]:
    downloading = status.step == quicksync.DOWNLOADING
    speed = status.speed if downloading else 0.0
    return [
        ("Downloaded", size_text(status.done) if status.done else "–", f"of {size_text(status.total)}", False),
        ("Speed", f"{speed / 1024**2:.0f} MB/s" if speed else "–", "Average over the last 10 seconds", False),
        ("Time left", time_left((status.total - status.done) / speed) if speed else "–", "To download and unpack", False),
        ("Quick sync age", quicksync.made_short(status.created), "From HOOSATWORLD", False),
    ]


def failure_text(failure: node.Failure) -> tuple[str, str, str]:
    """(header, card title, card body) for a failure."""
    if failure.kind == "quick_sync":
        return "Quick sync failed", failure.title, failure.detail
    if failure.kind == "port_in_use":
        return (
            "Node could not start",
            f"Port {failure.port} is already in use.",
            "Another program, possibly another node, is using the port that this node needs. Close that program "
            "and try again, or choose a different port in Launch parameters.",
        )
    if failure.kind == "missing_htnd":
        return "Node could not start", failure.title, failure.detail
    if failure.kind == "data_folder":
        return "Node could not start", failure.title, failure.detail.rstrip(".") + ". Choose another folder in Settings."
    if failure.kind == "start_failed":
        return "Node could not start", failure.title, "It closed immediately after starting. The last lines of its log are shown below."
    if failure.gave_up:
        return (
            "Node stopped unexpectedly",
            f"The node stopped again after {failure.tries} automatic restarts.",
            "HTND-gui has stopped restarting it. The last lines of its log are shown below.",
        )
    return (
        "Node stopped unexpectedly",
        failure.title,
        f"It stopped after running for {duration(failure.uptime_s)}. The last lines of its log are shown below.",
    )


class StatusPage(QScrollArea):
    open_settings = Signal()
    open_log_folder = Signal()
    start_requested = Signal()
    stop_requested = Signal()
    download_requested = Signal()
    launch_requested = Signal()
    normal_sync_requested = Signal()
    quick_sync_requested = Signal()
    clean_sync_requested = Signal()
    first_stats = Signal()  # The first reading of the PC's figures has arrived.
    cancel_copy_requested = Signal()
    limits_changed = Signal(float, float)  # Memory limit and disk warning, in GB.

    def __init__(self, manager: node.NodeManager) -> None:
        super().__init__()
        self.manager = manager
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self._countdown = (0, 0, 0)
        self._count_total = 1
        self.sampler = sysstats.Sampler()
        self.waiting = False  # The app is still getting ready (main_window): the ring cannot start the node yet.
        self.pc_stats: sysstats.PcStats | None = None
        self._sampling = False
        self._external_pid: tuple[int | None, float] | None = None

        body = QWidget()
        self.setWidget(body)
        page = QVBoxLayout(body)
        page.setContentsMargins(40, 12, 40, 10)
        page.setSpacing(8)

        # Header: what state the node is in, and the wallet pill.
        top = QHBoxLayout()
        text = QVBoxLayout()
        text.setSpacing(4)
        title_row = QHBoxLayout()
        title_row.setSpacing(9)
        self.dot = StatusDot()
        self.title = label("", "h")
        self.title.setStyleSheet("font-size: 14px; font-weight: 600;")
        title_row.addWidget(self.dot)
        title_row.addWidget(self.title)
        title_row.addStretch()
        self.sub = label("", "muted")
        text.addLayout(title_row)
        text.addWidget(self.sub)
        self.pill = Pill("Wallet RPC")
        top.addLayout(text)
        top.addStretch()
        top.addWidget(self.pill, 0, Qt.AlignmentFlag.AlignTop)
        page.addLayout(top)

        # A notice that something is not right, but the node keeps going.
        self.banner = QFrame()
        self.banner.setObjectName("banner")
        banner_row = QHBoxLayout(self.banner)
        banner_row.setContentsMargins(14, 11, 14, 11)
        self.banner_text = label("", wrap=True)
        banner_row.addWidget(self.banner_text)
        page.addWidget(self.banner)

        # Three columns: what the node is doing on the left, the ring in the middle, the PC on the right.
        self.ring = RingButton()
        self.ring.clicked.connect(self._ring_clicked)
        self.ring.menu_requested.connect(self._ring_menu)
        self.sync_card = SyncCard()
        self.copy_card = SyncCard("QUICK SYNC", quicksync.STEPS)
        self.node_card = NodeCard()
        self.left_blank = blank()
        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        for widget in (self.sync_card, self.copy_card, self.node_card, self.left_blank):
            left.addWidget(widget)
        self.pc = PcPanel()
        self.pc.limits_changed.connect(self.limits_changed.emit)
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.addLayout(left, 0, 0, Qt.AlignmentFlag.AlignVCenter)
        grid.addWidget(self.ring, 0, 1, Qt.AlignmentFlag.AlignCenter)
        grid.addWidget(self.pc, 0, 2, Qt.AlignmentFlag.AlignVCenter)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(2, 1)
        # Equal room on both sides, even when the PC panel is hidden, so the ring stays in the middle of the window.
        grid.setColumnMinimumWidth(0, 300)
        grid.setColumnMinimumWidth(2, 300)
        page.addLayout(grid)
        self.actions = QWidget()
        actions = QHBoxLayout(self.actions)
        actions.setContentsMargins(0, 0, 0, 0)
        actions.addStretch()
        self.cancel_button = button("Cancel")
        self.cancel_button.clicked.connect(manager.cancel_restart)
        self.now_button = button("Restart now", "accentOutline")
        self.now_button.clicked.connect(manager.restart_now)
        actions.addWidget(self.cancel_button)
        actions.addWidget(self.now_button)
        actions.addStretch()
        page.addWidget(self.actions)
        self.hint = label("", "hint", wrap=True)
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        page.addWidget(self.hint)
        self.launch_row = QWidget()
        launch_layout = QHBoxLayout(self.launch_row)
        launch_layout.setContentsMargins(0, 0, 0, 0)
        self.launch_link = button("Launch parameters", "link")
        self.launch_link.clicked.connect(self.launch_requested.emit)
        launch_layout.addStretch()
        launch_layout.addWidget(self.launch_link)
        launch_layout.addStretch()
        page.addWidget(self.launch_row)
        self.cancel_row = QWidget()
        cancel_layout = QHBoxLayout(self.cancel_row)
        cancel_layout.setContentsMargins(0, 0, 0, 0)
        cancel_link = button("Cancel", "link")
        cancel_link.clicked.connect(self.cancel_copy_requested.emit)
        cancel_layout.addStretch()
        cancel_layout.addWidget(cancel_link)
        cancel_layout.addStretch()
        page.addWidget(self.cancel_row)

        # The card that explains a failure.
        self.error = card()
        self.error.setFixedWidth(620)
        error_column = QVBoxLayout(self.error)
        error_column.setContentsMargins(22, 16, 22, 14)
        error_column.setSpacing(6)
        self.error_title = label("", "h")
        self.error_body = label("", "muted", wrap=True)
        self.error_log_frame = QFrame()
        self.error_log_frame.setObjectName("console")
        log_row = QVBoxLayout(self.error_log_frame)
        log_row.setContentsMargins(14, 10, 14, 10)
        self.error_log = label("")
        self.error_log.setStyleSheet(f"font-family: Consolas, monospace; font-size: 12px; color: {theme.DIM};")
        self.error_log.setWordWrap(False)
        self.error_log.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        log_row.addWidget(self.error_log)
        self.error_buttons = QHBoxLayout()
        self.error_buttons.addStretch()
        error_column.addWidget(self.error_title)
        error_column.addWidget(self.error_body)
        error_column.addSpacing(6)
        error_column.addWidget(self.error_log_frame)
        error_column.addSpacing(6)
        error_column.addLayout(self.error_buttons)
        error_row = QHBoxLayout()
        error_row.addStretch()
        error_row.addWidget(self.error)
        error_row.addStretch()
        page.addLayout(error_row)

        # The numbers.
        self.stats = QWidget()
        stats_row = QHBoxLayout(self.stats)
        stats_row.setContentsMargins(0, 0, 0, 0)
        stats_row.setSpacing(12)
        self.cards = [StatCard("") for _ in range(4)]
        for item in self.cards:
            stats_row.addWidget(item, 1)
        page.addWidget(self.stats)
        self.note = label("", "hint")
        self.note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        page.addWidget(self.note)
        page.addStretch()

        manager.state_changed.connect(lambda _: self.refresh())
        manager.polled.connect(lambda _: self.refresh())
        manager.progress.connect(lambda _: self.refresh())
        manager.failed.connect(lambda _: self.refresh())
        manager.countdown.connect(self._counted)
        manager.copy_changed.connect(self.refresh)
        self.clock = QTimer(self)
        self.clock.setInterval(1000)
        self.clock.timeout.connect(self.refresh)
        self.clock.start()
        self.sampler_clock = QTimer(self)
        self.sampler_clock.setInterval(2000)
        self.sampler_clock.timeout.connect(self._sample)
        self.sampler_clock.start()
        self.pc.show_limits(manager.settings())
        self.refresh()
        self._sample()

    # ---- input ----

    def _ring_menu(self, position) -> None:
        if self.waiting or self.manager.state not in (node.STOPPED, node.FAILED):
            return
        unavailable = "" if self.manager.settings().network == quicksync.NETWORK else "Only available on mainnet"
        menu = start_menu(
            self,
            self.normal_sync_requested.emit,
            self.quick_sync_requested.emit,
            self.clean_sync_requested.emit,
            unavailable,
        )
        menu.exec(position)
        menu.deleteLater()

    def _ring_clicked(self) -> None:
        state = self.manager.state
        if state == node.STOPPED:
            self.start_requested.emit()
        elif state == node.FAILED:
            if self.manager.last_failure and self.manager.last_failure.kind == "quick_sync":
                self.quick_sync_requested.emit()
            elif self.manager.last_failure and self.manager.last_failure.kind == "missing_htnd":
                self.download_requested.emit()
            else:
                self.start_requested.emit()
        elif state == node.RESTARTING:
            self.manager.restart_now()
        elif state in (node.STARTING, node.RUNNING, node.EXTERNAL):
            self.stop_requested.emit()

    def _counted(self, left: int, attempt: int, limit: int) -> None:
        if attempt != self._countdown[1] or left > self._countdown[0]:
            self._count_total = max(1, left)
        self._countdown = (left, attempt, limit)
        self.refresh()

    # ---- what is shown ----

    def _header(self, colour: str, title: str, sub: str) -> None:
        self.dot.set_colour(colour)
        self.title.setText(title)
        self.title.setStyleSheet(f"font-size: 14px; font-weight: 600; color: {colour};")
        self.sub.setText(sub)

    def _version_text(self) -> str:
        poll = self.manager.last_poll
        settings = self.manager.settings()
        version = poll.server_version.split("-")[0] if poll and poll.ok and poll.server_version else settings.htnd_version.lstrip("v")
        return f"htnd v{version}" if version else "htnd"

    def _where(self) -> str:
        return f"{NETWORK_NAMES.get(self.manager.settings().network, 'mainnet')} · {self._version_text()}"

    def _show_only(self, *, banner=False, left="", actions=False, hint=False, error=False, stats=False, note=False, pill=False, launch=False, cancel=False) -> None:
        self.banner.setVisible(banner)
        self.sync_card.setVisible(left == "sync")
        self.copy_card.setVisible(left == "copy")
        self.node_card.setVisible(left == "node")
        self.cancel_row.setVisible(cancel)
        self.left_blank.setVisible(not left)
        self.actions.setVisible(actions)
        self.hint.setVisible(hint)
        self.error.setVisible(error)
        self.stats.setVisible(stats)
        self.note.setVisible(note)
        self.pill.setVisible(pill)
        self.launch_row.setVisible(launch)
        if launch:
            count = nodeargs.option_count(self.manager.settings())
            self.launch_link.setText("Launch parameters" + (f" · {count} set" if count else ""))

    def refresh(self) -> None:
        manager = self.manager
        state = manager.state
        self._fill_node_card()
        self._show_pc()
        if state == node.STOPPED:
            self._stopped()
        elif state == node.STARTING:
            self._header(theme.ACCENT, "Starting", self._where())
            self.ring.set_view(RingView(ACCENT_RING, spin=True, sub="Starting", hover="halt", hover_icon="stop", hover_label="Stop node"))
            self._show_only()
        elif state == node.STOPPING:
            self._header(theme.WARN, "Stopping", self._where())
            self.ring.set_view(RingView(theme.WARN, spin=True, sub="Stopping"))
            self._show_only()
        elif state == node.RESTARTING:
            self._restarting()
        elif state == node.FAILED:
            self._failed()
        elif state == node.COPYING:
            self._copying()
        else:
            self._running()

    def set_waiting(self, waiting: bool) -> None:
        self.waiting = waiting
        self.refresh()

    def _stopped(self) -> None:
        if self.waiting:
            self._header(theme.ACCENT, "Getting ready", self._where())
            self.ring.set_view(RingView(ACCENT_RING, spin=True, sub="Getting ready"))
            self._show_only()
            return
        self._header(theme.DIM, "Node stopped", self._where())
        self.ring.set_view(
            RingView(ACCENT_RING, icon="play", icon_colour=ACCENT_RING, label="Start node", hover="go", hover_icon="play", hover_label="Start node", tip=MORE_STARTS)
        )
        self._show_only(launch=True)

    def _copying(self) -> None:
        status = self.manager.copy
        network = NETWORK_NAMES.get(self.manager.settings().network, "mainnet").capitalize()
        if status is None or status.step is None:  # Only looking whether there is anything to ask.
            self._header(theme.ACCENT, "Checking", f"{network} · checking the node data")
            self.ring.set_view(RingView(ACCENT_RING, spin=True, sub="Checking"))
            self._show_only()
            return
        self._header(theme.ACCENT, "Quick sync", f"{network} · {copy_sub(status)}")
        percent = min(100, int(100 * status.done / status.total)) if status.total else 0
        if status.step == quicksync.DOWNLOADING and not status.cancelling:
            self.ring.set_view(RingView(ACCENT_RING, fraction=percent / 100, big=f"{percent}%", sub="Downloading"))
        else:
            self.ring.set_view(RingView(ACCENT_RING, spin=True, sub="Cancelling" if status.cancelling else quicksync.STEPS[status.step]))
        self.copy_card.show_step(status.step, percent if status.step == quicksync.DOWNLOADING else None)
        self._cards(copy_cards(status))
        self._show_only(left="copy", stats=True, cancel=status.step < quicksync.STARTING and not status.cancelling)

    def _restarting(self) -> None:
        failure = self.manager.last_failure
        left, attempt, limit = self._countdown
        at = f" at {failure.at}" if failure and failure.at else ""
        self._header(theme.WARN, "Restarting", f"The node stopped unexpectedly{at}. Restart attempt {attempt} of {limit}.")
        self.ring.set_view(
            RingView(
                theme.WARN,
                fraction=left / self._count_total,
                big=str(left),
                sub=f"Restarting in {left} s",
                hover="go",
                hover_icon="play",
                hover_label="Restart now",
            )
        )
        self.hint.setText("Automatic restart can be turned off in Settings.")
        self._show_only(actions=True, hint=True)

    def _failed(self) -> None:
        failure = self.manager.last_failure
        if failure is None:
            self._stopped()
            return
        header, title, body = failure_text(failure)
        self._header(theme.BAD, header, self._where())
        if failure.kind == "missing_htnd":
            action = "Download htnd"
        else:
            action = "Try again"
        self.ring.set_view(
            RingView(theme.BAD, icon="retry", icon_colour=theme.BAD, label=action, hover="go", hover_icon="retry", hover_label=action, tip=MORE_STARTS)
        )
        self.error_title.setText(title)
        self.error_body.setText(body)
        self.error_log_frame.setVisible(bool(failure.lines))
        self.error_log.setText("\n".join(shorten(line) for line in failure.lines))
        clear_buttons(self.error_buttons)
        self.error_buttons.addStretch()
        if failure.kind in ("start_failed", "crashed"):
            copy = button("Copy details")
            copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(failure_report(failure, self._version_text())))
            self.error_buttons.addWidget(copy)
        if failure.kind == "quick_sync":
            normal = button("Normal sync")
            normal.clicked.connect(self.normal_sync_requested.emit)
            again = button("Quick sync", "primary")
            again.clicked.connect(self.quick_sync_requested.emit)
            self.error_buttons.addWidget(normal)
            self.error_buttons.addWidget(again)
        if failure.kind not in ("missing_htnd", "quick_sync"):
            open_log = button("Open log folder")
            open_log.clicked.connect(self.open_log_folder.emit)
            self.error_buttons.addWidget(open_log)
        if failure.kind == "port_in_use":
            launch = button("Launch parameters")
            launch.clicked.connect(self.launch_requested.emit)
            self.error_buttons.addWidget(launch)
        elif failure.kind == "data_folder":
            settings = button("Open Settings")
            settings.clicked.connect(self.open_settings.emit)
            self.error_buttons.addWidget(settings)
        self._show_only(error=True, launch=failure.kind != "quick_sync")

    def _running(self) -> None:
        manager = self.manager
        poll = manager.last_poll
        external = manager.state == node.EXTERNAL
        synced = bool(poll and poll.ok and poll.is_synced)
        waiting = poll is None or not poll.ok

        uptime = ""
        if manager.started_wall and not external:
            uptime = f" · running for {duration(time.time() - manager.started_wall)}"
        elif external:
            uptime = " · started outside HTND-gui"

        if waiting and poll is None:
            self._header(theme.ACCENT, "Starting", self._where() + uptime)
            self.ring.set_view(RingView(ACCENT_RING, spin=True, sub="Connecting", hover="halt", hover_icon="stop", hover_label="Stop node"))
            self._show_only()
            return

        stop = dict(hover="halt", hover_icon="stop", hover_label="Stop node")
        if not poll.ok:
            self._header(theme.WARN, "Not responding", self._where() + uptime)
            self.ring.set_view(RingView(theme.WARN, spin=True, sub="Not responding", **stop))
            self.hint.setText("The node is running but is not responding. It may be busy; HTND-gui keeps checking.")
            self._show_only(hint=True)
            return

        if synced:
            self._header(theme.OK, "Synced", self._where() + uptime)
            self.ring.set_view(RingView(theme.OK, icon="check", icon_colour=theme.OK, **stop))
            if poll.is_utxo_indexed:
                self.pill.set_kind("ok", "Wallets can connect to this node.")
                self.hint.setText("")
                self._show_only(stats=True, pill=True, left="node")
            else:
                self.pill.set_kind("bad", "The UTXO index is off, so wallets cannot use this node.")
                self.hint.setText("Wallets cannot connect to this node, which was started without the UTXO index. Start it with --utxoindex.")
                self._show_only(stats=True, pill=True, hint=True, left="node")
            self._cards(
                [
                    ("Peers", number(poll.peers), "Connected nodes", poll.peers == 0),
                    ("Blocks", number(poll.blocks), "Downloaded and checked", False),
                    ("Chain position", number(poll.daa_score), "Current DAA score", False),
                    ("Waiting transactions", number(poll.mempool), "Not yet in a block", False),
                ]
            )
            return

        fraction, spin, big, sub = sync_ring(poll, manager.progress_now)
        self._header(theme.ACCENT, "Syncing", self._where() + uptime)
        self.ring.set_view(RingView(ACCENT_RING, fraction=fraction, spin=spin, big=big, sub=sub, **stop))
        self.pill.set_kind("wait", "Wallets can connect once the node is synced.")
        self._cards(sync_cards(poll, manager.progress_now))
        steps = manager.progress_now.step
        show_steps = steps >= 0 and not external
        if show_steps:
            self.sync_card.show_step(steps, manager.progress_now.percent)
        long_running = manager.started_wall and time.time() - manager.started_wall > 60
        no_peers = poll.peers == 0 and bool(long_running)
        if no_peers:
            self.banner_text.setText(
                f'<b style="color:{theme.FG}">No peers connected.</b> '
                f'<span style="color:{theme.DIM}">Check your internet connection and firewall. The node keeps trying.</span>'
            )
        self.note.setText("The node is not ready for use until it has finished syncing.")
        self._show_only(banner=no_peers, left="sync" if show_steps else "node", stats=True, note=True, pill=True)

    # ---- this PC ----

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._sample()  # The first reading as soon as the screen is up, not at the next tick.

    def _sample(self) -> None:
        """Read the PC's figures on another thread, every two seconds, while this screen is showing."""
        if self._sampling or not self.isVisible():
            return
        manager = self.manager
        settings = manager.settings()
        pid, external = manager.node_pid(), manager.state == node.EXTERNAL
        data_dir, port, cached = nodeargs.data_dir(settings), int(manager.rpc().rpartition(":")[2]), self._external_pid
        self._sampling = True

        def work():
            found = pid
            looked = cached
            if found is None and external:  # A node the app did not start: find it through its RPC port.
                now = time.monotonic()
                if looked is None or now - looked[1] > sysstats.PID_LOOKUP_EVERY:
                    owner = portowner.find_listener(port)
                    looked = (owner.pid if owner else None, now)
                found = looked[0]
            return self.sampler.sample(found, data_dir), looked

        run_in_background(work, self._sampled, lambda _error: setattr(self, "_sampling", False))

    def _sampled(self, result) -> None:
        self._sampling = False
        self.pc_stats, self._external_pid = result
        self._show_pc()
        self._fill_node_card()
        self.first_stats.emit()

    def _show_pc(self) -> None:
        manager = self.manager
        active = manager.state in (node.STARTING, node.RUNNING, node.EXTERNAL, node.STOPPING, node.RESTARTING)  # The memory limit is locked then.
        self.pc.update_stats(self.pc_stats, manager.settings(), manager.memory_limit_mb, active)

    def focus_disk_limit(self) -> None:
        """Put the cursor in the "Warn above" box."""
        self.ensureWidgetVisible(self.pc.disk_field)
        self.pc.disk_field.setFocus()
        self.pc.disk_field.selectAll()

    def reload_limits(self) -> None:
        """After the limits were changed: show them, and check them against the latest figures."""
        self.pc.show_limits(self.manager.settings())
        self._show_pc()
        self._fill_node_card()

    def _fill_node_card(self) -> None:
        manager = self.manager
        settings = manager.settings()
        external = manager.state == node.EXTERNAL
        if manager.started_wall and not external:
            running = duration(time.time() - manager.started_wall)
        else:
            running = "Started outside HTND-gui" if external else "–"
        if settings.memory_limit_gb > 0:
            limit = f"{settings.memory_limit_gb:g} GB"
        elif manager.memory_limit_mb:
            limit = f"Auto ({manager.memory_limit_mb / 1024:.0f} GB)"
        else:
            limit = "Auto"
        data = size_text(self.pc_stats.data_bytes) if self.pc_stats and self.pc_stats.data_bytes is not None else "–"
        rpc = manager.rpc() + (" (open to other computers)" if nodeargs.rpc_is_exposed(settings) else "")
        self.node_card.show_values({"Running for": running, "Data on disk": data, "Memory limit": limit, "RPC address": rpc})

    def _cards(self, items: list[tuple[str, str, str, bool]]) -> None:
        for widget, (title, value, note, warn) in zip(self.cards, items):
            widget.set_content(title, value, note, warn)


def shorten(line: str, limit: int = 74) -> str:
    """One line of log for the card. The full text is what "Copy details" copies."""
    return line if len(line) <= limit else line[: limit - 1] + "…"


def clear_buttons(layout: QHBoxLayout) -> None:
    clear(layout)


def failure_report(failure: node.Failure, version: str) -> str:
    """What "Copy details" puts on the clipboard, for someone asking for help."""
    lines = [f"HTND-gui: {failure.title}", f"{version}", f"Exit code: {failure.exit_code}", f"Ran for: {duration(failure.uptime_s)}", ""]
    return "\n".join(lines + failure.lines)
