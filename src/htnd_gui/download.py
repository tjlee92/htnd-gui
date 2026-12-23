"""Gets htnd from the official GitHub releases.

GitHub publishes a SHA-256 for every release file. Checking it catches a damaged download. It does not
protect against a compromised GitHub account: the releases themselves are not signed.
"""

import hashlib
import json
import os
import urllib.error
import urllib.request
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from htnd_gui import system

LATEST = "https://api.github.com/repos/HoosatNetwork/HTND/releases/latest"
AGENT = "HTND-gui"  # Says nothing about who is running it.
WANTED = (system.HTND, system.HTNCTL)  # The node cannot run without these; the zip holds more, which are installed too.
PROTECTED_PREFIX = "htnd-gui"  # Files of this app (the exe, the settings) are never overwritten by the zip.
CHUNK = 256 * 1024


class DownloadError(Exception):
    """A readable message, fit to show on screen."""


@dataclass(frozen=True)
class Release:
    tag: str
    name: str
    url: str
    size: int
    sha256: str


def _open(url: str, timeout: int = 30):
    request = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "application/vnd.github+json"})
    try:
        return urllib.request.urlopen(request, timeout=timeout)
    except urllib.error.HTTPError as error:
        raise DownloadError(f"GitHub answered with an error ({error.code}).") from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise DownloadError("GitHub could not be reached. Check the internet connection.") from None


def pick_asset(release: dict) -> Release:
    """This system's download among a release's files: Windows amd64, Linux amd64 or Linux aarch64."""
    markers = system.release_markers()
    for asset in release.get("assets", []) if markers[1] else []:
        name = str(asset.get("name", ""))
        if name.lower().endswith(".zip") and all(marker in name.lower() for marker in markers):
            digest = str(asset.get("digest") or "")
            if not digest.startswith("sha256:"):
                raise DownloadError("GitHub did not publish a checksum for this download, so it was not used.")
            return Release(
                tag=str(release.get("tag_name", "")),
                name=name,
                url=str(asset.get("browser_download_url", "")),
                size=int(asset.get("size") or 0),
                sha256=digest.split(":", 1)[1].lower(),
            )
    raise DownloadError(f"The latest release has no download for {system.release_label()}.")


def latest_release() -> Release:
    with _open(LATEST) as response:
        try:
            return pick_asset(json.load(response))
        except ValueError:
            raise DownloadError("GitHub's answer could not be read.") from None


def download(
    release: Release,
    target: Path,
    on_progress: Callable[[int, int], None] = lambda done, total: None,
    cancelled: Callable[[], bool] = lambda: False,
) -> None:
    """Download the zip to `target` and check its SHA-256. A bad or cancelled download leaves no file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(target.suffix + ".part")
    digest = hashlib.sha256()
    done = 0
    try:
        with _open(release.url, timeout=60) as response, partial.open("wb") as out:
            total = int(response.headers.get("Content-Length") or release.size or 0)
            while chunk := response.read(CHUNK):
                if cancelled():
                    raise DownloadError("The download was cancelled.")
                out.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                on_progress(done, total)
        if digest.hexdigest() != release.sha256:
            raise DownloadError("The download does not match the checksum GitHub published, so it was discarded.")
        os.replace(partial, target)
    except OSError as error:
        raise DownloadError(f"The file could not be saved: {error.strerror}") from None
    finally:
        partial.unlink(missing_ok=True)


def _entries(archive: zipfile.ZipFile) -> dict[str, zipfile.ZipInfo]:
    """The files in a release zip by lower-case file name, wherever they sit in it. Refuses a name that would overwrite
    this app's own files, a repeated name, and a zip without htnd.exe or htnctl.exe."""
    found: dict[str, zipfile.ZipInfo] = {}
    for entry in archive.infolist():
        if entry.is_dir():
            continue
        name = Path(entry.filename).name.lower()  # Only the file name is used: nothing can land elsewhere.
        if not name or name.startswith(PROTECTED_PREFIX):
            raise DownloadError(f"The download contains a file that cannot be installed ({name or entry.filename}).")
        if name in found:
            raise DownloadError(f"The download contains {name} more than once.")
        found[name] = entry
    missing = [name for name in WANTED if name not in found]
    if missing:
        raise DownloadError(f"The download does not contain {' or '.join(missing)}.")
    return found


def install(zip_file: Path, bin_dir: Path) -> dict[str, str]:
    """Take every file out of the zip, wherever it sits inside it, into one folder under its lower-case name.

    htnd and htnctl must be there. Returns the SHA-256 of each file as written. Everything is written under
    a temporary name first and moved into place only when all of it is written, so a download that cannot be read
    to the end changes nothing. A program that is running cannot be replaced; that stops the install with its name."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    hashes: dict[str, str] = {}
    staged: list[tuple[Path, Path]] = []
    try:
        with zipfile.ZipFile(zip_file) as archive:
            found = _entries(archive)
            for name in sorted(found):
                final = bin_dir / name
                if final.is_file():
                    try:
                        final.open("r+b").close()  # Windows and Linux refuse this for a program that is running.
                    except OSError:
                        raise DownloadError(f"{name} is in use, so nothing was installed. Close the program that is running it and try again.") from None
            for name, entry in sorted(found.items()):
                temporary = bin_dir / (name + ".new")
                staged.append((temporary, bin_dir / name))
                digest = hashlib.sha256()
                with archive.open(entry) as source, temporary.open("wb") as out:
                    while chunk := source.read(CHUNK):
                        out.write(chunk)
                        digest.update(chunk)
                hashes[name] = digest.hexdigest()
                system.make_runnable(temporary)
            for temporary, final in staged:
                try:
                    os.replace(temporary, final)
                except OSError as error:
                    raise DownloadError(f"{final.name} could not be replaced: {error.strerror}. Is it running?") from None
    except zipfile.BadZipFile:
        raise DownloadError("The download is not a valid zip file.") from None
    except OSError as error:
        raise DownloadError(f"htnd could not be installed: {error.strerror}") from None
    finally:
        for temporary, _ in staged:
            temporary.unlink(missing_ok=True)
    return hashes
