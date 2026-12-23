"""The file PyInstaller builds from: the same start-up as `python -m htnd_gui`."""

import sys

from htnd_gui.app import run

sys.exit(run())
