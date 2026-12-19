"""Last-resort handler for unhandled exceptions.

The packaged app has no console, so an uncaught exception would otherwise vanish silently (or the
window would just stop reacting). This module

* writes a short, privacy-safe record to %LOCALAPPDATA%\\SceneValidator\\logs\\error.log, and
* shows a Korean message box that does not contain any technical text.

What the record contains: time, app/OS/Python/Qt versions, the exception TYPE name (for OSError also
the errno/winerror numbers) and, per traceback frame, "file base name:line in function".
What it never contains: the exception message (it may hold object names or paths), source lines,
absolute paths and anything read from a CSV file.

Limits: it can only work after Python code runs. Failures before that (a missing DLL while the exe
starts, a crash inside Qt itself) never reach it. Existing try/except recovery paths are unaffected:
this handler only sees exceptions that nobody caught.
"""
from __future__ import annotations

import ntpath
import os
import platform
import sys
import tempfile
import threading
import traceback
from datetime import datetime
from pathlib import Path
from types import TracebackType
from typing import Callable, Optional

from PySide6.QtCore import QCoreApplication, QObject, Signal
from PySide6.QtWidgets import QMessageBox

LOG_FILE_NAME = "error.log"
MAX_LOG_BYTES = 256 * 1024  # above this error.log becomes error.log.1 (the older .1 is replaced)
_MAX_CHAIN = 5  # "caused by" links written per error

DIALOG_TITLE = "Scene Validator"
DIALOG_HEADLINE = "예기치 않은 문제가 발생했습니다"
DIALOG_BODY = ("프로그램을 다시 실행해 주세요.\n"
               "문제가 계속되면 아래 기록 파일을 전달해 주세요.")
DIALOG_NO_LOG = "기록 파일을 만들 수 없었습니다."

ShowDialog = Callable[[Optional[Path]], None]


def default_log_dir() -> Path:
    """%LOCALAPPDATA%\\SceneValidator\\logs, or a temp-folder equivalent. Never the install folder."""
    base = os.environ.get("LOCALAPPDATA")
    root = Path(base) if base and Path(base).is_absolute() else Path(tempfile.gettempdir())
    return root / "SceneValidator" / "logs"


def _frames(tb: Optional[TracebackType]) -> list[str]:
    lines = []
    for frame in traceback.extract_tb(tb):
        # ntpath.basename drops every folder part (also "/" separators): no absolute path is kept.
        lines.append("    %s:%s in %s" % (ntpath.basename(frame.filename), frame.lineno, frame.name))
    return lines


def _type_line(exc: BaseException) -> str:
    text = type(exc).__qualname__
    if isinstance(exc, OSError):  # only the numbers: the message could contain a file path
        text += " (errno=%s, winerror=%s)" % (exc.errno, getattr(exc, "winerror", None))
    return text


def _versions() -> str:
    parts = ["os: %s" % platform.platform(), "python: %s" % platform.python_version()]
    try:
        import PySide6
        from PySide6 import QtCore
        parts.append("PySide6: %s" % PySide6.__version__)
        parts.append("Qt: %s" % QtCore.qVersion())
    except Exception:  # never let version lookup break the handler
        pass
    return " | ".join(parts)


def format_entry(app_version: str, exc_type: type, exc: BaseException,
                 tb: Optional[TracebackType], now: Optional[datetime] = None) -> str:
    """The text written to the log. The exception message is intentionally not included."""
    now = now or datetime.now()
    lines = ["=== %s ===" % now.isoformat(timespec="seconds"),
             "app: Scene Validator %s" % app_version,
             _versions(),
             "exception: %s" % _type_line(exc)]
    lines.extend(_frames(tb))
    seen = {id(exc)}
    link = exc.__cause__ or exc.__context__
    depth = 0
    while link is not None and id(link) not in seen and depth < _MAX_CHAIN:
        seen.add(id(link))
        lines.append("caused by: %s" % _type_line(link))
        lines.extend(_frames(link.__traceback__))
        link = link.__cause__ or link.__context__
        depth += 1
    return "\n".join(lines) + "\n\n"


def display_log_location(log_path: Path) -> str:
    """Text for the message box. The user name inside an absolute path is never shown:
    the environment variable is left unexpanded, and a temp-folder fallback is described in words."""
    folder = log_path.parent
    base = os.environ.get("LOCALAPPDATA")
    if base and Path(base).is_absolute() and folder == Path(base) / "SceneValidator" / "logs":
        return "%LOCALAPPDATA%\\SceneValidator\\logs\\" + log_path.name
    if folder == Path(tempfile.gettempdir()) / "SceneValidator" / "logs":
        return "임시 폴더의 SceneValidator\\logs\\" + log_path.name
    return log_path.name  # any other folder: file name only, no absolute path


