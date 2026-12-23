"""The ways of starting the node: a plain start, which may offer Quick sync first, and the three choices in the ring's
right-click menu (Normal sync, Quick sync, Clean sync)."""

import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QWidget

from htnd_gui import ctl, node, nodeargs, quicksync, sysstats, system
from htnd_gui.background import run_in_background
from htnd_gui.quicksync_job import QuickSyncJob
from htnd_gui.settings import Settings
from htnd_gui.ui import theme
from htnd_gui.ui.dialogs import ask
from htnd_gui.ui.pc_panel import size_text

SPEED_WINDOW_S = 10.0
NOT_CHANGED = "The node data has not been changed."
TITLE = "Use Quick sync?"


def credit() -> str:
    """The line that says whose copy it is, with a link."""
    return (
        "Quick sync data is provided by HOOSATWORLD "
        f'(<a href="https://hoosatworld.net" style="color:{theme.FG}">hoosatworld.net</a>).'
    )


@dataclass(frozen=True)
class Offer:
    """What the server has and what is on this PC, worked out before asking."""

    snapshot: quicksync.Snapshot
    local: quicksync.LocalData | None
    drive: str
    free: int

    @property
    def need(self) -> int:
        return quicksync.space_needed(self.snapshot.size)

    def fits(self) -> bool:
        return self.free + (self.local.size if self.local else 0) >= self.need

    def copy_text(self) -> str:
        return f"{size_text(self.snapshot.size)}, made {quicksync.made_text(self.snapshot.created)}"

    def space_text(self) -> str:
        if self.free < self.need and self.local:
            return (
                f"It needs {size_text(self.need)} of free space on drive {self.drive}. {size_text(self.free)} is free now, "
                f"and deleting the current node data frees {size_text(self.local.size)}."
            )
        return f"It needs {size_text(self.need)} of free space on drive {self.drive}, and {size_text(self.free)} is free."


def offer_text(offer: Offer, asked_for: bool) -> str:
    """The dialog's words. `asked_for`: chosen from the menu, not offered by the app."""
    if offer.local is None:
        first = (
            f"There is no node data on this PC yet. Quick sync downloads a recent copy of the node data ({offer.copy_text()}) "
            "and starts the node from it, which is faster than syncing from the start."
        )
    elif asked_for:
        first = (
            f"Quick sync deletes the current node data ({size_text(offer.local.size)}) first, then downloads a recent copy "
            f"({offer.copy_text()}) and starts the node. The deleted data cannot be recovered."
        )
    else:
        first = (
            f"The node data was last updated {quicksync.age_text(time.time() - offer.local.newest)}. A recent copy is available "
            f"({offer.copy_text()}). Quick sync deletes the current node data first, then downloads the copy and starts the node. "
            "The deleted data cannot be recovered."
        )
    return f"{first}\n\n{offer.space_text()}"


def clean_text(size: int, mainnet: bool) -> str:
    first = f"Clean sync deletes the current node data ({size_text(size)}) and syncs the whole chain again from the network. "
    if mainnet:
        return first + "This takes longer than Quick sync, and the deleted data cannot be recovered.\n\nTo save time, use Quick sync instead."
    return first + "This can take a long time, and the deleted data cannot be recovered."


