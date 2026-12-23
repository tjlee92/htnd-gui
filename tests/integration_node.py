"""Drives NodeManager against a real htnd. Run by hand, not by pytest:

    python tests/integration_node.py <folder holding htnd and htnctl (htnd.exe and htnctl.exe on Windows)> <empty working folder>

It only ever uses a devnet node with its own data folder and ports 52420/52421, so it cannot reach real
node data or real peers. It starts only processes of its own and ends only those.
"""

import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PySide6.QtCore import QCoreApplication

bin_dir = Path(sys.argv[1])
work = Path(sys.argv[2])
os.environ["HTND_GUI_HOME"] = str(work / "home")  # The app only runs the htnd it installed itself: put a copy there.

from htnd_gui import node, paths, system
from htnd_gui.system import EXE_SUFFIX as EXE  # noqa: E402
from htnd_gui.restart import RestartPolicy
from htnd_gui.settings import Settings

paths.managed_bin_dir().mkdir(parents=True, exist_ok=True)
for _name in (f"htnd{EXE}", f"htnctl{EXE}"):
    shutil.copy2(bin_dir / _name, paths.managed_bin_dir() / _name)
EXTRA = "--nodnsseed --listen=127.0.0.1:52421 --rpclisten=127.0.0.1:52420"

app = QCoreApplication([])


def make(name: str) -> Settings:
    data = work / name
    shutil.rmtree(data, ignore_errors=True)
    settings = Settings(data_dir=str(data), network="devnet", extra_args=EXTRA)
    return settings


def end_now(pid: int) -> None:
    """End a process at once, as a crash would."""
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True)
    else:
        os.kill(pid, 9)


def wait(condition, seconds: float, what: str) -> None:
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        if condition():
            return
        time.sleep(0.05)
    raise SystemExit(f"TIMED OUT waiting for: {what}")


def check(ok: bool, what: str) -> None:
    print(("PASS  " if ok else "FAIL  ") + what)
    if not ok:
        raise SystemExit(1)


def free_ports() -> None:
    for port in (52420, 52421):
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                raise SystemExit(f"port {port} is already in use; not running the test")


# --- 1. start, poll, clean stop ---
free_ports()
settings = make("data-a")
manager = node.NodeManager(lambda: settings, RestartPolicy(delays=(2, 3), stable_after=600))
states = []
manager.state_changed.connect(states.append)
manager.start()
wait(lambda: manager.state == node.RUNNING, 60, "RUNNING")
wait(lambda: manager.last_poll is not None and manager.last_poll.ok, 20, "first poll")
poll = manager.last_poll
check(poll.network_name == "hoosat-devnet" and poll.is_utxo_indexed, f"1. started and polled ({poll.server_version}, {poll.network_name}, utxo index {poll.is_utxo_indexed})")
check(len(manager.lines) > 5, f"1. log lines captured ({len(manager.lines)})")
t0 = time.time()
manager.stop()
wait(lambda: manager.state == node.STOPPED, 120, "STOPPED")
check(states[-2:] == [node.STOPPING, node.STOPPED], f"1. clean stop took {time.time() - t0:.1f}s, states {states}")
check(manager.last_failure is None, "1. a stop the user asked for is not a failure")
check(any("stopped cleanly in" in line for line in manager.lines), "1. the stop time is written to the log: " + [l for l in manager.lines if "HTND-gui:" in l][-1])

# --- 2. killed from outside: counts down, restarts ---
manager.start()
wait(lambda: manager.state == node.RUNNING, 60, "RUNNING (2)")
pid = manager._proc.pid
end_now(pid)
wait(lambda: manager.state == node.RESTARTING, 20, "RESTARTING")
counts = []
manager.countdown.connect(lambda left, n, limit: counts.append((left, n, limit)))
check(manager.last_failure.kind == "crashed", f"2. killed process seen as unexpected ({manager.last_failure.title})")
wait(lambda: manager.state == node.RUNNING, 60, "RUNNING after auto restart")
check(manager._proc.pid != pid, f"2. restarted with a new process (countdown ticks {counts})")
manager.stop()
wait(lambda: manager.state == node.STOPPED, 120, "STOPPED (2)")

# --- 3. gives up after the allowed tries ---
settings = make("data-b")
manager.policy = RestartPolicy(delays=(1, 1), stable_after=600)
manager.start()
for round_ in range(3):
    wait(lambda: manager.state == node.RUNNING, 60, f"RUNNING (3.{round_})")
    end_now(manager._proc.pid)
    wait(lambda: manager.state in (node.RESTARTING, node.FAILED), 20, f"reaction (3.{round_})")
    if manager.state == node.FAILED:
        break
check(manager.state == node.FAILED and manager.last_failure.gave_up, f"3. gave up after {manager.policy.attempts} tries")

# --- 4. auto restart switched off ---
settings = make("data-c")
settings.auto_restart = False
manager.policy = RestartPolicy(delays=(1,), stable_after=600)
manager.start()
wait(lambda: manager.state == node.RUNNING, 60, "RUNNING (4)")
end_now(manager._proc.pid)
wait(lambda: manager.state in (node.RESTARTING, node.FAILED), 20, "reaction (4)")
check(manager.state == node.FAILED and not manager.last_failure.gave_up, "4. no restart when the setting is off")

# --- 5. port already in use ---
free_ports()
settings = make("data-d")
blocker = socket.socket()
blocker.bind(("127.0.0.1", 52421))
blocker.listen()
manager.start()
wait(lambda: manager.state == node.FAILED, 60, "FAILED (port)")
blocker.close()
failure = manager.last_failure
check(failure.kind == "port_in_use" and failure.port == 52421, f"5. port in use recognised: {failure.title!r}")
print("      last lines:", *failure.lines[-3:], sep="\n        ")

