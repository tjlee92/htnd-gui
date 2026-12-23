"""Writes packaging/htnd-gui.ico from the icon the app draws in code. Run by build.ps1."""

import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtWidgets import QApplication

from htnd_gui.ui.icon import make_icon

SIZES = (16, 24, 32, 48, 64, 128, 256)

app = QApplication([])
images = []
for size in SIZES:
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    make_icon().pixmap(size, size).save(buffer, "PNG")
    images.append((size, bytes(data)))

# An .ico is a small header, one directory entry per image, then the images (PNG is allowed since Vista).
header = struct.pack("<HHH", 0, 1, len(images))
offset = 6 + 16 * len(images)
entries, body = b"", b""
for size, png in images:
    entries += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(png), offset + len(body))
    body += png
(Path(__file__).parent / "htnd-gui.ico").write_bytes(header + entries + body)
print("wrote htnd-gui.ico")
