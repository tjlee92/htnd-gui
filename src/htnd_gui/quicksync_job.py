"""Runs a Quick sync on a thread of its own, reporting to the screen."""

import time
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from htnd_gui import quicksync

REPORT_EVERY_S = 0.2  # The screen does not need every block that arrives.


class _Signals(QObject):
    step = Signal(int)
    snapshot = Signal(object)
    progress = Signal(object, object)  # Bytes done and in all: too large for Qt's 32-bit int.
    done = Signal()
    failed = Signal(str, bool)  # What went wrong, and whether the old data is already gone.
    cancelled = Signal(bool)  # Whether the old data is already gone.


class QuickSyncJob(QObject):
    step = Signal(int)
    snapshot = Signal(object)
    progress = Signal(object, object)
    done = Signal()
    failed = Signal(str, bool)
    cancelled = Signal(bool)

    def __init__(self, database: Path, source: quicksync.Source, preflight: Callable[[], str]) -> None:
        super().__init__()
        self.database = database
        self.source = source
        self.preflight = preflight
        self._cancel = False
        self._signals = _Signals()
        for name in ("step", "snapshot", "progress", "done", "failed", "cancelled"):
            getattr(self._signals, name).connect(getattr(self, name))

    def start(self) -> None:
        QThreadPool.globalInstance().start(_Runner(self))

    def cancel(self) -> None:
        self._cancel = True

    @property
    def cancel_asked(self) -> bool:
        return self._cancel


class _Runner(QRunnable):
    def __init__(self, job: QuickSyncJob) -> None:
        super().__init__()
        self.job = job
        self._reported = 0.0

    def _progress(self, done: int, total: int) -> None:
        now = time.monotonic()
        if done >= total or now - self._reported >= REPORT_EVERY_S:
            self._reported = now
            self.job._signals.progress.emit(done, total)

    def run(self) -> None:
        job = self.job
        signals = job._signals
        try:
            quicksync.replace_database(
                job.database,
                job.source,
                job.preflight,
                signals.step.emit,
                signals.snapshot.emit,
                self._progress,
                lambda: job._cancel,
            )
        except quicksync.Cancelled as stopped:
            signals.cancelled.emit(stopped.data_removed)
        except quicksync.QuickSyncError as error:
            signals.failed.emit(str(error), error.data_removed)
        except Exception as error:  # Never leave the screen waiting for an answer that will not come.
            # How far it got is not known, so the data is reported as gone if it is no longer there.
            signals.failed.emit(f"Quick sync could not be completed: {error}.", not job.database.exists())
        else:
            signals.done.emit()
