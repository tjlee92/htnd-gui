"""The app's settings, kept as a small JSON file next to the exe."""

import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from htnd_gui import paths, system


CLOSE_ACTIONS = ("ask", "tray", "exit")

# Peers a mainnet node connects to at startup, besides the ones it finds itself. They are the starting text of the
# launch parameters, so the user can see them and delete them. nodeargs leaves them out on other networks.
DEFAULT_PEERS = (
    "82.26.198.213:42421",
    "104.237.1.174:42421",
    "89.171.13.82:42421",
    "190.2.145.93:42421",
    "104.234.167.214:42421",
    "167.104.166.173:42421",
)
DEFAULT_ARGS = " ".join(f"-a {peer}" for peer in DEFAULT_PEERS)


@dataclass
class Settings:
    data_dir: str = ""  # Empty means the default folder next to the exe.
    network: str = "mainnet"  # "mainnet" or "testnet". "devnet" is for tests and is not offered.
    start_on_launch: bool = False  # Opening the app does not start the node unless the user asks for that.
    auto_restart: bool = True
    extra_args: str = ""
    htnd_version: str = ""  # What htnd in the app's folder reports, as a release tag ("v2.19.3"); see version.py.
    window_width: int = 0  # The size the window had when the user last resized it; 0 means the default size.
    window_height: int = 0
    update_dismissed: str = ""  # The release whose "update available" strip the user dismissed; a newer one shows it again.
    setup_done: bool = False
    theme: str = "amber"  # One of the keys in ui/theme.py.
    memory_limit_gb: float = 0.0  # A soft limit for htnd, passed as GOMEMLIMIT. 0 leaves it to htnd, which sets its own.
    disk_warn_gb: float = 0.0  # Warn when the node's data is larger than this. 0 is off. htnd cannot cap its own size.
    offer_quick_sync: bool = True  # Before a start with no node data, or data over a day old.
    close_action: str = "ask"  # What the window's X does while a node runs: "ask", "tray" (keep it running) or "exit" (stop it).
    version: int = 3  # Of this file's layout. Version 1 had "start on launch" on by default; version 3 added the default peers.

    def data_folder(self) -> Path:
        return Path(self.data_dir) if self.data_dir else paths.default_data_dir()

    def htnd_exe(self) -> Path:
        """The htnd.exe beside the app. Whatever is there is run, whoever put it there."""
        return paths.managed_bin_dir() / system.HTND

    def htnctl_exe(self) -> Path:
        """htnctl is expected beside htnd, as it is in the official download."""
        return self.htnd_exe().with_name(system.HTNCTL)


def load(file: Path | None = None) -> Settings:
    file = file or paths.settings_file()
    # A Settings() made in code has no launch parameters; the app's own start, with no file yet, has the default peers.
    try:
        raw = json.loads(file.read_text(encoding="utf-8-sig"))  # Tolerates the BOM some editors add.
    except (OSError, ValueError):
        return Settings(extra_args=DEFAULT_ARGS)
    if not isinstance(raw, dict):
        return Settings(extra_args=DEFAULT_ARGS)
    known = {f.name: f for f in fields(Settings)}
    values = {}
    for name, value in raw.items():
        field = known.get(name)
        if field is None:
            continue
        expected = type(getattr(Settings(), name))
        if expected is float and isinstance(value, int) and not isinstance(value, bool):
            value = float(value)  # JSON writes 8.0 as 8 in some editors.
        if isinstance(value, expected):
            values[name] = value
    if values.get("close_action") not in CLOSE_ACTIONS:
        values.pop("close_action", None)
    if values.get("version", 1) < 2:
        # Earlier builds turned "start on launch" on for everyone and saved it. It is switched off once, because
        # opening the app should not start a node. It can be turned on again in Settings, and then stays on.
        values["start_on_launch"] = False
        values["version"] = 2
    if values.get("version", 1) < 3:
        # Launch parameters the user left empty get the default peers once. Ones they wrote are left as they are.
        if not values.get("extra_args", "").strip():
            values["extra_args"] = DEFAULT_ARGS
        values["version"] = 3
    return Settings(**values)


def save(settings: Settings, file: Path | None = None) -> None:
    file = file or paths.settings_file()
    file.parent.mkdir(parents=True, exist_ok=True)
    temporary = file.with_suffix(".tmp")
    temporary.write_text(json.dumps(asdict(settings), indent=2), encoding="utf-8")
    os.replace(temporary, file)  # A crash half way never leaves a broken settings file.
