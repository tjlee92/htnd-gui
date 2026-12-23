"""The first-run screen: get htnd, and choose where the blockchain data goes."""

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLineEdit, QProgressBar, QVBoxLayout, QWidget

from htnd_gui import download, nodeargs, paths, version
from htnd_gui.background import run_in_background
from htnd_gui.download_job import DownloadJob
from htnd_gui.settings import Settings
from htnd_gui.ui.settings_page import folder_problem
from htnd_gui.ui.widgets import button, card, label


INTRO_DOWNLOAD = "HTND-gui needs htnd, the Hoosat node program. It will be downloaded from the official Hoosat releases on GitHub."
NOTE_DOWNLOAD = "Before anything is run, the download is checked against the checksum GitHub publishes, to confirm it arrived complete and undamaged."


class FirstRunPage(QWidget):
    finished = Signal()

    def __init__(self, settings: Settings, on_save: Callable[[], None]) -> None:
        super().__init__()
        self.settings = settings
        self.on_save = on_save
        self.release: download.Release | None = None
        self.job: DownloadJob | None = None
        self.job_hashes: dict[str, str] = {}

        outer = QHBoxLayout(self)
        outer.addStretch()
        column = QVBoxLayout()
        column.setSpacing(14)
        column.addStretch()
        title = label("Set up your node", "bigTitle")
        column.addWidget(title)
        self.intro = label(INTRO_DOWNLOAD, "muted", wrap=True)
        column.addWidget(self.intro)

        release_card = card()
        release_column = QVBoxLayout(release_card)
        release_column.setContentsMargins(18, 16, 18, 16)
        release_column.setSpacing(8)
        self.release_title = label("Looking for the latest version…", "h")
        self.release_sub = label("github.com/HoosatNetwork/HTND", "muted")
        release_column.addWidget(self.release_title)
        release_column.addWidget(self.release_sub)
        self.release_note = label(NOTE_DOWNLOAD, "muted", wrap=True)
        release_column.addWidget(self.release_note)
        column.addWidget(release_card)

        folder_card = card()
        folder_column = QVBoxLayout(folder_card)
        folder_column.setContentsMargins(18, 16, 18, 16)
        folder_column.setSpacing(8)
        folder_column.addWidget(label("Store blockchain data in", "muted"))
        row = QHBoxLayout()
        self.folder = QLineEdit(str(paths.default_data_dir()))
        browse = button("Browse")
        browse.clicked.connect(self._browse)
        row.addWidget(self.folder, 1)
        row.addWidget(browse)
        folder_column.addLayout(row)
        folder_column.addWidget(label(f"The data of a Hoosat node is large. It is stored in a folder called {nodeargs.network(settings).name} inside this one.", "hint", wrap=True))
        column.addWidget(folder_card)

        self.problem = label("", "error", wrap=True)
        column.addWidget(self.problem)
        self.progress = QProgressBar()
        self.progress.setFixedHeight(8)
        self.progress.hide()
        column.addWidget(self.progress)
        self.status = label("", "muted")
        column.addWidget(self.status)

        actions = QHBoxLayout()
        self.cancel = button("Cancel download")
        self.cancel.clicked.connect(self._cancel)
        self.cancel.hide()
        self.go = button("Download and continue", "primary")
        self.go.clicked.connect(self._download)
        actions.addStretch()
        actions.addWidget(self.cancel)
        actions.addWidget(self.go)
        column.addLayout(actions)
        column.addStretch()
        outer.addLayout(column)
        outer.addStretch()
        column_width = 600
        for index in range(column.count()):
            item = column.itemAt(index)
            if item.widget():
                item.widget().setFixedWidth(column_width)
            elif item.layout():
                pass
        self.setMinimumWidth(column_width + 80)
        self.local = settings.htnd_exe().is_file() and settings.htnctl_exe().is_file()
        if self.local:
            self._found_here()
        else:
            self._look_up()

    # ---- htnd is already in the folder ----

    def showEvent(self, event) -> None:
        """The screen can be shown again later ("Download htnd" after a failure): look at the folder as it is now."""
        local = self.settings.htnd_exe().is_file() and self.settings.htnctl_exe().is_file()
        if local != self.local and self.job is None:
            self.local = local
            if local:
                self._found_here()
            else:
                self.intro.setText(INTRO_DOWNLOAD)
                self.release_note.setText(NOTE_DOWNLOAD)
                self.release_sub.setText("github.com/HoosatNetwork/HTND")
                self._look_up()
        super().showEvent(event)

    def _found_here(self) -> None:
        """htnd.exe and htnctl.exe are already beside the app: use them as they are."""
        self.intro.setText("HTND-gui found htnd in its folder, so nothing needs to be downloaded.")
        self.release_title.setText("htnd found")
        self.release_sub.setText(str(self.settings.htnd_exe().parent))
        self.release_note.setText("It will be used as it is. Settings shows its version and tells you when a newer release is out.")
        self.go.setText("Continue")
        self.go.setEnabled(True)

    # ---- looking up the release ----

    def _look_up(self) -> None:
        self.go.setEnabled(False)
        run_in_background(download.latest_release, self._found, self._not_found)

    def _found(self, release: download.Release) -> None:
        self.release = release
        self.release_title.setText(f"htnd {release.tag}")
        self.release_sub.setText(f"github.com/HoosatNetwork/HTND · {release.size / 1e6:.0f} MB")
        self.go.setEnabled(self.job is None)
        self.go.setText("Download and continue")

    def _not_found(self, error: Exception) -> None:
        self.release_title.setText("The latest version could not be retrieved")
        self.problem.setText(str(error))
        self.go.setEnabled(True)
        self.go.setText("Try again")

    # ---- choosing and downloading ----

    def _browse(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Store blockchain data in", self.folder.text())
        if chosen:
            self.folder.setText(str(Path(chosen)))

    def _folder(self) -> Path | None:
        folder = Path(self.folder.text().strip() or str(paths.default_data_dir()))
        problem = folder_problem(folder)
        self.problem.setText(problem)
        if problem:
            return None
        self.settings.data_dir = "" if folder == paths.default_data_dir() else str(folder)
        return folder

    def _download(self) -> None:
        if self.local:
            if self._folder() is not None:
                self.go.setEnabled(False)
                exe = self.settings.htnd_exe()
                run_in_background(lambda: version.installed_version(exe), self._local_done, lambda _error: self._local_done(""))
            return
        if self.release is None:
            self.problem.setText("")
            self._look_up()
            return
        if self._folder() is None:
            return
        self.go.hide()
        self.cancel.show()
        self.progress.setValue(0)
        self.progress.show()
        self.status.setText("Starting the download…")
        self.job = DownloadJob(self.release, paths.managed_bin_dir(), paths.home() / "downloads")
        self.job.progress.connect(self._progressed)
        self.job.done.connect(self._done)
        self.job.failed.connect(self._failed)
        self.job.start()

    def _local_done(self, reported: str) -> None:
        """The programs found in the folder are kept, with the version htnd.exe reports (empty if it could not say)."""
        self.settings.htnd_version = reported
        self.settings.setup_done = True
        self.on_save()
        self.finished.emit()

    def _progressed(self, done: int, total: int) -> None:
        self.progress.setMaximum(max(total, 1))
        self.progress.setValue(done)
        self.status.setText(f"Downloading… {done / 1e6:.1f} of {total / 1e6:.1f} MB")

    def _done(self, release: download.Release) -> None:
        self.job = None
        self.settings.htnd_version = release.tag
        self.settings.setup_done = True
        self.on_save()
        self.finished.emit()

    def _failed(self, message: str) -> None:
        self.job = None
        self.progress.hide()
        self.cancel.hide()
        self.status.setText("")
        self.problem.setText(message)
        self.go.show()
        self.go.setEnabled(True)
        self.go.setText("Try again")

    def _cancel(self) -> None:
        if self.job:
            self.job.cancel()
