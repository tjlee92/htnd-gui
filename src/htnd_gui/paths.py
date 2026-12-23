"""Where the app keeps its files.

Everything lives next to HTND-gui.exe: the settings, htnd.exe and htnctl.exe, and the node's data. A one-file
build unpacks its code into a temporary folder, so the folder is taken from the real exe, never from
this file's location.

A run from source never touches that folder. It uses `dev-home` inside the project, so trying the app out
cannot reach a real node's data. Set HTND_GUI_HOME to use another folder (the tests do).
"""

import os
import sys
from pathlib import Path

from htnd_gui import system

SETTINGS_NAME = "htnd-gui.json"


def exe_folder() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2] / "dev-home"


def home() -> Path:
    override = os.environ.get("HTND_GUI_HOME")
    return Path(override).resolve() if override else exe_folder()


def default_data_dir() -> Path:
    """htnd's --appdir. htnd adds the network's name itself, giving <this>\\hoosat-mainnet\\..."""
    return home() / system.DATA_FOLDER


def managed_bin_dir() -> Path:
    """Where htnd.exe and htnctl.exe are installed and looked for: the same folder as HTND-gui.exe, not a subfolder."""
    return home()


def settings_file() -> Path:
    return home() / SETTINGS_NAME
