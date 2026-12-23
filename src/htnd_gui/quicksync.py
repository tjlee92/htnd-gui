"""Quick sync: replace the node's database with a recent copy from HOOSATWORLD, instead of syncing from the network.

Only htnd's database folder is ever touched: <Data folder>\\<network>\\datadir2. Everything that can fail is checked
before it is deleted. The copy is unpacked beside it under another name and takes its place only after its SHA-256
matches the one the server publishes, so htnd never opens a half-unpacked database.

The SHA-256 comes from the same server as the copy. It catches a damaged download, not a server that was tampered with.
"""

import gzip
import hashlib
import http.client
import json
import ntpath
import os
import shutil
import tarfile
import threading
import time
import urllib.error
import urllib.request
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from htnd_gui import sysstats

AGENT = "HTND-gui"  # Says nothing about who is running it.
DATABASE = "datadir2"  # htnd's name for its database folder, inside the network's folder.
NETWORK = "mainnet"  # The copy is of this network only.
OLD_AFTER_S = 24 * 3600  # Data older than this is worth replacing with a copy.
SPACE_FACTOR = 2.0  # Free space needed, as a multiple of the download: the copy unpacks to about 1.4 times its size, and the rest is room to grow.
UNPACKED_LIMIT = 6  # Unpacking stops at this multiple of the download's size.
CHUNK = 1024 * 1024
STAGING = ".quicksync-new"  # Added to the database folder's name while the copy is unpacked. Names no user would pick,
TRASH = ".quicksync-removing"  # because folders with these names are deleted without asking.

CHECKING, REMOVING, DOWNLOADING, VERIFYING, STARTING = range(5)
STEPS = ("Checking", "Removing old data", "Downloading and unpacking", "Verifying", "Starting the node")


class QuickSyncError(Exception):
    """A readable message, fit to show on screen. `data_removed` says whether the node's old data is already gone."""

    data_removed = False


class Cancelled(Exception):
    data_removed = False


@dataclass(frozen=True)
class Snapshot:
    created: float  # Seconds since 1970.
    size: int  # Bytes to download.
    sha256: str


@dataclass(frozen=True)
class LocalData:
    size: int
    newest: float  # When the newest file was last changed.


def parse_metadata(body: object) -> Snapshot:
    try:
        created = datetime.fromisoformat(body["created"]).timestamp()
        size = int(body["size_bytes"])
        sha256 = str(body["sha256"]).lower()
        if size <= 0 or len(sha256) != 64 or int(sha256, 16) < 0:
            raise ValueError
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        raise QuickSyncError("The Quick sync server's description of the copy could not be read.") from None
    return Snapshot(created, size, sha256)


@dataclass(frozen=True)
class Source:
    """Where the copy comes from."""

    metadata_url: str = "https://quicksync.hoosatworld.net/metadata.json"
    archive_url: str = "https://quicksync.hoosatworld.net/archive.tar.gz"

    def _open(self, url: str, method: str = "GET", timeout: float = 30):
        request = urllib.request.Request(url, method=method, headers={"User-Agent": AGENT})
        try:
            return urllib.request.urlopen(request, timeout=timeout)
        except urllib.error.HTTPError as error:
            raise QuickSyncError(f"The Quick sync server answered with an error ({error.code}).") from None
        except (urllib.error.URLError, http.client.HTTPException, OSError):
            raise QuickSyncError("The Quick sync server could not be reached. Check the internet connection.") from None

    def snapshot(self, timeout: float = 15) -> Snapshot:
        """What the server offers now. The size it describes must be the size of the file it serves."""
        with self._open(self.metadata_url, timeout=timeout) as response:
            try:
                body = json.loads(response.read(64 * 1024))
            except (ValueError, http.client.HTTPException, OSError):
                raise QuickSyncError("The Quick sync server's description of the copy could not be read.") from None
        snapshot = parse_metadata(body)
        with self._open(self.archive_url, "HEAD", timeout) as response:
            length = int(response.headers.get("Content-Length") or 0)
        if length != snapshot.size:
            raise QuickSyncError("The copy on the Quick sync server is being updated. Try again in a few minutes.")
        return snapshot

    def open_archive(self):
        return self._open(self.archive_url)


# ---- what is on this PC ----

def database_dir(data_folder: Path, network_folder: str) -> Path:
    return data_folder / network_folder / DATABASE