# --- 6. a node the app did not start ---
free_ports()
settings = make("data-e")
outside = subprocess.Popen(
    [str(bin_dir / f"htnd{EXE}"), f"--appdir={settings.data_dir}", "--devnet", "--utxoindex", *EXTRA.split()],
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=system.HIDDEN,
)
try:
    time.sleep(8)
    manager.start()
    wait(lambda: manager.state == node.EXTERNAL, 30, "EXTERNAL")
    check(not manager.owns_process, "6. a running node is adopted, not started twice")
    wait(lambda: manager.last_poll is not None and manager.last_poll.ok, 20, "poll of external node")
    manager.stop()
    wait(lambda: manager.state == node.STOPPED, 60, "STOPPED (external)")
    wait(lambda: outside.poll() is not None, 30, "outside process exit")
    check(True, "6. an adopted node can be stopped from the app")
finally:
    if outside.poll() is None:
        outside.kill()

# --- 7. --saferpc refuses the RPC stop request: the app interrupts the node instead ---
free_ports()
manager.last_failure = None  # Left over from the earlier cases.
settings = make("data-f")
settings.extra_args = EXTRA + " --saferpc"
manager.start()
wait(lambda: manager.state == node.RUNNING, 60, "RUNNING (7)")
t0 = time.time()
manager.stop()
wait(lambda: manager.state == node.STOPPED, 60, "STOPPED (7)")
notes = [line for line in manager.lines if "HTND-gui:" in line]
check(any("refused" in line for line in notes) and any("stopped cleanly" in line for line in notes), f"7. --saferpc node stopped cleanly through an interrupt in {time.time() - t0:.1f}s")
check(any("Received signal (interrupt)" in line for line in manager.lines), "7. htnd logged the interrupt")
check(manager.last_failure is None, "7. not counted as a failure")

# --- 8. a stop that overruns its window is ended at once, and is still not a failure ---
free_ports()
manager.last_failure = None
settings = make("data-g")
node.FORCE_STOP_AFTER_MS = 30
manager.start()
wait(lambda: manager.state == node.RUNNING, 60, "RUNNING (8)")
manager.stop()
wait(lambda: manager.state == node.STOPPED, 60, "STOPPED (8)")
node.FORCE_STOP_AFTER_MS = 20_000
check(any("so the process was ended" in line for line in manager.lines), "8. overrunning stop was ended: " + [l for l in manager.lines if "HTND-gui:" in l][-1])
check(manager.last_failure is None and manager.state == node.STOPPED, "8. a forced stop the user asked for is not a failure")
# The data folder must still open after the forced end (write-ahead log recovery).
manager.start()
wait(lambda: manager.state == node.RUNNING, 60, "RUNNING after forced end (8)")
check(manager.state == node.RUNNING, "8. the same data folder starts again after a forced end")
manager.stop()
wait(lambda: manager.state == node.STOPPED, 60, "STOPPED (8b)")

# --- 9. a node the app did not start, running with --saferpc: Stop used to do nothing at all ---
free_ports()
manager.last_failure = None
settings = make("data-h")
settings.extra_args = EXTRA + " --saferpc"
outside = subprocess.Popen(
    [str(bin_dir / f"htnd{EXE}"), f"--appdir={settings.data_dir}", "--devnet", "--utxoindex", *settings.extra_args.split()],
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=system.HIDDEN,
)
refusals = []
manager.stop_refused.connect(refusals.append)
try:
    time.sleep(8)
    manager.start()
    wait(lambda: manager.state == node.EXTERNAL, 30, "EXTERNAL (9)")
    manager.stop()
    wait(lambda: len(refusals) == 1, 30, "refusal reported")
    refusal = refusals[0]
    check(manager.state == node.EXTERNAL and outside.poll() is None, "9. the refused stop leaves the node running, and says so")
    check("--saferpc" in refusal.reason, f"9. the reason is given in plain words: {refusal.reason!r}")
    check(refusal.owner is not None and refusal.owner.pid == outside.pid, f"9. the program on the port is identified: {refusal.owner}")
    manager.end_external(refusal.owner, refusal.port)
    wait(lambda: manager.state == node.STOPPED, 30, "STOPPED (9)")
    wait(lambda: outside.poll() is not None, 10, "outside process gone (9)")
    check(True, "9. after the user agrees, the node is ended and the app shows it stopped")
finally:
    if outside.poll() is None:
        outside.kill()

# --- 10. the memory limit reaches htnd as GOMEMLIMIT ---
free_ports()
manager.last_failure = None
settings = make("data-i")
manager.start()
wait(lambda: manager.state == node.RUNNING, 60, "RUNNING (10a)")
wait(lambda: manager.memory_limit_mb is not None, 10, "memory line (10a)")
automatic = manager.memory_limit_mb
manager.stop()
wait(lambda: manager.state == node.STOPPED, 60, "STOPPED (10a)")
settings = make("data-i")
settings.memory_limit_gb = 3.0
manager.start()
wait(lambda: manager.state == node.RUNNING, 60, "RUNNING (10b)")
wait(lambda: manager.memory_limit_mb is not None, 10, "memory line (10b)")
check(manager.memory_limit_mb == 3072, f"10. a 3 GB limit is what htnd reports ({manager.memory_limit_mb} MB), against its own automatic {automatic} MB")
manager.stop()
wait(lambda: manager.state == node.STOPPED, 60, "STOPPED (10b)")

print("ALL PASSED")
