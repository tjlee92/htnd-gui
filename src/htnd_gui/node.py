"""Starts, watches and stops htnd, and decides what to do when it stops by itself."""

import os
import re
import subprocess
import sys
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal

from htnd_gui import consolectl, ctl, logparse, nodeargs, portowner
from htnd_gui.background import run_in_background
from htnd_gui.restart import RestartPolicy
from htnd_gui.settings import Settings

STOPPED = "stopped"
STARTING = "starting"  # The process runs but does not answer yet.
RUNNING = "running"
STOPPING = "stopping"
RESTARTING = "restarting"  # Waiting out a countdown after an unexpected stop.
FAILED = "failed"
EXTERNAL = "external"  # A node the app did not start answers on the RPC port.
COPYING = "copying"  # No node: Quick sync is looking, asking or fetching the node data.

# htnd gets a console of its own, hidden from the start, and a process group of its own. That lets the app send
# it an interrupt when the RPC stop request is refused (--saferpc), which it cannot do to a program without one.
_NODE_FLAGS = (subprocess.CREATE_NEW_CONSOLE | subprocess.CREATE_NEW_PROCESS_GROUP) if sys.platform == "win32" else 0
POLL_MS = 3000
# How long a clean stop may take. After this the process is ended at once, which for the database is the same as
# a crash: it recovers from its write-ahead log on the next start, which can then take longer. The user chose
# 20 seconds. The time every stop takes is written to the log, to see whether that is enough on a real node.
FORCE_STOP_AFTER_MS = 20_000
LOG_LINES = 5000


@dataclass
class Failure:
    kind: str  # "crashed", "start_failed", "port_in_use", "missing_htnd", "data_folder", "quick_sync"
    title: str
    detail: str
    lines: list[str] = field(default_factory=list)
    exit_code: int | None = None
    uptime_s: int = 0
    gave_up: bool = False  # Automatic restart used up its tries.
    tries: int = 0
    port: int | None = None
    at: str = ""  # Clock time of the stop, such as "14:31".


@dataclass
class CopyStatus:
    """Where a Quick sync has got to, for the screen."""

    step: int | None = None  # One of quicksync.STEPS; None while only looking whether to offer it.
    done: int = 0  # Bytes downloaded, of `total`.
    total: int = 0
    speed: float = 0.0  # Bytes a second, lately.
    created: float = 0.0  # When the copy was made.
    had_data: bool = False  # There was node data to delete.
    cancelling: bool = False


MEMORY_LINE = re.compile(r"Memory settings: GOMEMLIMIT (\d+) MB")


@dataclass
class Refusal:
    """A node the app did not start would not accept the stop request."""

    reason: str  # In words fit for the screen.
    owner: portowner.Owner | None  # Who listens on the RPC port, if that could be found.
    port: int
    ending_failed: bool = False  # True when the user agreed to end the program and that did not work.


def _plain_reason(error: Exception) -> str:
    text = str(error)
    if "safe RPC" in text:
        return "it runs with --saferpc, which makes it refuse the stop request"
    return f"it refused the stop request ({text})"


class _ReaderSignals(QObject):
    line = Signal(int, str)
    done = Signal(int)


class _Reader(QRunnable):
    """Reads htnd's output on a thread of its own until the process ends."""

    def __init__(self, generation: int, stream, signals: _ReaderSignals) -> None:
        super().__init__()
        self.generation = generation
        self.stream = stream
        self.signals = signals

    def run(self) -> None:
        try:
            for raw in self.stream:
                self.signals.line.emit(self.generation, raw.rstrip("\r\n"))
        except (OSError, ValueError):
            pass  # The pipe closed under us: the process is gone.
        self.signals.done.emit(self.generation)