def local_data(database: Path) -> LocalData | None:
    """The size and age of the node's database, or None if there is none."""
    size, newest, files, stack = 0, 0.0, 0, [str(database)]
    while stack:
        try:
            with os.scandir(stack.pop()) as entries:
                for entry in entries:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                        elif entry.is_file(follow_symlinks=False):
                            found = os.stat(entry.path)  # Not entry.stat(): Windows keeps a stale time in the folder's listing.
                            size, newest, files = size + found.st_size, max(newest, found.st_mtime), files + 1
                    except OSError:
                        continue
        except OSError:
            continue
    return LocalData(size, newest) if files else None


def offer_reason(local: LocalData | None, snapshot: Snapshot, now: float) -> str:
    """Whether to offer Quick sync before a start: "none" (no node data), "old", or "" for no offer."""
    if local is None:
        return "none"
    if now - local.newest <= OLD_AFTER_S or snapshot.created <= local.newest:
        return ""
    return "old"


def space_needed(size: int) -> int:
    return int(size * SPACE_FACTOR)


_clearing = threading.Lock()  # The clean-up at launch must not still be deleting while a new copy is written.


def remove_leftovers(database: Path) -> None:
    """Delete what an interrupted Quick sync left behind."""
    with _clearing:
        for suffix in (STAGING, TRASH):
            shutil.rmtree(database.with_name(database.name + suffix), ignore_errors=True)


# ---- the download ----

class _HashingReader:
    """Reads the download, working out its SHA-256 and counting it as it goes."""

    def __init__(self, response, cancelled: Callable[[], bool], on_bytes: Callable[[int], None]) -> None:
        self.response = response
        self.cancelled = cancelled
        self.on_bytes = on_bytes
        self.digest = hashlib.sha256()
        self.done = 0

    def read(self, amount: int = -1) -> bytes:
        if self.cancelled():
            raise Cancelled()
        try:
            data = self.response.read(amount if amount >= 0 else CHUNK)
        except (OSError, http.client.HTTPException):
            raise QuickSyncError("The connection was lost during the download.") from None
        self.digest.update(data)
        self.done += len(data)
        self.on_bytes(self.done)
        return data


def _inside(member: tarfile.TarInfo, wanted: tuple[str, str]) -> list[str] | None:
    """Where a file in the archive goes, as path parts inside the database folder; None if it is not part of it.

    The archive holds datadir/<network>/datadir2/... Anything that could write elsewhere refuses the whole archive.
    """
    parts = [part for part in member.name.split("/") if part not in ("", ".")]
    unsafe = member.name.startswith("/") or any(p == ".." or "\\" in p or ":" in p or ntpath.isreserved(p) for p in parts)
    if unsafe or not (member.isfile() or member.isdir()):  # Links and devices are never needed.
        raise QuickSyncError("The downloaded copy contains a file that is not allowed, so it was discarded.")
    if tuple(parts[1:3]) != wanted:
        return None
    return parts[3:] or None


def _unpack(stream: _HashingReader, staging: Path, wanted: tuple[str, str], limit: int) -> int:
    """Unpack the stream into `staging` as it arrives. Returns how many files were written."""
    staging.mkdir(parents=True, exist_ok=True)
    files = written = 0
    with gzip.GzipFile(fileobj=stream, mode="rb") as unzipped, tarfile.open(fileobj=unzipped, mode="r|") as archive:
        for member in archive:
            relative = _inside(member, wanted)
            if relative is None:
                continue
            target = staging.joinpath(*relative)
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.extractfile(member) as source, target.open("wb") as out:
                while chunk := source.read(CHUNK):
                    written += len(chunk)
                    if written > limit:
                        raise QuickSyncError("The downloaded copy unpacks to far more than expected, so it was discarded.")
                    out.write(chunk)
            files += 1
        while unzipped.read(CHUNK):  # To the very end, which is where gzip's own check is.
            pass
    return files


def _download(snapshot: Snapshot, source: Source, staging: Path, wanted: tuple[str, str], on_progress, cancelled) -> str:
    """Download and unpack one copy. Returns the SHA-256 of what was downloaded."""
    with source.open_archive() as response:
        length = int(response.headers.get("Content-Length") or 0)
        if length and length != snapshot.size:
            raise QuickSyncError("The copy on the server changed during the download.")
        reader = _HashingReader(response, cancelled, lambda done: on_progress(done, snapshot.size))
        try:
            files = _unpack(reader, staging, wanted, snapshot.size * UNPACKED_LIMIT)
            while reader.read(CHUNK):
                pass
        except (EOFError, zlib.error, gzip.BadGzipFile, tarfile.TarError):
            raise QuickSyncError("The download is damaged or incomplete.") from None
    if reader.done != snapshot.size:
        raise QuickSyncError("The download stopped before it was complete.")
    if not files:
        raise QuickSyncError("The downloaded copy does not contain node data for this network.")
    return reader.digest.hexdigest()