def show_error_dialog(log_path: Optional[Path]) -> None:
    """Default dialog (GUI thread only). No technical wording; only the record file location."""
    box = QMessageBox(QMessageBox.Icon.Warning, DIALOG_TITLE, DIALOG_HEADLINE, QMessageBox.StandardButton.Ok)
    place = ("기록 파일: %s" % display_log_location(log_path)) if log_path is not None else DIALOG_NO_LOG
    box.setInformativeText("%s\n\n%s" % (DIALOG_BODY, place))
    box.exec()


class _DialogBridge(QObject):
    """Lives in the GUI thread. A signal emitted from another thread is delivered here (queued),
    so the message box is always created by the GUI thread."""

    requested = Signal(object)

    def __init__(self, callback: Callable[[Optional[Path]], None]) -> None:
        super().__init__()
        self._callback = callback
        self.requested.connect(self._on_requested)

    def _on_requested(self, log_path: object) -> None:
        self._callback(log_path if isinstance(log_path, Path) else None)


class CrashHandler:
    def __init__(self, app_version: str, log_dir: Optional[Path] = None,
                 show_dialog: Optional[ShowDialog] = None) -> None:
        self.app_version = app_version
        self.log_dir = Path(log_dir) if log_dir is not None else default_log_dir()
        self._show_dialog = show_dialog or show_error_dialog
        self._lock = threading.Lock()
        self._dialog_open = False
        self._local = threading.local()  # per-thread "already inside the handler" flag
        self._bridge = _DialogBridge(self._run_dialog)  # create it in the GUI thread (install time)
        self._old_sys_hook = sys.excepthook
        self._old_thread_hook = threading.excepthook

    # -- installation
    def install(self) -> None:
        sys.excepthook = self._sys_hook
        threading.excepthook = self._thread_hook

    def uninstall(self) -> None:
        sys.excepthook = self._old_sys_hook
        threading.excepthook = self._old_thread_hook

    # -- hooks
    def _sys_hook(self, exc_type: type, exc: BaseException, tb: Optional[TracebackType]) -> None:
        if issubclass(exc_type, (KeyboardInterrupt, SystemExit)):
            self._call_old(self._old_sys_hook, exc_type, exc, tb)  # keep the default behaviour
            return
        self.handle(exc_type, exc, tb)
        if sys.stderr is not None:  # started from a console: still print the full traceback there
            self._call_old(self._old_sys_hook, exc_type, exc, tb)

    def _thread_hook(self, args: "threading.ExceptHookArgs") -> None:
        if args.exc_type is SystemExit:
            self._call_old(self._old_thread_hook, args)
            return
        if args.exc_value is not None:
            self.handle(args.exc_type, args.exc_value, args.exc_traceback)
        if sys.stderr is not None:
            self._call_old(self._old_thread_hook, args)

    @staticmethod
    def _call_old(hook: Callable[..., object], *args: object) -> None:
        try:
            hook(*args)
        except Exception:
            pass

    # -- the work
    def handle(self, exc_type: type, exc: BaseException, tb: Optional[TracebackType]) -> None:
        """Write the record and (if a QApplication exists and no dialog is open) show the message.
        Never raises. A second error while handling the first is dropped instead of recursing."""
        if getattr(self._local, "active", False):
            return
        self._local.active = True
        try:
            log_path = self._write(format_entry(self.app_version, exc_type, exc, tb))
        except Exception:
            return
        finally:
            self._local.active = False  # reset before the dialog: its nested event loop may run slots
        try:
            if QCoreApplication.instance() is not None:
                self._request_dialog(log_path)
        except Exception:
            pass

    def _write(self, entry: str) -> Optional[Path]:
        with self._lock:
            try:
                self.log_dir.mkdir(parents=True, exist_ok=True)
                target = self.log_dir / LOG_FILE_NAME
                data = entry.encode("utf-8")
                if target.exists() and target.stat().st_size + len(data) > MAX_LOG_BYTES:
                    os.replace(target, self.log_dir / (LOG_FILE_NAME + ".1"))  # keeps at most 2 files
                with open(target, "ab") as handle:
                    handle.write(data)
                return target
            except Exception:  # a read-only or missing folder must never cause another error
                return None

    def _request_dialog(self, log_path: Optional[Path]) -> None:
        with self._lock:
            if self._dialog_open:  # an error while the message box is open: record only
                return
            self._dialog_open = True
        try:
            self._bridge.requested.emit(log_path)
        except Exception:
            with self._lock:
                self._dialog_open = False

    def _run_dialog(self, log_path: Optional[Path]) -> None:
        try:
            self._show_dialog(log_path)
        except Exception:
            pass
        finally:
            with self._lock:
                self._dialog_open = False


def install_excepthook(app_version: str, log_dir: Optional[Path] = None,
                       show_dialog: Optional[ShowDialog] = None) -> CrashHandler:
    """Replace sys.excepthook and threading.excepthook. Call once, in the GUI thread."""
    handler = CrashHandler(app_version, log_dir, show_dialog)
    handler.install()
    return handler