class NodeManager(QObject):
    state_changed = Signal(str)
    log_line = Signal(str)
    progress = Signal(object)  # logparse.Progress
    polled = Signal(object)  # ctl.PollData
    countdown = Signal(int, int, int)  # Seconds left, this try's number, the number of tries.
    failed = Signal(object)  # Failure
    stop_refused = Signal(object)  # Refusal
    copy_changed = Signal()  # self.copy changed.

    def __init__(self, settings: Callable[[], Settings], policy: RestartPolicy | None = None) -> None:
        super().__init__()
        self._settings = settings
        self.policy = policy or RestartPolicy()
        self.state = STOPPED
        self.lines: deque[str] = deque(maxlen=LOG_LINES)
        self.progress_now = logparse.Progress()
        self.last_poll: ctl.PollData | None = None
        self.last_failure: Failure | None = None
        self.copy: CopyStatus | None = None
        self._held_from = STOPPED
        self._by_user = True
        self._clean = False  # Delete the database on this one start (Clean sync).
        self._fresh_copy = False  # The database was just fetched: never reset it.
        self.started_wall: float | None = None  # time.time() when the process started.
        self.memory_limit_mb: int | None = None  # What htnd says it runs with, from its own first log lines.
        self._started_mono = time.monotonic()
        self._proc: subprocess.Popen | None = None
        self._generation = 0
        self._stop_requested = False
        self._stop_began = 0.0
        self._forced = False
        self._ran_ok = False  # The node answered at least once in this run.
        self._busy = False
        self._misses = 0
        self._left = 0
        self._signals = _ReaderSignals()
        self._signals.line.connect(self._on_line)
        self._signals.done.connect(self._on_done)
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(POLL_MS)
        self._poll_timer.timeout.connect(self._tick)
        self._count_timer = QTimer(self)
        self._count_timer.setInterval(1000)
        self._count_timer.timeout.connect(self._count)

    # ---- what the app can ask for ----

    @property
    def owns_process(self) -> bool:
        return self._proc is not None

    def node_pid(self) -> int | None:
        """The process number of a node the app started and that still runs."""
        return self._proc.pid if self._proc is not None and self._proc.poll() is None else None

    def settings(self) -> Settings:
        return self._settings()

    def rpc(self) -> str:
        return nodeargs.rpc_address(self.settings())

    def start(self, by_user: bool = True, clean: bool = False, fresh_copy: bool = False) -> None:
        """`clean` deletes the node data on this start only. `fresh_copy` follows a Quick sync."""
        if self.state in (STARTING, RUNNING, STOPPING, EXTERNAL, COPYING):
            return
        self._count_timer.stop()
        self._by_user, self._clean, self._fresh_copy = by_user, clean, fresh_copy
        if by_user:
            self.policy.user_started()
        settings = self.settings()
        missing = [name for name, path in (("htnd.exe", settings.htnd_exe()), ("htnctl.exe", settings.htnctl_exe())) if not path.is_file()]
        if missing:
            title = f"{' and '.join(missing)} {'was' if len(missing) == 1 else 'were'} not found."
            self._fail(Failure("missing_htnd", title, f"HTND-gui looked in {settings.htnd_exe().parent}. htnd.exe and htnctl.exe must be in the same folder."))
            return
        self._set(STARTING)  # Held while the port is checked, so a second click does nothing.
        server, htnctl = self.rpc(), settings.htnctl_exe()
        run_in_background(
            lambda: ctl.call(htnctl, server, "GetInfo", timeout=2),
            lambda _: self._adopt(),
            lambda _: self._spawn(),  # Nothing answers there: free to start our own.
        )

    def hold(self) -> bool:
        """Keep the node stopped while Quick sync looks, asks or downloads. False if it is not stopped."""
        if self.state not in (STOPPED, FAILED):
            return False
        self._held_from, self.copy = self.state, CopyStatus()
        self._set(COPYING)
        return True

    def release(self, to: str | None = None) -> None:
        """End a hold: back to how things were, unless `to` says otherwise."""
        if self.state == COPYING:
            self.copy = None
            self._set(to or self._held_from)

    def copy_failed(self, failure: Failure) -> None:
        if self.state == COPYING:
            self.copy = None
            self._fail(failure)

    def stop(self) -> None:
        if self.state == RESTARTING:
            self.cancel_restart()
            return
        if self.state not in (STARTING, RUNNING, EXTERNAL):
            return
        self._stop_requested = True
        self._stop_began = time.monotonic()
        self._forced = False
        self._set(STOPPING)
        settings = self.settings()
        htnctl, server = settings.htnctl_exe(), self.rpc()
        run_in_background(lambda: ctl.shut_down(htnctl, server), lambda _: None, self._shutdown_refused)
        if self._proc is not None:
            generation = self._generation
            QTimer.singleShot(FORCE_STOP_AFTER_MS, lambda: self._force(generation))

    def restart_now(self) -> None:
        if self.state == RESTARTING:
            self._count_timer.stop()
            self._set(STOPPED)
            self.start(by_user=False)

    def cancel_restart(self) -> None:
        if self.state == RESTARTING:
            self._count_timer.stop()
            self._set(STOPPED)

    def look_for_running_node(self) -> None:
        """At launch: notice a node that is already running, so the screen shows it."""
        if self.state != STOPPED:
            return
        settings = self.settings()
        if not settings.htnctl_exe().is_file():
            return
        server, htnctl = self.rpc(), settings.htnctl_exe()
        run_in_background(lambda: ctl.call(htnctl, server, "GetInfo", timeout=2), lambda _: self._adopt(), lambda _: None)

    # ---- inside ----

    def _set(self, state: str) -> None:
        if state != self.state:
            self.state = state
            self.state_changed.emit(state)

    def _adopt(self) -> None:
        if self.state not in (STOPPED, STARTING):
            return
        self.last_poll = None
        self._misses = 0
        self._set(EXTERNAL)
        self._poll_timer.start()
        self._tick()

    def _spawn(self) -> None:
        if self.state != STARTING:
            return
        settings = self.settings()
        folder = nodeargs.data_dir(settings)
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            self._fail(Failure("data_folder", "The data folder cannot be used.", f"{folder}: {error.strerror}"))
            return
        try:
            hidden = subprocess.STARTUPINFO()
            hidden.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            hidden.wShowWindow = 0  # SW_HIDE
            arguments = nodeargs.build_args(settings)
            # A --reset-db in the launch parameters is the user's to run, but the app never repeats it by itself,
            # and never lets it delete a copy that was just downloaded.
            if not self._by_user or self._fresh_copy or self._clean:
                arguments = nodeargs.without_reset_db(arguments)
            if self._clean:
                arguments.append("--reset-db")
                self._clean = False
            self._proc = subprocess.Popen(
                [str(settings.htnd_exe()), *arguments],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=_NODE_FLAGS,
                startupinfo=hidden,
                cwd=settings.htnd_exe().parent,
                env={**os.environ, **nodeargs.memory_env(settings)},
            )
        except OSError as error:
            self._fail(Failure("start_failed", "htnd could not be started.", error.strerror or str(error)))
            return
        self._generation += 1
        self._stop_requested = False
        self._ran_ok = False
        self._misses = 0
        self.lines.clear()
        self.memory_limit_mb = None
        self.progress_now = logparse.Progress()
        self.last_poll = None
        self.started_wall = time.time()
        self._started_mono = time.monotonic()
        self.policy.node_started()
        QThreadPool.globalInstance().start(_Reader(self._generation, self._proc.stdout, self._signals))
        self._poll_timer.start()
        self.progress.emit(self.progress_now)

    def _on_line(self, generation: int, text: str) -> None:
        if generation != self._generation:
            return
        self.lines.append(text)
        self.log_line.emit(text)
        if self.memory_limit_mb is None and (found := MEMORY_LINE.search(text)):
            self.memory_limit_mb = int(found.group(1))
        parsed = logparse.parse_line(text)
        if parsed:
            updated = logparse.update(self.progress_now, parsed[2])
            if updated != self.progress_now:
                self.progress_now = updated
                self.progress.emit(updated)

    def _on_done(self, generation: int) -> None:
        """The output ended, so the process has ended."""
        if generation != self._generation or self._proc is None:
            return
        proc, self._proc = self._proc, None
        try:
            code = proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            code = proc.wait()
        self._poll_timer.stop()
        self.last_poll = None
        if self._stop_requested:
            self._stop_requested = False
            took = time.monotonic() - self._stop_began
            if self._forced:
                self._note(f"HTND-gui: the node had not stopped after {FORCE_STOP_AFTER_MS / 1000:.0f} s, so the process was ended ({took:.1f} s in all).")
            else:
                self._note(f"HTND-gui: the node stopped cleanly in {took:.1f} s.")
            self._set(STOPPED)
            return
        self._stopped_by_itself(code)

    def _stopped_by_itself(self, code: int | None) -> None:
        settings = self.settings()
        everything = list(self.lines)
        tail = logparse.important_lines(everything)
        uptime = int(time.monotonic() - self._started_mono)
        at = time.strftime("%H:%M")
        conflict = nodeargs.port_conflict(everything)
        if not self._ran_ok and conflict is not None:
            port = conflict or nodeargs.p2p_port(settings)
            self._fail(Failure("port_in_use", f"Port {port} is already in use.", "", tail, code, uptime, port=port, at=at))
            return
        kind = "crashed" if self._ran_ok else "start_failed"
        title = "The node program closed with an error." if self._ran_ok else "The node program stopped while starting."
        failure = Failure(kind, title, f"Exit code {code}.", tail, code, uptime, at=at)
        delay = self.policy.next_delay() if settings.auto_restart else None
        if delay is None:
            failure.gave_up = settings.auto_restart
            failure.tries = self.policy.limit
            self._fail(failure)
            return
        self.last_failure = failure
        self._left = delay
        self._set(RESTARTING)
        self._count_timer.start()
        self.countdown.emit(self._left, self.policy.attempts, self.policy.limit)

    def _fail(self, failure: Failure) -> None:
        self._poll_timer.stop()
        self.last_failure = failure
        self._set(FAILED)
        self.failed.emit(failure)

    def _count(self) -> None:
        self._left -= 1
        if self._left <= 0:
            self._count_timer.stop()
            self._set(STOPPED)
            self.start(by_user=False)
        else:
            self.countdown.emit(self._left, self.policy.attempts, self.policy.limit)

    def _tick(self) -> None:
        if self._busy:
            return
        if self.state not in (STARTING, RUNNING, EXTERNAL, STOPPING):
            return
        settings = self.settings()
        htnctl, server = settings.htnctl_exe(), self.rpc()
        self._busy = True
        run_in_background(lambda: ctl.poll(htnctl, server), self._poll_ok, self._poll_miss)

    def _poll_ok(self, data: ctl.PollData) -> None:
        self._busy = False
        self._misses = 0
        self._ran_ok = True
        self.last_poll = data
        if self.state == STARTING:
            self._set(RUNNING)
        self.polled.emit(data)

    def _poll_miss(self, error: Exception) -> None:
        self._busy = False
        self._misses += 1
        if self._proc is None and self.state in (EXTERNAL, STOPPING) and self._misses >= (1 if self.state == STOPPING else 3):
            self._poll_timer.stop()
            self.last_poll = None
            self._stop_requested = False
            self._set(STOPPED)  # The node we were watching has gone.
            return
        self.polled.emit(ctl.PollData(ok=False, error=str(error)))

    def _note(self, text: str) -> None:
        """A line from the app itself, shown in the Log among htnd's own."""
        self._on_line(self._generation, text)

    def _shutdown_refused(self, error: Exception) -> None:
        """The ShutDown request failed: the node is not answering yet, or runs with --saferpc."""
        if self._proc is not None and self._proc.poll() is None:
            pid, generation = self._proc.pid, self._generation
            self._note(f"HTND-gui: the stop request was refused ({error}). Sending an interrupt instead.")
            run_in_background(lambda: consolectl.send_ctrl_c(pid), lambda sent: self._interrupt_sent(generation, sent), lambda _: self._interrupt_sent(generation, False))
        elif self._proc is None:
            self._note(f"HTND-gui: the node did not accept the stop request ({error}).")
            self._stop_requested = False
            self._set(EXTERNAL)
            port = int(self.rpc().rpartition(":")[2])
            reason = _plain_reason(error)
            run_in_background(
                lambda: portowner.find_listener(port),
                lambda owner: self.stop_refused.emit(Refusal(reason, owner, port)),
                lambda _: self.stop_refused.emit(Refusal(reason, None, port)),
            )

    def end_external(self, owner: portowner.Owner, port: int) -> None:
        """End the program of a node the app did not start, after the user agreed."""
        if self.state != EXTERNAL:
            return
        self._note(f"HTND-gui: ending {owner.name or 'the program'} (process {owner.pid}) at the user's request.")
        self._stop_requested = True
        self._set(STOPPING)

        def finished(problem: str) -> None:
            if problem:
                self._note(f"HTND-gui: {problem}")
                self._stop_requested = False
                self._set(EXTERNAL)
                self.stop_refused.emit(Refusal(problem, None, port, ending_failed=True))
            # Otherwise the next poll finds the node gone and the state becomes stopped.

        run_in_background(lambda: portowner.end(owner, port), finished, lambda e: finished(str(e)))

    def _interrupt_sent(self, generation: int, sent: bool) -> None:
        if not sent and generation == self._generation and self._proc is not None and self._proc.poll() is None:
            self._note("HTND-gui: the interrupt could not be sent. Ending the process.")
            self._forced = True
            self._proc.kill()

    def _force(self, generation: int) -> None:
        if generation == self._generation and self._proc is not None and self._proc.poll() is None:
            self._forced = True
            self._proc.kill()
