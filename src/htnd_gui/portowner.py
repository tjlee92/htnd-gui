"""Finds, and if the user agrees ends, the program that is listening on the node's RPC port.

Needed only for a node the app did not start that refuses the stop request (--saferpc). The app cannot
send it an interrupt, because that has to come from the console it runs in.
"""

from dataclasses import dataclass

import psutil


@dataclass(frozen=True)
class Owner:
    pid: int
    name: str


def find_listener(port: int) -> Owner | None:
    """The process listening on this TCP port on this PC, or None if it can't be found."""
    try:
        connections = psutil.net_connections(kind="tcp")
    except (psutil.Error, OSError):
        return None
    for connection in connections:
        if connection.status == psutil.CONN_LISTEN and connection.laddr and connection.laddr.port == port and connection.pid:
            try:
                return Owner(connection.pid, psutil.Process(connection.pid).name())
            except psutil.Error:
                return Owner(connection.pid, "")
    return None


def end(owner: Owner, port: int) -> str:
    """Ends the process at once. Returns an empty string, or why it could not be done.

    Checked again first: the program that listens on the port now must be the one the user was shown, in case
    the earlier one has gone and its number was given to another program.
    """
    current = find_listener(port)
    if current is None:
        return ""  # Already gone.
    if current.pid != owner.pid:
        return "The program on that port has changed, so nothing was ended."
    try:
        psutil.Process(owner.pid).kill()
    except psutil.NoSuchProcess:
        return ""
    except psutil.AccessDenied:
        return "The system did not allow HTND-gui to end it. It may belong to another user or run as administrator."
    except psutil.Error as error:
        return f"It could not be ended: {error}"
    return ""
