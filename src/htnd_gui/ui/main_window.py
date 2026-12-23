"""The window: title bar, tabs, the screens, the tray icon, and what closing the window does."""

import time
from collections.abc import Callable

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QGuiApplication
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QDialog,
    QHBoxLayout,
    QMenu,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from htnd_gui import download, node, nodeargs, sysstats, system, version
from htnd_gui.background import run_in_background
from htnd_gui.diskwatch import DataWatch, DriveWatch
from htnd_gui.settings import Settings
from htnd_gui.ui import theme
from htnd_gui.ui.about_page import AboutPage
from htnd_gui.ui.commands_page import CommandsPage
from htnd_gui.ui.dialogs import ask, ask_with_tick
from htnd_gui.ui.firstrun_page import FirstRunPage
from htnd_gui.ui.icon import make_icon
from htnd_gui.ui.launch_dialog import LaunchDialog
from htnd_gui.ui.log_page import LogPage
from htnd_gui.ui.network_page import NetworkPage
from htnd_gui.ui.notice_strip import NoticeStrip
from htnd_gui.ui.pc_panel import size_text
from htnd_gui.ui.peers_page import PeersPage
from htnd_gui.ui.settings_page import SettingsPage
from htnd_gui.ui.start_flow import StartFlow
from htnd_gui.ui.status_page import StatusPage
from htnd_gui.ui.ring import RingButton
from htnd_gui.ui.widgets import AccentButton, Meter, ResizeGrip, Switch, TabButton, TitleBar

TABS = ["Status", "Peers", "Network", "Commands", "Log", "Settings", "About"]
GRIP = 6
DISK_CHECK_EVERY_MS = 30 * 60 * 1000  # Adding up a big node's files costs some disk reads, and the size moves slowly.
DRIVE_CHECK_EVERY_MS = 60 * 1000  # The free space on the drive is one cheap call.
UPDATE_CHECK_EVERY_MS = 60 * 60 * 1000  # Asking GitHub for the latest htnd release.
MIN_WIDTH, MIN_HEIGHT = 990, 600
ICON_EVERY_FRAMES = 5  # The Cycle theme moves every 50 ms; the taskbar and tray icons are redrawn every fifth step.
READY_WITHIN_MS = 8_000  # Start node waits for the app to get ready, but never longer than this.
STATE_WORDS = {
    node.STOPPED: "Stopped",
    node.STARTING: "Starting",
    node.RUNNING: "Running",
    node.STOPPING: "Stopping",
    node.RESTARTING: "Restarting",
    node.FAILED: "Stopped unexpectedly",
    node.EXTERNAL: "Running (started outside HTND-gui)",
    node.COPYING: "Quick sync",
}
ACTIVE = (node.STARTING, node.RUNNING, node.RESTARTING, node.EXTERNAL)


