"""The Settings screen."""

import tempfile
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QConicalGradient, QPainter, QPen
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from htnd_gui import download, node, nodeargs, paths, version
from htnd_gui.background import run_in_background
from htnd_gui.download_job import DownloadJob
from htnd_gui.settings import Settings
from htnd_gui.ui import theme
from htnd_gui.ui.dialogs import ask
from htnd_gui.ui.widgets import Switch, button, card, label

NETWORK_CHOICES = [("Mainnet", "mainnet"), ("Testnet", "testnet")]


def folder_problem(folder: Path) -> str:
    """Why htnd could not keep its data in this folder, or an empty string if it can."""
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=folder, prefix=".write-test-", delete=True):
            pass
    except OSError as error:
        return f"This folder cannot be written to ({error.strerror}). Choose another."
    return ""


class Swatch(QPushButton):
    """One theme: a disc in its accent colour, ringed when it is the chosen one."""

    def __init__(self, chosen: theme.Theme) -> None:
        super().__init__()
        self.chosen = chosen
        self.setCheckable(True)
        self.setFixedSize(QSize(34, 34))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(chosen.name)
        self.setAccessibleName(chosen.name)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        colour = QColor(self.chosen.accent)
        if self.chosen.glow > 1.5:  # The glowing theme shows a halo even here.
            for step in (4, 3, 2, 1):
                halo = QColor(colour)
                halo.setAlphaF(0.10 * (5 - step))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(halo)
                painter.drawEllipse(QRectF(6 - step, 6 - step, 22 + 2 * step, 22 + 2 * step))
        painter.setPen(Qt.PenStyle.NoPen)
        if self.chosen.key == theme.CYCLE:  # The colour wheel, since this one is not a single colour.
            wheel = QConicalGradient(17, 17, 0)
            for stop in range(7):
                wheel.setColorAt(stop / 6, QColor.fromHsvF((stop % 6) / 6, 0.68, 1.0))
            painter.setBrush(wheel)
        else:
            painter.setBrush(colour)
        painter.drawEllipse(QRectF(7, 7, 20, 20))
        if self.isChecked():
            painter.setPen(QPen(QColor(theme.FG), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QRectF(2, 2, 30, 30))


CLOSE_CHOICES = [("Ask me", "ask"), ("Minimize to the tray", "tray"), ("Exit and stop the node", "exit")]


class SettingsPage(QScrollArea):
    saved = Signal()
    theme_changed = Signal(str)
    release_found = Signal(object)  # GitHub's latest release, after the "Check for updates" button asked.
    htnd_changed = Signal()  # The installed version is known or has changed.

    def __init__(self, settings: Settings, manager: node.NodeManager, on_save: Callable[[], None]) -> None:
        super().__init__()
        self.settings = settings
        self.manager = manager
        self.on_save = on_save
        self.latest: download.Release | None = None
        self.job: DownloadJob | None = None
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        self.setWidget(body)
        page = QVBoxLayout(body)
        page.setContentsMargins(40, 22, 40, 18)
        page.setSpacing(14)

        box = card()
        grid = QGridLayout(box)
        grid.setContentsMargins(18, 16, 18, 16)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(14)
        grid.setColumnMinimumWidth(0, 190)
        grid.setColumnStretch(1, 1)

        self.folder = QLineEdit()
        browse = button("Browse")
        browse.clicked.connect(self._browse)
        folder_row = QHBoxLayout()
        folder_row.addWidget(self.folder, 1)
        folder_row.addWidget(browse)
        self.network = QComboBox()
        self.network.setFixedWidth(200)
        self.close_action = QComboBox()
        self.close_action.setFixedWidth(260)
        for text, _key in CLOSE_CHOICES:
            self.close_action.addItem(text)
        self.launch = Switch()
        self.restart = Switch()
        self.quick_offer = Switch()

        def switch_row(switch: Switch, note: str) -> QHBoxLayout:
            row = QHBoxLayout()
            row.setSpacing(12)
            row.addWidget(switch)
            if note:
                row.addWidget(label(note, "muted"))
            row.addStretch()
            return row

        self.swatches: list[Swatch] = []
        theme_row = QHBoxLayout()
        theme_row.setSpacing(6)
        for chosen in theme.THEMES.values():
            swatch = Swatch(chosen)
            swatch.clicked.connect(lambda _=False, key=chosen.key: self._choose_theme(key))
            self.swatches.append(swatch)
            theme_row.addWidget(swatch)
        self.theme_name = label("", "muted")
        theme_row.addSpacing(8)
        theme_row.addWidget(self.theme_name)
        theme_row.addStretch()

        # htnd: which version is in the folder, and whether a newer release is out.
        self.htnd_box = QWidget()
        self.htnd_box.setObjectName("htndBox")
        self.htnd_box.setStyleSheet("#htndBox { background: transparent; }")
        htnd_row = QHBoxLayout(self.htnd_box)
        htnd_row.setContentsMargins(0, 4, 0, 4)
        htnd_row.setSpacing(12)
        htnd_text = QVBoxLayout()
        htnd_text.setSpacing(3)
        self.htnd_line1 = label("", wrap=True)
        self.htnd_problem = label("", "note", wrap=True)
        self.htnd_status = label("", "note", wrap=True)
        self.htnd_path = label("", "note", wrap=True)
        self.htnd_path.setStyleSheet(f"font-family: Consolas, monospace; font-size: 12px; color: {theme.DIM}; background: transparent;")
        for widget in (self.htnd_line1, self.htnd_problem, self.htnd_status, self.htnd_path):
            widget.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)  # They wrap; they must not widen the page.
            htnd_text.addWidget(widget)
        self.progress = QProgressBar()
        self.progress.setFixedHeight(8)
        self.progress.hide()
        htnd_text.addWidget(self.progress)
        self.check_button = button("Check for updates")
        self.check_button.clicked.connect(self._check)
        self.install_button = button("Install", "primary")
        self.install_button.clicked.connect(self._install_clicked)
        htnd_row.addLayout(htnd_text, 1)
        for widget in (self.check_button, self.install_button):
            htnd_row.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)
            widget.hide()
        self._htnd_check_id = 0
        self._reinstall_wanted = False
        self._update_text = ("", theme.DIM)  # What the last update check said, shown under the version.

        rows = [
            ("Theme", theme_row),
            ("Data folder", folder_row),
            ("Network", self.network),
            ("Start the node when HTND-gui opens", switch_row(self.launch, "")),
            ("Automatic restart", switch_row(self.restart, "Restarts the node if it stops unexpectedly. Stops trying after 5 attempts.")),
            ("Offer Quick sync", switch_row(self.quick_offer, "When there is no node data, or it is over a day old. The copy is from HOOSATWORLD.")),
            ("When I close the window", self.close_action),
            ("htnd", self.htnd_box),
        ]
        for index, (name, content) in enumerate(rows):
            grid.addWidget(label(name), index, 0)
            if isinstance(content, QHBoxLayout):
                grid.addLayout(content, index, 1)
            else:
                grid.addWidget(content, index, 1)
        page.addWidget(box)
        self.override_note = label("", "hint", wrap=True)
        page.addWidget(self.override_note)

        self.notice = label("Updates are installed only when you choose, and only while the node is stopped. Other changes take effect the next time the node starts.", "hint", wrap=True)
        page.addWidget(self.notice)
        self.problem = label("", "error", wrap=True)
        page.addWidget(self.problem)
        save_row = QHBoxLayout()
        save_row.addStretch()
        save = button("Save", "primary")
        save.clicked.connect(self._save)
        save_row.addWidget(save)
        page.addLayout(save_row)
        page.addStretch()
        self.load()

    # ---- showing and saving ----

    def load(self) -> None:
        s = self.settings
        self.folder.setText(str(s.data_folder()))
        # A network set by hand in the settings file, such as devnet, is kept and shown, never replaced.
        self.choices = NETWORK_CHOICES + ([] if any(key == s.network for _, key in NETWORK_CHOICES) else [(s.network.capitalize(), s.network)])
        self.network.clear()
        for text, _key in self.choices:
            self.network.addItem(text)
        self.network.setCurrentIndex(next(i for i, (_, key) in enumerate(self.choices) if key == s.network))
        self._show_theme(s.theme)
        self.launch.set_on(s.start_on_launch)
        self.close_action.setCurrentIndex(next((i for i, (_, key) in enumerate(CLOSE_CHOICES) if key == s.close_action), 0))
        self.restart.set_on(s.auto_restart)
        self.quick_offer.set_on(s.offer_quick_sync)
        overridden = nodeargs.appdir_overridden(s)
        self.override_note.setVisible(overridden)
        if overridden:
            self.override_note.setText(f"The launch parameters set --appdir, which replaces the Data folder above. The node's data is in {nodeargs.data_dir(s)}.")
        self._show_htnd()

    def _show_theme(self, key: str) -> None:
        key = key if key in theme.THEMES else theme.DEFAULT
        for swatch in self.swatches:
            swatch.setChecked(swatch.chosen.key == key)
        self.theme_name.setText(theme.THEMES[key].name)

    def _choose_theme(self, key: str) -> None:
        """A theme applies at once and is kept, without pressing Save."""
        self.settings.theme = key
        self.on_save()
        self._show_theme(key)
        self.theme_changed.emit(key)

    # ---- which htnd, and is it the one that was installed or chosen ----

    def _status(self, label_widget: QLabel, text: str, colour: str) -> None:
        label_widget.setText(text)
        label_widget.setStyleSheet(f"color: {colour}; font-size: 12.5px; background: transparent;")
        label_widget.setVisible(bool(text))

    def _busy(self) -> bool:
        """The node is using the programs: they cannot be changed now."""
        if self.manager.state == node.COPYING:
            self._status(self.htnd_status, "Wait until Quick sync has finished before changing or installing htnd.", theme.WARN)
            return True
        if self.manager.state in (node.STARTING, node.RUNNING, node.EXTERNAL, node.RESTARTING, node.STOPPING):
            self._status(self.htnd_status, "Stop the node before changing or installing htnd.", theme.WARN)
            return True
        return False

    def _show_htnd(self) -> None:
        """Show the folder at once, then look in the background at what is in it."""
        s = self.settings
        self.htnd_path.setText((str(s.htnd_exe().parent).rstrip("\\") + "\\").replace("\\", "\\\u200b"))  # May wrap after any folder.
        self.install_button.hide()
        self.check_button.show()
        self._status(self.htnd_line1, "", theme.FG)
        self._status(self.htnd_problem, "", theme.BAD)
        self._status(self.htnd_status, self._update_text[0], self._update_text[1])
        self._htnd_check_id += 1
        check_id = self._htnd_check_id
        run_in_background(lambda: self._look(s), lambda found: self._look_ready(check_id, found), lambda _error: self.htnd_changed.emit())

    @staticmethod
    def _look(s: Settings) -> tuple[list[str], str]:
        """Which of htnd.exe and htnctl.exe are missing, and the version htnd.exe reports. Runs off the main thread."""
        missing = [path.name for path in (s.htnd_exe(), s.htnctl_exe()) if not path.is_file()]
        return missing, ("" if "htnd.exe" in missing else version.installed_version(s.htnd_exe()))

    def _look_ready(self, check_id: int, found: tuple[list[str], str]) -> None:
        if check_id != self._htnd_check_id or self.job is not None:
            return
        s = self.settings
        missing, reported = found
        if reported and reported != s.htnd_version:
            s.htnd_version = reported  # What the file says is what counts, whoever put it there.
            self.on_save()
        self.htnd_changed.emit()
        installed = s.htnd_version if "htnd.exe" not in missing else ""
        if len(missing) == 2:
            self._status(self.htnd_line1, "Not installed", theme.WARN)
            self.install_button.setText("Download htnd")
            self.install_button.show()
        elif missing:
            self._status(self.htnd_line1, installed or "Installed", theme.FG)
            self._status(self.htnd_problem, f"{' and '.join(missing)} was not found. HTND-gui will not start it.", theme.BAD)
            self.install_button.setText("Install again")
            self.install_button.show()
        else:
            self._status(self.htnd_line1, installed or "Installed", theme.FG)
            if self.latest is not None and version.is_newer(self.latest.tag, installed):
                self.install_button.setText(f"Update to {self.latest.tag}")
                self.install_button.show()

    def _save(self) -> None:
        if self.manager.state == node.COPYING:
            self.problem.setText("Quick sync is running. Wait until it has finished, or cancel it, before saving.")
            return
        folder = Path(self.folder.text().strip() or str(paths.default_data_dir()))
        problem = folder_problem(folder)
        self.problem.setText(problem)
        if problem:
            return
        s = self.settings
        default = paths.default_data_dir()
        s.data_dir = "" if folder == default else str(folder)
        s.network = self.choices[self.network.currentIndex()][1]
        s.start_on_launch = self.launch.on
        s.auto_restart = self.restart.on
        s.offer_quick_sync = self.quick_offer.on
        s.close_action = CLOSE_CHOICES[self.close_action.currentIndex()][1]
        self.on_save()
        self.saved.emit()
        running = self.manager.state in (node.STARTING, node.RUNNING, node.EXTERNAL, node.RESTARTING, node.STOPPING)
        text = "Your settings have been saved. Changes take effect the next time the node starts."
        if running:
            text += " The node is running now and keeps its current settings until it is restarted."
        ask(self.window(), "Settings saved", text, [("ok", "OK", "primary")])

    def _browse(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Store blockchain data in", self.folder.text())
        if chosen:
            self.folder.setText(str(Path(chosen)))

    # ---- updating htnd ----

    def _check(self) -> None:
        self.check_button.setEnabled(False)
        self._status(self.htnd_status, "Checking…", theme.DIM)
        run_in_background(download.latest_release, self._checked, self._check_failed)

    def _check_failed(self, error: Exception) -> None:
        self.check_button.setEnabled(True)
        self._reinstall_wanted = False
        self._update_text = (str(error), theme.BAD)
        self._status(self.htnd_status, *self._update_text)

    def _checked(self, release: download.Release) -> None:
        self.check_button.setEnabled(True)
        self.release_found.emit(release)
        if self._reinstall_wanted:
            self.latest = release
            self._reinstall_wanted = False
            self._install()
            return
        self.note_release(release)

    def note_release(self, release: download.Release) -> None:
        """Take in GitHub's latest release (from the button, or from the hourly check) and say what it means for this copy."""
        self.latest = release
        if self.job is not None:
            return  # An install is running: its own messages stay on screen.
        installed = self.settings.htnd_version
        if not installed:
            self._update_text = (f"The latest version is {release.tag}.", theme.DIM)
        elif version.is_newer(release.tag, installed):
            self._update_text = (f"Version {release.tag} is available ({release.size / 1e6:.0f} MB).", theme.WARN)
        else:
            self._update_text = ("You have the latest version.", theme.OK)
        self._show_htnd()

    def _install_clicked(self) -> None:
        """Install the latest official release, looking it up first if that has not been done yet."""
        if self.latest is None:
            self._reinstall_wanted = True
            self._check()
        else:
            self._install()

    def _install(self) -> None:
        if self.latest is None or self.job is not None or self._busy():
            return
        self.install_button.setEnabled(False)
        self.check_button.setEnabled(False)
        self.progress.setValue(0)
        self.progress.show()
        scratch = paths.home() / "downloads"
        self.job = DownloadJob(self.latest, paths.managed_bin_dir(), scratch)
        self.job.progress.connect(self._progressed)
        self.job.done.connect(self._installed)
        self.job.failed.connect(self._install_failed)
        self.job.start()

    def _progressed(self, done: int, total: int) -> None:
        self.progress.setMaximum(max(total, 1))
        self.progress.setValue(done)
        self._status(self.htnd_status, f"Downloading {self.latest.tag if self.latest else ''}: {done / 1e6:.1f} of {total / 1e6:.1f} MB", theme.FG)

    def _installed(self, release: download.Release) -> None:
        self.job = None
        self.progress.hide()
        self.install_button.setEnabled(True)
        self.check_button.setEnabled(True)
        self.settings.htnd_version = release.tag
        self.on_save()
        self._update_text = (f"{release.tag} is installed. It is used the next time the node starts.", theme.OK)
        self._show_htnd()
        self.htnd_changed.emit()

    def _install_failed(self, message: str) -> None:
        self.job = None
        self.progress.hide()
        self.install_button.setEnabled(True)
        self.check_button.setEnabled(True)
        self._update_text = (message, theme.BAD)
        self._show_htnd()
