"""Sends an interrupt to a node the app started, for a node that refuses the RPC stop request (--saferpc).

htnd runs in a console window that is hidden from the start, in a process group of its own. Windows only
delivers console signals to processes that share a console, so this attaches to the node's console for a
moment, sends Ctrl+Break to that group, and lets go again. Ctrl+Break rather than Ctrl+C because a program
can be started with Ctrl+C switched off, and that setting is inherited. Go, which htnd is written in, treats
both as an interrupt. It is the same clean shutdown as the RPC request, and can take as long.
"""

import ctypes
import subprocess
import sys
import time
from pathlib import Path

from htnd_gui import system

_SRC = Path(__file__).resolve().parents[1]
CTRL_BREAK_EVENT = 1


def _send(pid: int) -> bool:
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.FreeConsole()  # A process has at most one console. A GUI program has none, so this does nothing.
    if not kernel.AttachConsole(pid):
        return False
    try:
        kernel.SetConsoleCtrlHandler(None, True)  # The app must not take the signal itself.
        sent = bool(kernel.GenerateConsoleCtrlEvent(CTRL_BREAK_EVENT, pid))  # To the node's process group.
        time.sleep(0.3)  # Let it be delivered before the console is let go.
    finally:
        kernel.SetConsoleCtrlHandler(None, False)
        kernel.FreeConsole()
    return sent


def send_ctrl_c(pid: int) -> bool:
    """True if the interrupt was sent. Whether the node then stops is for the caller to watch."""
    if not system.IS_WINDOWS:
        return system.interrupt(pid)
    if getattr(sys, "frozen", False):
        return _send(pid)  # The built app has no console of its own, so it can borrow the node's.
    # Run from source, the app usually has a console, which would stop it from borrowing the node's. A short
    # helper process has none.
    code = f"import sys; sys.path.insert(0, {str(_SRC)!r}); from htnd_gui.consolectl import _send; sys.exit(0 if _send({pid}) else 1)"
    try:
        done = subprocess.run([sys.executable, "-c", code], creationflags=system.HIDDEN, timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0