def _check_space(database: Path, snapshot: Snapshot, local: LocalData | None) -> None:
    drive, free, _ = sysstats.drive_space(database)
    need = space_needed(snapshot.size)
    if free + (local.size if local else 0) < need:
        raise QuickSyncError(f"There is not enough free space on drive {drive}: {need / 1024**3:.1f} GB is needed.")


def replace_database(
    database: Path,
    source: Source,
    preflight: Callable[[], str] = lambda: "",
    on_step: Callable[[int], None] = lambda step: None,
    on_snapshot: Callable[[Snapshot], None] = lambda snapshot: None,
    on_progress: Callable[[int, int], None] = lambda done, total: None,
    cancelled: Callable[[], bool] = lambda: False,
) -> None:
    """Delete the database and put a freshly downloaded copy in its place. Blocks; call it off the main thread.

    `preflight` returns why this must not be done, or "". Raises QuickSyncError or Cancelled, both of which say whether
    the old data was already removed. If the server's copy changes during the download, it starts over once.
    """
    staging, trash = database.with_name(database.name + STAGING), database.with_name(database.name + TRASH)
    wanted = (database.parent.name, database.name)
    removed = False
    try:
        on_step(CHECKING)
        if problem := preflight():
            raise QuickSyncError(problem)
        if database.is_symlink() or database.is_junction():
            raise QuickSyncError("The node data folder is a link to another folder, which Quick sync cannot replace.")
        database.parent.mkdir(parents=True, exist_ok=True)
        remove_leftovers(database)
        snapshot = source.snapshot()
        on_snapshot(snapshot)
        _check_space(database, snapshot, local_data(database))
        if cancelled():
            raise Cancelled()

        on_step(REMOVING)
        if database.exists():
            try:
                os.rename(database, trash)  # Windows refuses this while any program has a file in the folder open.
            except OSError:
                raise QuickSyncError("The node data is in use by another program. Close any other node that uses it.") from None
            removed = True
            shutil.rmtree(trash)

        for attempt in (1, 2):
            on_step(DOWNLOADING)
            failure = digest = None
            try:
                digest = _download(snapshot, source, staging, wanted, on_progress, cancelled)
                on_step(VERIFYING)
            except QuickSyncError as error:
                failure = error
            if digest == snapshot.sha256:
                break
            try:
                latest = source.snapshot()
            except QuickSyncError:
                latest = None
            if latest and digest == latest.sha256:
                break  # The newer copy arrived, whole.
            shutil.rmtree(staging, ignore_errors=True)
            if attempt == 1 and latest and latest.sha256 != snapshot.sha256:
                snapshot = latest
                on_snapshot(snapshot)
                _check_space(database, snapshot, None)
                continue
            raise failure or QuickSyncError("The downloaded copy failed verification, so it was discarded.")

        if cancelled():
            raise Cancelled()
        on_step(STARTING)
        os.rename(staging, database)
    except (QuickSyncError, Cancelled) as error:
        shutil.rmtree(staging, ignore_errors=True)
        error.data_removed = removed
        raise
    except OSError as error:
        shutil.rmtree(staging, ignore_errors=True)
        failed = QuickSyncError(f"The node data could not be written: {error.strerror or error}.")
        failed.data_removed = removed
        raise failed from None


# ---- words for the screen ----

def _day(moment: float, now: float) -> tuple[str, datetime]:
    """"today", "yesterday" or "" (an earlier day), and the local time."""
    then, today = datetime.fromtimestamp(moment), datetime.fromtimestamp(now).date()
    if then.date() == today:
        return "today", then
    if then.date() == today - timedelta(days=1):
        return "yesterday", then
    return "", then


def clock_text(then: datetime) -> str:
    """Such as "1:39 PM". Written out here because strftime's AM and PM follow the language of the PC."""
    return f"{then.hour % 12 or 12}:{then.minute:02d} {'AM' if then.hour < 12 else 'PM'}"


def made_text(created: float, now: float | None = None) -> str:
    """Such as "today at 1:39 PM" in the PC's own time zone, for the middle of a sentence."""
    day, then = _day(created, now or time.time())
    return f"{day or f'on {then:%B} {then.day}'} at {clock_text(then)}"


def made_short(created: float, now: float | None = None) -> str:
    """Such as "Today 1:39 PM" in the PC's own time zone, for a card."""
    day, then = _day(created, now or time.time())
    return f"{day.capitalize() or f'{then:%b} {then.day}'} {clock_text(then)}"


def age_text(seconds: float) -> str:
    days = max(1, int(seconds // 86400))
    return "1 day ago" if days == 1 else f"{days} days ago"