class StartFlow(QObject):
    ended = Signal()  # A Quick sync finished, failed or was cancelled.

    def __init__(self, window: QWidget, settings: Settings, manager: node.NodeManager, source: quicksync.Source | None = None) -> None:
        super().__init__(window)
        self.window = window
        self.settings = settings
        self.manager = manager
        self.source = source or quicksync.Source()
        self.job: QuickSyncJob | None = None
        self._last_job: QuickSyncJob | None = None  # Kept: a job must not be destroyed while it is still reporting.
        self._samples: deque[tuple[float, int]] = deque()
        self.waiting = False  # The app is still getting ready (main_window): a start is kept until `ready`.
        self._start_when_ready = False

    def ready(self) -> None:
        """The app has finished getting ready: let starts through, and make the one that was asked for meanwhile."""
        self.waiting = False
        if self._start_when_ready:
            self._start_when_ready = False
            self.start()

    @property
    def running(self) -> bool:
        return self.job is not None

    def _database(self) -> Path:
        return quicksync.database_dir(nodeargs.data_dir(self.settings), nodeargs.network(self.settings).name)

    def _idle(self) -> bool:
        return self.manager.state in (node.STOPPED, node.FAILED)

    def tidy(self) -> None:
        """At launch: remove what an interrupted Quick sync left behind."""
        database = self._database()
        run_in_background(lambda: quicksync.remove_leftovers(database), lambda _: None, lambda _: None)

    def _checks(self):
        """A function, for another thread, that says why the node's programs cannot be used now: "" if they can."""
        settings = self.settings
        htnd, htnctl, server = settings.htnd_exe(), settings.htnctl_exe(), self.manager.rpc()

        def problem() -> str:
            if not htnd.is_file() or not htnctl.is_file():
                return f"{system.HTND} and {system.HTNCTL} were not found."
            try:
                ctl.call(htnctl, server, "GetInfo", timeout=2)
            except ctl.CtlError:
                return ""  # Nothing answers there.
            return "A node is already running. Stop it first."

        return problem

    def _look(self, asked_for: bool):
        """A function, for another thread, that gathers what a dialog needs. It gives None when there is nothing to ask,
        and the node should simply be started (which also reports anything wrong with it)."""
        database, checks, source = self._database(), self._checks(), self.source

        def work() -> Offer | None:
            local = quicksync.local_data(database)
            if not asked_for and local and time.time() - local.newest <= quicksync.OLD_AFTER_S:
                return None  # The usual case, settled without touching the network.
            if checks():
                return None
            snapshot = source.snapshot(timeout=15 if asked_for else 8)
            if not asked_for and not quicksync.offer_reason(local, snapshot, time.time()):
                return None
            drive, free, _ = sysstats.drive_space(database)
            offer = Offer(snapshot, local, drive, free)
            return offer if asked_for or offer.fits() else None

        return work

    # ---- the choices ----

    def start(self) -> None:
        """The ring or the tray: start, offering Quick sync first where it would help."""
        if self.waiting:
            self._start_when_ready = True  # Such as "Start the node when HTND-gui opens".
            return
        if not self._idle():
            return
        if not self.settings.offer_quick_sync or self.settings.network != quicksync.NETWORK or not self.manager.hold():
            self.manager.start()
            return
        run_in_background(self._look(asked_for=False), self._offer, lambda _error: self._offer(None))

    def _offer(self, offer: Offer | None) -> None:
        if self.manager.state != node.COPYING:
            return
        answer = "no"
        if offer is not None:
            self.window.bring_forward()
            answer = ask(self.window, TITLE, offer_text(offer, False), [("no", "Normal sync", ""), ("yes", "Quick sync", "primary")], credit())
        if answer == "yes":
            self._run(offer)
            return
        self.manager.release()
        if answer == "no":  # Escape closes the dialog and starts nothing.
            self.manager.start()

    def normal_sync(self) -> None:
        if not self.waiting:
            self.manager.start()

    def quick_sync(self) -> None:
        if self.waiting or self.settings.network != quicksync.NETWORK or not self.manager.hold():
            return
        run_in_background(self._look(asked_for=True), self._ask_quick, self._unavailable)

    def _unavailable(self, error: Exception) -> None:
        self.manager.release()
        ask(self.window, "Quick sync is not available", f"{error} {NOT_CHANGED}", [("ok", "OK", "primary")])

    def _ask_quick(self, offer: Offer | None) -> None:
        if self.manager.state != node.COPYING:
            return
        if offer is None:
            self.manager.release()
            self.manager.start()
            return
        if not offer.fits():
            self._unavailable(quicksync.QuickSyncError(offer.space_text()))
            return
        # Where there is data to lose, the button that keeps it is the one Enter presses.
        choices = [("no", "Cancel", "primary" if offer.local else ""), ("yes", "Quick sync", "" if offer.local else "primary")]
        if ask(self.window, TITLE, offer_text(offer, True), choices, credit()) == "yes":
            self._run(offer)
        else:
            self.manager.release()

    def clean_sync(self) -> None:
        if self.waiting or not self._idle():
            return
        database = self._database()

        def asked(local: quicksync.LocalData | None) -> None:
            if not self._idle():
                return
            if local is None:
                self.manager.start()  # There is nothing to delete, so there is nothing to warn about.
                return
            text = clean_text(local.size, self.settings.network == quicksync.NETWORK)
            if ask(self.window, "Clean sync?", text, [("no", "Cancel", "primary"), ("yes", "Delete and sync", "")]) == "yes":
                self.manager.start(clean=True)

        run_in_background(lambda: quicksync.local_data(database), asked, lambda _error: None)

    # ---- the download ----

    def _run(self, offer: Offer) -> None:
        status = self.manager.copy
        status.step = quicksync.CHECKING
        status.total, status.created, status.had_data = offer.snapshot.size, offer.snapshot.created, offer.local is not None
        self._samples.clear()
        self.job = QuickSyncJob(self._database(), self.source, self._checks())
        self.job.step.connect(self._stepped)
        self.job.snapshot.connect(self._described)
        self.job.progress.connect(self._progressed)
        self.job.done.connect(self._done)
        self.job.failed.connect(self._failed)
        self.job.cancelled.connect(self._cancelled)
        self.manager.copy_changed.emit()
        self.job.start()

    def _stepped(self, step: int) -> None:
        if self.manager.copy:
            self.manager.copy.step = step
            self.manager.copy_changed.emit()

    def _described(self, snapshot: quicksync.Snapshot) -> None:
        if self.manager.copy:
            self.manager.copy.total, self.manager.copy.created = snapshot.size, snapshot.created
            self.manager.copy_changed.emit()

    def _progressed(self, done: int, total: int) -> None:
        status = self.manager.copy
        if not status:
            return
        now = time.monotonic()
        if self._samples and done < self._samples[-1][1]:
            self._samples.clear()  # Started over with a newer copy.
        self._samples.append((now, done))
        while now - self._samples[0][0] > SPEED_WINDOW_S:
            self._samples.popleft()
        began, first = self._samples[0]
        status.speed = (done - first) / (now - began) if now - began >= 1.0 else 0.0
        status.done, status.total = done, total
        self.manager.copy_changed.emit()

    def cancel(self) -> None:
        job = self.job
        if job is None:
            return
        text = "What has been downloaded is discarded."
        if self.manager.copy and self.manager.copy.had_data and (self.manager.copy.step or 0) >= quicksync.DOWNLOADING:
            text += " The old node data has already been deleted."
        answer = ask(self.window, "Cancel Quick sync?", text, [("no", "Continue", "primary"), ("yes", "Cancel Quick sync", "")])
        if answer == "yes" and job is self.job:  # It may have finished while the question was open.
            self.stop_job()

    def stop_job(self) -> None:
        """Cancel without asking. `ended` follows once the thread has stopped and tidied up."""
        if self.job is not None:
            self.job.cancel()
            if self.manager.copy:
                self.manager.copy.cancelling = True
                self.manager.copy_changed.emit()

    def _done(self) -> None:
        self._last_job, self.job = self.job, None
        self.manager.release(node.STOPPED)
        self.ended.emit()
        # A cancel that came too late to stop the download still means: do not start the node.
        if not self.window.closing and not self._last_job.cancel_asked:
            self.manager.start(fresh_copy=True)

    def _failed(self, message: str, data_removed: bool) -> None:
        self._last_job, self.job = self.job, None
        outcome = "The old node data was deleted first and cannot be recovered." if data_removed else NOT_CHANGED
        self.manager.copy_failed(node.Failure("quick_sync", "Quick sync did not finish.", f"{message} {outcome}"))
        self.ended.emit()

    def _cancelled(self, _data_removed: bool) -> None:
        self._last_job, self.job = self.job, None
        self.manager.release(node.STOPPED)
        self.ended.emit()
