"""How busy this PC is, and how much of that is htnd: processor, memory and disk.

Sampled on a background thread every couple of seconds. CPU figures need two readings to mean anything, so the
first sample of each is thrown away.
"""

import os
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

import psutil

DATA_SIZE_EVERY = 30.0  # Seconds. Adding up a big node's files takes a moment, and the figure moves slowly.
PID_LOOKUP_EVERY = 20.0


@dataclass(frozen=True)
class PcStats:
    cpu: float  # Whole PC, percent.
    node_cpu: float | None  # htnd's share of the whole PC, percent.
    ram_total: int  # Bytes, as are the rest.
    ram_used: int
    ram_available: int
    node_ram: int | None
    disk_label: str  # Such as "D:".
    disk_total: int
    disk_free: int
    data_bytes: int | None  # Size of the node's data folder.


def folder_size(folder: Path, seconds: float = 3.0) -> int | None:
    """Total size of the files under a folder, or None if it cannot be read in the time allowed."""
    total, stack, stop = 0, [str(folder)], time.monotonic() + seconds
    while stack:
        if time.monotonic() > stop:
            return None
        try:
            with os.scandir(stack.pop()) as entries:
                for entry in entries:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                        elif entry.is_file(follow_symlinks=False):
                            total += entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
        except OSError:
            continue
    return total


def _nearest_existing(path: Path) -> Path:
    while not path.exists() and path != path.parent:
        path = path.parent
    return path


def _mount_point(where: Path) -> str:
    """Linux: the place the folder's disk is attached to, such as "/" or "/home"."""
    resolved = where.resolve()
    try:
        mounts = [Path(part.mountpoint) for part in psutil.disk_partitions(all=False)]
    except (psutil.Error, OSError):
        return "/"
    inside = [mount for mount in mounts if mount == resolved or mount in resolved.parents]
    return str(max(inside, key=lambda mount: len(mount.parts))) if inside else "/"


def drive_space(folder: Path) -> tuple[str, int, int]:
    """The drive that holds a folder (which need not exist yet): its label such as "D:", its free bytes and its total bytes."""
    where = _nearest_existing(folder)
    usage = shutil.disk_usage(where)
    if where.anchor.rstrip("\\/"):
        return where.anchor.rstrip("\\/"), usage.free, usage.total  # Windows: "D:".
    return _mount_point(where), usage.free, usage.total


class Sampler:
    def __init__(self) -> None:
        psutil.cpu_percent(None)  # The first reading of a CPU counter is meaningless.
        self._node: tuple[int, psutil.Process] | None = None
        self._data: tuple[float, Path, int | None] | None = None
        self._cores = psutil.cpu_count() or 1

    def _node_process(self, pid: int | None) -> psutil.Process | None:
        if pid is None:
            self._node = None
            return None
        if self._node is None or self._node[0] != pid:
            try:
                process = psutil.Process(pid)
                process.cpu_percent(None)  # Primes it.
            except psutil.Error:
                self._node = None
                return None
            self._node = (pid, process)
        return self._node[1]

    def sample(self, node_pid: int | None, data_dir: Path) -> PcStats:
        memory = psutil.virtual_memory()
        node_cpu = node_ram = None
        process = self._node_process(node_pid)
        if process is not None:
            try:
                node_cpu = process.cpu_percent(None) / self._cores  # Of the whole PC, to compare with the PC's figure.
                node_ram = process.memory_info().rss
            except psutil.Error:
                self._node = None
        label, free, total = drive_space(data_dir)
        now = time.monotonic()
        if self._data is None or self._data[1] != data_dir or self._data[2] == 0 or now - self._data[0] > DATA_SIZE_EVERY:  # An empty count is redone: the folder may only just have been made.
            self._data = (now, data_dir, folder_size(data_dir) if data_dir.exists() else 0)
        return PcStats(
            cpu=psutil.cpu_percent(None),
            node_cpu=node_cpu,
            ram_total=memory.total,
            ram_used=memory.total - memory.available,
            ram_available=memory.available,
            node_ram=node_ram,
            disk_label=label,
            disk_total=total,
            disk_free=free,
            data_bytes=self._data[2],
        )


GB = 1024**3

SUGGEST_FROM_GB = 15  # Installed RAM, rounded to a whole GB. Below this there is no suggestion.
SUGGEST_CAP_GB = 16  # The most htnd picks for itself; more room buys very little.


def suggested_limit_gb(ram_total: int) -> int | None:
    """A safe soft memory limit for htnd, in whole GB: half the installed RAM, at most 16. None for a PC with less than
    about 16 GB, where a node is tight whatever the limit (the user's call: 4 GB is too little for it to run).

    The limit covers only htnd's main memory. Its caches (about 2.4 GB) and some overhead come on top, so on a 16 GB PC an
    8 GB limit means about 11 GB in use, which leaves room for Windows and other programs."""
    installed = round(ram_total / GB)  # psutil reports a little under the nominal size.
    if installed < SUGGEST_FROM_GB:
        return None
    return min(SUGGEST_CAP_GB, installed // 2)
