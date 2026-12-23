"""Which htnd version is in the folder, and whether a release is newer.

The version is asked of htnd.exe itself (`htnd.exe --version`, a local call that prints the version and exits), so it is right
for programs the app did not install. It is given a throw-away `--appdir`, so nothing of the node's data is touched.
"""

import re
import subprocess
import sys
import tempfile
from pathlib import Path

_HIDDEN = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
_REPORTED = re.compile(r"htnd version v?(\d+(?:\.\d+)*)", re.IGNORECASE)


def installed_version(exe: Path) -> str:
    """The version htnd.exe reports, as a release tag such as "v2.19.3". Empty if it cannot be told."""
    try:
        with tempfile.TemporaryDirectory(prefix="htnd-gui-version-", ignore_cleanup_errors=True) as appdir:
            done = subprocess.run(
                [str(exe), "--version", f"--appdir={appdir}"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                stdin=subprocess.DEVNULL,
                timeout=20,
                creationflags=_HIDDEN,
                cwd=exe.parent,
                check=False,
            )
    except (OSError, subprocess.SubprocessError):
        return ""
    found = _REPORTED.findall((done.stdout or "") + "\n" + (done.stderr or ""))
    return f"v{found[-1]}" if found else ""


def _numbers(tag: str) -> tuple[int, ...] | None:
    try:
        return tuple(int(part) for part in tag.strip().lstrip("vV").split("."))
    except ValueError:
        return None


def is_newer(latest: str, installed: str) -> bool:
    """True if release `latest` should be offered to someone who has `installed`. When either cannot be read as a number
    the two are only compared for a difference. A copy newer than the latest release is not offered a downgrade."""
    if not installed:
        return False
    a, b = _numbers(latest), _numbers(installed)
    if a is None or b is None:
        return latest.strip().lstrip("vV") != installed.strip().lstrip("vV")
    return a > b
