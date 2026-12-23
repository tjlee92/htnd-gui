"""Downloads and installs htnd on a thread of its own, reporting progress to the screen."""

from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from htnd_gui import download


class _Signals(QObject):
    progress = Signal(int, int)
    done = Signal(object)  # The download.Release that was installed.
    failed = Signal(str)


class DownloadJob(QObject):
    progress = Signal(int, int)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, release: download.Release, bin_dir: Path, scratch: Path) -> None:
        super().__init__()
        self.release = release
        self.bin_dir = bin_dir
        self.scratch = scratch
        self._cancel = False
        self.hashes: dict[str, str] = {}  # SHA-256 of each program as installed; set before `done` is emitted.
        self._signals = _Signals()
        self._signals.progress.connect(self.progress)
        self._signals.done.connect(self.done)
        self._signals.failed.connect(self.failed)

    def start(self) -> None:
        QThreadPool.globalInstance().start(_Runner(self))

    def cancel(self) -> None:
        self._cancel = True


class _Runner(QRunnable):
    def __init__(self, job: DownloadJob) -> None:
        super().__init__()
        self.job = job

    def run(self) -> None:
        job = self.job
        zip_file = job.scratch / job.release.name
        try:
            download.download(job.release, zip_file, job._signals.progress.emit, lambda: job._cancel)
            job.hashes = download.install(zip_file, job.bin_dir)
        except download.DownloadError as error:
            job._signals.failed.emit(str(error))
        except Exception as error:  # Never leave the screen waiting for an answer that will not come.
            job._signals.failed.emit(f"The update could not be completed: {error}")
        else:
            job._signals.done.emit(job.release)
        finally:
            zip_file.unlink(missing_ok=True)
