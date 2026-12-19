"""Creates packaging/SceneValidator.ico from the app's own painter-drawn icon (gui.widgets.app_icon).

Usage (from the repo root): python -I scripts/make_icon.py
The ICO file holds one PNG image per size (Windows Vista and later read this format).
"""
from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")  # no window needed, only painting

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))  # -I removes the current folder from the import path

from PySide6.QtCore import QBuffer, QIODevice  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402

from gui.widgets import _draw_app, _draw_pixmap  # noqa: E402

SIZES = (16, 24, 32, 48, 64, 128, 256)


def png_bytes(size: int) -> bytes:
    pixmap = _draw_pixmap(_draw_app, size, 1.0)
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not pixmap.save(buffer, "PNG"):
        raise RuntimeError("PNG encode failed for size %d" % size)
    return bytes(buffer.data())


def main() -> int:
    app = QGuiApplication(sys.argv[:1])  # noqa: F841 (QPixmap needs a running application object)
    images = [(size, png_bytes(size)) for size in SIZES]
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries = b""
    for size, data in images:
        dim = 0 if size >= 256 else size  # 0 means 256 in the ICO format
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    out = ROOT / "packaging" / "SceneValidator.ico"
    out.write_bytes(header + entries + b"".join(data for _, data in images))
    print("wrote %s (%d bytes, sizes %s)" % (out, out.stat().st_size, SIZES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
