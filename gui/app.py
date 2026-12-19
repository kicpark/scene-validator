"""Entry point: `python -m gui.app [file.csv]`."""
from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Optional, Sequence

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtWidgets import QApplication

from . import __version__
from .crash_handler import install_excepthook
from .main_window import MainWindow
from .widgets import app_icon


def resource_dir() -> Path:
    """Folder that contains style.qss (also works inside a PyInstaller bundle)."""
    meipass = getattr(sys, "_MEIPASS", None)
    if getattr(sys, "frozen", False) and meipass:
        return Path(meipass) / "gui"
    return Path(__file__).resolve().parent


def load_stylesheet() -> str:
    try:
        return (resource_dir() / "style.qss").read_text(encoding="utf-8")
    except OSError:
        logging.getLogger(__name__).warning("style.qss not found; using the default look")
        return ""


def install_quit_cleanup(app: QApplication, window: MainWindow) -> None:
    """Exits that skip closeEvent (app.exit(), session end) must not destroy a running QThread."""
    app.aboutToQuit.connect(window.shutdown_thread)


def main(argv: Optional[Sequence[str]] = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    args = list(sys.argv[1:] if argv is None else argv)

    # Must be set before the QApplication exists: use the exact Windows scaling (125%, 150%, ...).
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication([sys.argv[0]])
    app.setApplicationName("Scene Validator")
    app.setApplicationVersion(__version__)
    crash_handler = install_excepthook(__version__)  # keep the reference until the app exits
    app.setWindowIcon(app_icon())
    font = QFont()
    font.setFamilies(["Malgun Gothic", "Segoe UI"])
    font.setPointSize(10)
    app.setFont(font)
    app.setStyleSheet(load_stylesheet())

    window = MainWindow()
    install_quit_cleanup(app, window)
    window.show()
    if args:
        QTimer.singleShot(0, lambda: window.open_file(args[0]))
    exit_code = app.exec()
    crash_handler.uninstall()
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