class MainWindow(QWidget):
    def __init__(self, settings: Settings, manager: node.NodeManager, save: Callable[[], None], update_checks: bool = True) -> None:
        super().__init__()
        self.settings = settings
        self.manager = manager
        self.save = save
        self._quitting = False
        self.closing = False  # Exit was chosen and the window is waiting for something to stop.
        self._told_about_tray = False
        self._notice_opens_status = False
        self.ready = True  # False while the app gets ready after opening; see `_wait_to_get_ready`.
        self._getting_ready: set[str] = set()
        self.setWindowTitle("Hoosat Node GUI")
        self.setWindowIcon(make_icon())
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.resize(1060, 680)  # Wide enough for the longest log lines (they need about 1005 px); the minimum is below.
        self.setMinimumSize(MIN_WIDTH, MIN_HEIGHT)  # The Status screen has three columns.
        self._size_clock = QTimer(self)  # Keeps the size the user gave the window, a moment after they stop dragging.
        self._size_clock.setSingleShot(True)
        self._size_clock.setInterval(700)
        self._size_clock.timeout.connect(self._remember_size)
        self._restore_size()

        frame = QVBoxLayout(self)
        frame.setContentsMargins(0, 0, 0, 0)
        frame.setSpacing(0)
        self.title_bar = TitleBar("Hoosat Node GUI")
        self.title_bar.minimise.clicked.connect(self.showMinimized)
        self.title_bar.maximise.clicked.connect(self._toggle_maximised)
        self.title_bar.close_button.clicked.connect(self.close)
        frame.addWidget(self.title_bar)

        self.root = QStackedWidget()
        frame.addWidget(self.root, 1)

        # Screen 0: setting up. Screen 1: the app.
        self.first_run = FirstRunPage(settings, save)
        self.first_run.finished.connect(self._setup_finished)
        self.root.addWidget(self.first_run)

        main = QWidget()
        main_column = QVBoxLayout(main)
        main_column.setContentsMargins(0, 0, 0, 0)
        main_column.setSpacing(0)
        self.tab_bar = QWidget()
        self.tab_bar.setObjectName("tabBar")
        self.tab_bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        tabs = QHBoxLayout(self.tab_bar)
        tabs.setContentsMargins(0, 0, 0, 0)
        tabs.setSpacing(6)
        tabs.addStretch()
        self.pages = QStackedWidget()
        self.group = QButtonGroup(self)
        self.status = StatusPage(manager)
        self.settings_page = SettingsPage(settings, manager, save)
        widgets = [self.status, PeersPage(manager), NetworkPage(manager), CommandsPage(manager), LogPage(manager), self.settings_page, AboutPage(settings)]
        for index, (name, page) in enumerate(zip(TABS, widgets)):
            tab = TabButton(name)
            tab.setCheckable(True)
            tab.setCursor(Qt.CursorShape.PointingHandCursor)
            tab.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            tab.clicked.connect(lambda _=False, i=index: self.pages.setCurrentIndex(i))
            self.group.addButton(tab, index)
            tabs.addWidget(tab)
            self.pages.addWidget(page)
        tabs.addStretch()
        self.group.button(0).setChecked(True)
        main_column.addWidget(self.tab_bar)
        self.drive_strip = NoticeStrip("bad")
        self.data_strip = NoticeStrip("warn", "Change limit")
        main_column.addWidget(self.drive_strip)
        self.update_strip = NoticeStrip("info", "Open Settings", icon="↑")  # A newer htnd release is out.
        main_column.addWidget(self.data_strip)
        main_column.addWidget(self.update_strip)
        main_column.addWidget(self.pages, 1)
        self.root.addWidget(main)

        self.flow = StartFlow(self, settings, manager)
        self.status.start_requested.connect(self.flow.start)
        self.status.normal_sync_requested.connect(self.flow.normal_sync)
        self.status.quick_sync_requested.connect(self.flow.quick_sync)
        self.status.clean_sync_requested.connect(self.flow.clean_sync)
        self.status.cancel_copy_requested.connect(self.flow.cancel)
        self.status.stop_requested.connect(self.stop_node)
        self.status.open_settings.connect(lambda: self.show_tab(5))
        self.status.open_log_folder.connect(self.pages.widget(4).open_log_folder)
        self.status.download_requested.connect(self._download_again)
        self.status.launch_requested.connect(self._edit_launch)
        manager.stop_refused.connect(self._stop_refused)
        self.status.limits_changed.connect(self._limits_changed)
        self.settings_page.theme_changed.connect(self._apply_theme)
        self.update_strip.action_clicked.connect(lambda: self.show_tab(5))
        self.update_strip.dismissed.connect(self._dismiss_update)
        self.settings_page.release_found.connect(self._release_found)
        self.settings_page.htnd_changed.connect(self._refresh_update_strip)
        self.settings_page.htnd_changed.connect(lambda: self._got_ready("version"))
        self.status.first_stats.connect(lambda: self._got_ready("stats"))
        self.data_strip.action_clicked.connect(self._change_disk_limit)
        self.data_strip.dismissed.connect(lambda: self._dismiss(self._data_watch))
        self.drive_strip.dismissed.connect(lambda: self._dismiss(self._drive_watch))

        self._grips = [
            ResizeGrip(self, edges, cursor)
            for edges, cursor in [
                (Qt.Edge.LeftEdge, Qt.CursorShape.SizeHorCursor),
                (Qt.Edge.RightEdge, Qt.CursorShape.SizeHorCursor),
                (Qt.Edge.TopEdge, Qt.CursorShape.SizeVerCursor),
                (Qt.Edge.BottomEdge, Qt.CursorShape.SizeVerCursor),
                (Qt.Edge.TopEdge | Qt.Edge.LeftEdge, Qt.CursorShape.SizeFDiagCursor),
                (Qt.Edge.BottomEdge | Qt.Edge.RightEdge, Qt.CursorShape.SizeFDiagCursor),
                (Qt.Edge.TopEdge | Qt.Edge.RightEdge, Qt.CursorShape.SizeBDiagCursor),
                (Qt.Edge.BottomEdge | Qt.Edge.LeftEdge, Qt.CursorShape.SizeBDiagCursor),
            ]
        ]

        self._build_tray()
        # The disk warnings, which run even with the window hidden: the size of the node's data against the limit the
        # user set (a slow count, done rarely), and the free space on the drive (one cheap call).
        self._data_watch, self._drive_watch = DataWatch(), DriveWatch()
        self._data_size: int | None = None
        self._drive_free: tuple[str, int] | None = None
        self._disk_checking = self._drive_checking = False
        self._disk_clock = QTimer(self)
        self._disk_clock.setInterval(DISK_CHECK_EVERY_MS)
        self._disk_clock.timeout.connect(self._check_disk)
        self._disk_clock.start()
        self._drive_clock = QTimer(self)
        self._drive_clock.setInterval(DRIVE_CHECK_EVERY_MS)
        self._drive_clock.timeout.connect(self._check_drive)
        self._drive_clock.start()
        QTimer.singleShot(15_000, self._check_disk)
        QTimer.singleShot(5_000, self._check_drive)
        # Is a newer htnd release out? Asked of GitHub shortly after the app opens and then every hour, quietly: a failure
        # (such as no internet) is ignored and tried again at the next hour.
        self.latest_release: download.Release | None = None
        self._update_checking = False
        if update_checks:
            self._update_clock = QTimer(self)
            self._update_clock.setInterval(UPDATE_CHECK_EVERY_MS)
            self._update_clock.timeout.connect(self._check_update)
            self._update_clock.start()
            self._wait_to_get_ready()
            QTimer.singleShot(500 if self._getting_ready else 20_000, self._check_update)
        # The Cycle theme: about 20 frames a second for what the app paints itself, and a slower refresh of the style sheet.
        self._cycle_frame = 0
        self._cycle_clock = QTimer(self)
        self._cycle_clock.setInterval(50)
        self._cycle_clock.timeout.connect(self._cycle_tick)
        self._cycle_clock.start()
        manager.state_changed.connect(self._state_changed)
        self.root.setCurrentIndex(1 if self.setup_complete() else 0)
        if self.setup_complete():
            self.flow.tidy()

    # ---- setting up ----

    def setup_complete(self) -> bool:
        return self.settings.setup_done and self.settings.htnd_exe().is_file() and self.settings.htnctl_exe().is_file()

    def _setup_finished(self) -> None:
        self.settings_page.load()
        self.root.setCurrentIndex(1)
        if self.settings.start_on_launch:
            self.flow.start()

    def _apply_theme(self, key: str) -> None:
        """Switch the colours of the whole app at once."""
        theme.apply(key)
        application = QApplication.instance()
        application.setStyleSheet(theme.STYLE)
        icon = make_icon()
        application.setWindowIcon(icon)
        self.setWindowIcon(icon)
        self.tray.setIcon(icon)
        self.status.refresh()
        for widget in application.allWidgets():
            widget.update()

    def _cycle_tick(self) -> None:
        if not theme.CYCLING:
            return  # Nothing to do for a fixed theme.
        self._cycle_frame += 1
        theme.advance(time.monotonic())
        # The taskbar and tray icons follow the colour four times a second (about 3 ms each), also while the window is minimized
        # or hidden, which is when the icon is all there is to see.
        if self._cycle_frame % ICON_EVERY_FRAMES == 0:
            icon = make_icon()
            self.setWindowIcon(icon)
            self.tray.setIcon(icon)
        if not self.isVisible() or self.isMinimized():
            return  # Nobody can see the window itself.
        application = QApplication.instance()
        # The style sheet is not applied again here: it costs over 100 ms. What follows the accent is painted by the
        # app (the ring, bars, switches, tabs and accent buttons) or set on a label, which is cheap.
        if self._cycle_frame % 6 == 0:
            self.status.refresh()
        for widget in application.allWidgets():
            if isinstance(widget, (RingButton, Meter, Switch, TabButton, AccentButton)):
                widget.update()

    def _limits_changed(self, memory_gb: float, disk_gb: float) -> None:
        self.settings.memory_limit_gb = memory_gb
        if disk_gb != self.settings.disk_warn_gb:
            self._data_watch.alarm.reset()
            self.settings.disk_warn_gb = disk_gb
            self._refresh_notices()
            QTimer.singleShot(1000, self._check_disk)
        self.save()
        self.status.reload_limits()

    # ---- getting ready ----

    def _wait_to_get_ready(self) -> None:
        """After opening, Start node waits until the PC's figures, the installed htnd version and GitHub's answer about the
        latest release are in (or have failed), and never longer than READY_WITHIN_MS. Only when htnd is already set up."""
        if not self.setup_complete():
            return
        self.ready = False
        self._getting_ready = {"stats", "version", "update"}
        self.flow.waiting = True
        self.status.set_waiting(True)
        self.toggle_action.setEnabled(False)
        QTimer.singleShot(READY_WITHIN_MS, self._become_ready)

    def _got_ready(self, name: str) -> None:
        self._getting_ready.discard(name)
        if not self._getting_ready:
            self._become_ready()

    def _become_ready(self) -> None:
        if self.ready:
            return
        self.ready = True
        self._getting_ready.clear()
        self.status.set_waiting(False)
        self.toggle_action.setEnabled(self.manager.state != node.COPYING)
        self.flow.ready()  # Makes the start that was asked for meanwhile, such as "Start the node when HTND-gui opens".

    # ---- a newer htnd release ----

    def _check_update(self) -> None:
        if self._update_checking or self._quitting or not self.setup_complete():
            return
        self._update_checking = True
        run_in_background(download.latest_release, self._update_found, self._update_failed)

    def _update_found(self, release: download.Release) -> None:
        self._update_checking = False
        self.settings_page.note_release(release)
        self._release_found(release)
        self._got_ready("update")

    def _update_failed(self, _error: Exception) -> None:
        self._update_checking = False  # Quietly; it is tried again at the next hour.
        self._got_ready("update")

    def _release_found(self, release: download.Release) -> None:
        self.latest_release = release
        self._refresh_update_strip()

    def _refresh_update_strip(self) -> None:
        """Show the strip when GitHub's latest release is newer than the installed htnd and has not been dismissed."""
        release, installed = self.latest_release, self.settings.htnd_version
        show = bool(
            release and installed and self.setup_complete()
            and version.is_newer(release.tag, installed) and release.tag != self.settings.update_dismissed
        )
        if show:
            self.update_strip.set_text(f"htnd {release.tag} is available", f"You are using {installed}. Stop the node, then update in Settings.")
        self.update_strip.setVisible(show)

    def _dismiss_update(self) -> None:
        if self.latest_release:
            self.settings.update_dismissed = self.latest_release.tag  # Until a newer release comes out.
            self.save()
        self._refresh_update_strip()

    # ---- the disk warnings ----

    def _check_disk(self) -> None:
        """Measure the node's data folder on another thread, and warn if it is over the limit the user set."""
        limit = self.settings.disk_warn_gb
        if limit <= 0:
            self._data_watch.update(None, limit, time.monotonic())  # Only to forget the past when the limit is off.
            self._refresh_notices()
            return
        if self._disk_checking or not self.setup_complete():
            return
        folder = nodeargs.data_dir(self.settings)
        self._disk_checking = True

        def work() -> int | None:
            return sysstats.folder_size(folder, seconds=20.0) if folder.exists() else 0

        run_in_background(work, self._disk_measured, lambda _error: setattr(self, "_disk_checking", False))

    def _disk_measured(self, size: int | None) -> None:
        self._disk_checking = False
        limit = self.settings.disk_warn_gb
        if size is not None:
            self._data_size = size
        if size is not None and self._data_watch.update(size, limit, time.monotonic()):
            self._notify(
                "The node data is over your warning limit",
                f"The node data is {size_text(size)}, above the {limit:g} GB warning limit you set. "
                "The node keeps running, because htnd cannot limit its own size. To stop this warning, raise the limit on the Status screen.",
                critical=False,
            )
        self._refresh_notices()

    def _check_drive(self) -> None:
        """Look at the free space on the drive that holds the node's data."""
        if self._drive_checking or not self.setup_complete():
            return
        folder = nodeargs.data_dir(self.settings)
        self._drive_checking = True
        run_in_background(lambda: sysstats.drive_space(folder), self._drive_measured, lambda _error: setattr(self, "_drive_checking", False))

    def _drive_measured(self, result: tuple[str, int, int]) -> None:
        self._drive_checking = False
        label, free, total = result
        self._drive_free = (label, free)
        if self._drive_watch.update(free, total, time.monotonic()):
            self._notify(
                f"Drive {label} is almost full",
                f"Only {size_text(free)} is free. If the drive fills up, the node may stop and its data may be damaged. Free up space on this drive as soon as possible.",
                critical=True,
            )
        self._refresh_notices()

    def _refresh_notices(self) -> None:
        """Show or hide the two strips under the tabs."""
        if self._drive_free is not None:
            label, free = self._drive_free
            self.drive_strip.set_text(
                f"Drive {label} is almost full",
                f"Only {size_text(free)} is free. If the drive fills up, the node may stop and its data may be damaged. Free up space on this drive as soon as possible.",
            )
        if self._data_size is not None:
            self.data_strip.set_text(
                "The node data is over your warning limit",
                f"It is {size_text(self._data_size)}; the warning limit you set is {self.settings.disk_warn_gb:g} GB. "
                "The node keeps running, because htnd cannot limit its own size.",
            )
        self.drive_strip.setVisible(self._drive_watch.alarm.showing)
        self.data_strip.setVisible(self._data_watch.alarm.showing)

    def _dismiss(self, watch) -> None:
        watch.alarm.dismiss()
        self._refresh_notices()

    def _change_disk_limit(self) -> None:
        self.show_tab(0)
        self.status.focus_disk_limit()

    def _notify(self, title: str, text: str, critical: bool) -> None:
        """A notification from the tray (a Windows toast); a pop-up window where there is no notification area."""
        if QSystemTrayIcon.isSystemTrayAvailable() and self.tray.supportsMessages():
            self._notice_opens_status = True
            icon = QSystemTrayIcon.MessageIcon.Critical if critical else QSystemTrayIcon.MessageIcon.Warning
            self.tray.showMessage(title, text, icon, 15000)
        else:
            self.bring_forward()
            ask(self, title, text, [("ok", "OK", "primary")])

    def _stop_refused(self, refusal: node.Refusal) -> None:
        """A node the app did not start would not stop. Say why, and offer the only way left."""
        owner = refusal.owner
        if owner is None:
            if refusal.ending_failed:
                text = (
                    f"{refusal.reason.rstrip('.')}. Close the node where it was started, or {system.END_HINT}."
                )
                title = "The process could not be ended"
            else:
                text = (
                    f"HTND-gui did not start this node, and {refusal.reason}. It cannot be stopped from here. "
                    f"Close it where it was started, or {system.END_HINT}."
                )
                title = "This node could not be stopped"
            ask(self, title, text, [("ok", "OK", "primary")])
            return
        name = owner.name or "The program"
        answer = ask(
            self,
            "This node refused to stop",
            f"HTND-gui did not start this node, and {refusal.reason}. {name} (process ID {owner.pid}) is using port "
            f"{refusal.port}. You can end it now, but this is not a clean shutdown: the node will repair its database "
            "on its next start, which may take longer.",
            [("no", "Cancel", ""), ("end", "End process", "primary")],
        )
        if answer == "end":
            self.manager.end_external(owner, refusal.port)

    def _edit_launch(self) -> None:
        dialog = LaunchDialog(self, self.settings)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.settings.extra_args = dialog.text()
            self.save()
            self.settings_page.load()
            self.status.refresh()

    def _download_again(self) -> None:
        self.settings.setup_done = False
        self.root.setCurrentIndex(0)

    def show_tab(self, index: int) -> None:
        self.group.button(index).setChecked(True)
        self.pages.setCurrentIndex(index)

    # ---- the frame ----

    def _toggle_maximised(self) -> None:
        self.showNormal() if self.isMaximized() else self.showMaximized()

    def _restore_size(self) -> None:
        """Open at the size the user last gave the window, but never larger than this screen or smaller than the minimum."""
        width, height = self.settings.window_width, self.settings.window_height
        if width <= 0 or height <= 0:
            return
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            width, height = min(width, area.width()), min(height, area.height())
        self.resize(max(width, MIN_WIDTH), max(height, MIN_HEIGHT))

    def _remember_size(self) -> None:
        if self.isMaximized() or self.isMinimized() or self.isFullScreen():
            return  # Only the size the user chose, not a maximized one.
        width, height = self.width(), self.height()
        if (width, height) != (self.settings.window_width, self.settings.window_height):
            self.settings.window_width, self.settings.window_height = width, height
            self.save()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.isVisible() and event.oldSize().isValid():  # Not the first layout when the window opens.
            self._size_clock.start()
        w, h, g = self.width(), self.height(), GRIP
        c = 2 * g
        left, right, top, bottom, tl, br, tr, bl = self._grips
        left.setGeometry(0, c, g, h - 2 * c)
        right.setGeometry(w - g, c, g, h - 2 * c)
        top.setGeometry(c, 0, w - 2 * c, g)
        bottom.setGeometry(c, h - g, w - 2 * c, g)
        tl.setGeometry(0, 0, c, c)
        br.setGeometry(w - c, h - c, c, c)
        tr.setGeometry(w - c, 0, c, c)
        bl.setGeometry(0, h - c, c, c)
        for grip in self._grips:
            grip.raise_()
            grip.setVisible(not self.isMaximized())

    # ---- the tray ----

    def _build_tray(self) -> None:
        self.tray = QSystemTrayIcon(make_icon(), self)
        self.tray.setToolTip("HTND-gui")
        menu = QMenu()
        self.open_action = QAction("Open HTND-gui", menu)
        self.open_action.triggered.connect(self.bring_forward)
        self.toggle_action = QAction("Start node", menu)
        self.toggle_action.triggered.connect(self._tray_toggle)
        quit_action = QAction("Exit", menu)
        quit_action.triggered.connect(self.quit_app)
        menu.addAction(self.open_action)
        menu.addAction(self.toggle_action)
        menu.addSeparator()
        menu.addAction(quit_action)
        self._tray_menu = menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda reason: self.bring_forward() if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick) else None)
        self.tray.messageClicked.connect(self._notice_clicked)
        self.tray.show()

    def _notice_clicked(self) -> None:
        """Clicking the disk warning opens the Status screen, where the limit and the size are."""
        if self._notice_opens_status:
            self._notice_opens_status = False
            self.show_tab(0)
            self.bring_forward()

    def _tray_toggle(self) -> None:
        if self.manager.state in ACTIVE:
            self.stop_node()
        else:
            self.flow.start()

    def _state_changed(self, state: str) -> None:
        self.toggle_action.setText("Stop node" if state in ACTIVE else "Start node")
        self.toggle_action.setEnabled(state != node.COPYING and self.ready)
        self.tray.setToolTip(f"HTND-gui: {STATE_WORDS.get(state, state)}")
        if self.isVisible() and not self.isMinimized():
            return
        if state == node.RESTARTING:
            self.tray.showMessage("Node stopped unexpectedly", "HTND-gui will restart it shortly.", QSystemTrayIcon.MessageIcon.Warning, 6000)
        elif state == node.FAILED:
            self.tray.showMessage("Node stopped", "The node is not running. Open HTND-gui for details.", QSystemTrayIcon.MessageIcon.Critical, 8000)

    def bring_forward(self) -> None:
        self.showNormal() if self.isMinimized() else self.show()
        self.raise_()
        self.activateWindow()

    # ---- stopping and closing ----

    def stop_node(self) -> None:
        """Stop the node, after asking: anything that uses it loses its connection."""
        if self.manager.state == node.EXTERNAL:
            text = "This node was not started by HTND-gui. Anything that uses it, such as a wallet or a miner, will lose its connection."
        else:
            text = "Anything that uses the node, such as a wallet or a miner, will lose its connection."
        self.bring_forward() if not self.isVisible() else None  # From the tray menu the window may be hidden.
        answer = ask(self, "Stop the node?", text, [("no", "Cancel", ""), ("yes", "Stop node", "primary")])
        if answer == "yes":
            self.manager.stop()

    def closeEvent(self, event) -> None:
        if self._quitting:
            event.accept()
            return
        event.ignore()
        self.quit_app(from_close_button=True)

    def quit_app(self, from_close_button: bool = False) -> None:
        """Ask what to do with a running node, then act. Nothing to ask when no node is running."""
        state = self.manager.state
        if self.flow.running:
            self._quit_during_copy(from_close_button)
            return
        if state == node.STOPPING:
            self._quit_when_stopped()
            return
        if state not in ACTIVE:
            self._finish()
            return
        external = state == node.EXTERNAL
        preference = self.settings.close_action if from_close_button else "ask"
        if preference == "tray":
            self._to_tray()
            return
        if preference == "exit":
            self._exit_now(external)
            return
        if external:
            text = "The node was not started by HTND-gui, so it keeps running if you exit."
            choices = [("cancel", "Cancel", ""), ("exit", "Exit", "")]
        else:
            text = (
                "The node is running. Minimize to the tray to keep it running, or exit to stop it."
                if from_close_button
                else "The node is running. Exiting HTND-gui stops the node."
            )
            choices = [("cancel", "Cancel", ""), ("stop", "Exit and stop node", "")]
        if from_close_button:
            choices.append(("tray", "Minimize to tray", "primary"))
        else:
            choices[-1] = (choices[-1][0], choices[-1][1], "primary")
        answer, remember = ask_with_tick(self, "Close HTND-gui?", text, choices, "Remember my choice" if from_close_button else None)
        if remember and answer in ("tray", "stop", "exit"):  # Kept, and can be changed in Settings.
            self.settings.close_action = "tray" if answer == "tray" else "exit"
            self.save()
            self.settings_page.load()
        if answer == "tray":
            self._to_tray()
        elif answer in ("stop", "exit"):
            self._exit_now(external)

    def _exit_now(self, external: bool) -> None:
        """Exit. A node the app started is stopped first, and the window closes when it has stopped."""
        if external:
            self._finish()
        else:
            self.manager.stop()
            self._quit_when_stopped()

    def _quit_during_copy(self, from_close_button: bool) -> None:
        """Exiting cancels a Quick sync, so it is always asked, unless the X is set to minimize to the tray."""
        if self.closing:
            return
        if from_close_button and self.settings.close_action == "tray":
            self._to_tray("Quick sync continues.")
            return
        choices = [("cancel", "Cancel", ""), ("exit", "Exit", "" if from_close_button else "primary")]
        if from_close_button:
            choices.append(("tray", "Minimize to tray", "primary"))
        text = "Quick sync is running. Exiting cancels it, and what has been downloaded is discarded."
        answer = ask(self, "Close HTND-gui?", text, choices)
        if answer == "tray":
            self._to_tray("Quick sync continues.")
        elif answer == "exit":
            if not self.flow.running:  # It finished while the question was open.
                self.quit_app()
                return
            self.closing = True
            self.setEnabled(False)
            self.flow.ended.connect(self._finish)
            self.flow.stop_job()

    def _to_tray(self, still: str = "The node keeps running.") -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            self.showMinimized()  # Some Linux desktops have no tray: a hidden window could not be brought back.
            return
        self.hide()
        if not self._told_about_tray:
            self._told_about_tray = True
            self.tray.showMessage("HTND-gui is still running", f"{still} Use the tray icon to open the window or exit.", QSystemTrayIcon.MessageIcon.Information, 5000)

    def _quit_when_stopped(self) -> None:
        if self.manager.state in (node.STOPPED, node.FAILED):
            self._finish()
            return
        self.setEnabled(False)
        self.setWindowTitle("Hoosat Node GUI: stopping the node…")

        def check(state: str) -> None:
            if state in (node.STOPPED, node.FAILED):
                self._finish()

        self.manager.state_changed.connect(check)
        QTimer.singleShot(0, lambda: check(self.manager.state))

    def _finish(self) -> None:
        self._quitting = True
        self.tray.hide()
        self.close()
        QApplication.quit()
