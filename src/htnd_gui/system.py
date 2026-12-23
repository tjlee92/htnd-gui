"""What differs between Windows and Linux, in one place: program names, which release file to download, how
a process is started hidden and stopped, how a folder is opened, and a few words for the screen."""

import os
import platform
import signal
import subprocess
import sys
from pathlib import Path

IS_WINDOWS = sys.platform == "win32"
EXE_SUFFIX = ".exe" if IS_WINDOWS else ""
HTND = "htnd" + EXE_SUFFIX
HTNCTL = "htnctl" + EXE_SUFFIX
HIDDEN = subprocess.CREATE_NO_WINDOW if IS_WINDOWS else 0  # Windows: no console window for a helper program.
# The default data folder. On Linux the program is called plain "htnd", so the folder cannot be.
DATA_FOLDER = "htnd" if IS_WINDOWS else "htnd-data"
END_HINT = "end htnd in Task Manager" if IS_WINDOWS else "end htnd with your system monitor or the kill command"
SYSTEM_NAME = "Windows" if IS_WINDOWS else "the system"


def release_markers() -> tuple[str, str]:
    """The two words that mark this PC's file in a release's list, such as ("linux", "aarch64"). The second is
    empty if this kind of processor has no release."""
    if IS_WINDOWS:
        return "windows", "amd64"
    machine = platform.machine().lower()
    if machine in ("x86_64", "amd64"):
        return "linux", "amd64"
    if machine in ("aarch64", "arm64"):
        return "linux", "aarch64"
    return "linux", ""


def release_label() -> str:
    """For messages: "Windows", "Linux (amd64)"."""
    name, arch = release_markers()
    return "Windows" if IS_WINDOWS else f"{name.capitalize()} ({arch or platform.machine()})"


def make_runnable(path: Path) -> None:
    """Linux needs the file marked as a program. Windows has no such mark."""
    if not IS_WINDOWS:
        path.chmod(path.stat().st_mode | 0o111)


def spawn_options() -> dict:
    """Extra arguments for starting the node.

    Windows: htnd gets a console of its own, hidden from the start, and a process group of its own. That lets the
    app send it an interrupt when the RPC stop request is refused (--saferpc), which it cannot do to a program
    without one. Linux: a session of its own, so a signal meant for the app's terminal does not reach the node."""
    if IS_WINDOWS:
        hidden = subprocess.STARTUPINFO()
        hidden.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        hidden.wShowWindow = 0  # SW_HIDE
        return {"creationflags": subprocess.CREATE_NEW_CONSOLE | subprocess.CREATE_NEW_PROCESS_GROUP, "startupinfo": hidden}
    return {"start_new_session": True}


def interrupt(pid: int) -> bool:
    """Linux: ask the node to stop the way Ctrl+C does. True if the signal was sent."""
    try:
        os.kill(pid, signal.SIGINT)
    except OSError:
        return False
    return True


def open_folder(folder: Path) -> None:
    if IS_WINDOWS:
        os.startfile(folder)  # Opens it in Explorer.
        return
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices

    QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))


def folder_text(folder: Path) -> str:
    """A folder for the screen, with a place after each separator where the line may wrap."""
    separator = "\\" if IS_WINDOWS else "/"
    text = str(folder).rstrip(separator) + separator
    return text.replace(separator, separator + "\u200b")
