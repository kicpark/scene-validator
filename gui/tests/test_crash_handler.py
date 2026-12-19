"""Tests for gui.crash_handler. Logs go to temporary folders; message boxes are mocks (offscreen Qt)."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import io
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from gui import __version__, crash_handler
from gui.crash_handler import CrashHandler, default_log_dir, format_entry, install_excepthook

APP = QApplication.instance() or QApplication([])
SECRET = "SM_SecretObject C:\\Users\\bob\\Documents\\private_scene.csv line 3"


def pump(ms: int = 100) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def failing_function():
    raise ValueError(SECRET)


def capture(func=failing_function):
    try:
        func()
    except BaseException as exc:  # noqa: BLE001 - the test wants any exception
        return type(exc), exc, exc.__traceback__
    raise AssertionError("no exception")


class CrashHandlerTestBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.log_dir = Path(self._tmp.name) / "logs"
        self.dialogs = []
        self.handler = CrashHandler(__version__, self.log_dir, self.dialogs.append)
        self.addCleanup(self._tmp.cleanup)

    def log_text(self, name="error.log") -> str:
        return (self.log_dir / name).read_text(encoding="utf-8")


class LogContentTest(CrashHandlerTestBase):
    def test_log_has_versions_type_and_frames_but_no_message_or_paths(self):
        self.handler.handle(*capture())
        text = self.log_text()
        self.assertIn("Scene Validator %s" % __version__, text)
        for expected in ("os: ", "python: ", "PySide6: ", "Qt: ", "exception: ValueError",
                         "test_crash_handler.py:", "in failing_function"):
            self.assertIn(expected, text)
        for secret in ("SecretObject", "private_scene", "bob", "C:\\", "Users", "Documents", ".csv", SECRET):
            self.assertNotIn(secret, text)
        self.assertNotIn(str(Path(__file__).resolve().parent), text)  # no absolute folder
        self.assertNotIn("raise ValueError", text)  # no source lines

    def test_oserror_records_only_numbers(self):
        def fail():
            raise PermissionError(13, "Zugriff verweigert C:\\Users\\bob\\secret.csv")
        self.handler.handle(*capture(fail))
        text = self.log_text()
        self.assertIn("PermissionError (errno=13, winerror=None)", text)
        self.assertNotIn("secret.csv", text)
        self.assertNotIn("bob", text)

    def test_chained_exception_types_are_logged_without_messages(self):
        def outer():
            try:
                raise KeyError("inner-secret-name")
            except KeyError as inner:
                raise RuntimeError("outer-secret-name") from inner
        self.handler.handle(*capture(outer))
        text = self.log_text()
        self.assertIn("exception: RuntimeError", text)
        self.assertIn("caused by: KeyError", text)
        self.assertNotIn("secret", text)

    def test_default_log_dir_uses_localappdata_or_temp_never_the_repo(self):
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": "C:\\Users\\x\\AppData\\Local"}):
            self.assertEqual(default_log_dir(), Path("C:\\Users\\x\\AppData\\Local") / "SceneValidator" / "logs")
        env = {k: v for k, v in os.environ.items() if k != "LOCALAPPDATA"}
        with mock.patch.dict(os.environ, env, clear=True):
            fallback = default_log_dir()
        self.assertEqual(fallback, Path(tempfile.gettempdir()) / "SceneValidator" / "logs")
        repo = Path(__file__).resolve().parents[2]
        self.assertNotIn(repo, fallback.parents)

    def test_format_entry_is_independent_of_the_message(self):
        a = format_entry("1", *capture(lambda: (_ for _ in ()).throw(ValueError("aaa"))))
        self.assertNotIn("aaa", a)


class RotationTest(CrashHandlerTestBase):
    def test_log_rotates_to_one_old_file(self):
        with mock.patch.object(crash_handler, "MAX_LOG_BYTES", 3000):
            for _ in range(60):
                self.handler.handle(*capture())
        names = sorted(p.name for p in self.log_dir.iterdir())
        self.assertEqual(names, ["error.log", "error.log.1"])
        for name in names:
            self.assertLessEqual((self.log_dir / name).stat().st_size, 3000)


class DialogTest(CrashHandlerTestBase):
    def test_dialog_is_requested_once_with_the_log_path(self):
        self.handler.handle(*capture())
        self.assertEqual(self.dialogs, [self.log_dir / "error.log"])

    def test_error_while_dialog_is_open_is_only_logged(self):
        calls = []

        def dialog(path):
            calls.append(path)
            self.handler.handle(*capture())  # an error that happens while the box is open
        self.handler._show_dialog = dialog
        self.handler.handle(*capture())
        self.assertEqual(len(calls), 1)  # the inner error did not open a second box
        self.assertEqual(self.log_text().count("=== "), 2)  # ...but it was recorded
        self.handler.handle(*capture())  # after the box closed, the next error may open one again
        self.assertEqual(len(calls), 2)
        self.assertEqual(self.log_text().count("=== "), 4)

    def test_no_dialog_without_application(self):
        with mock.patch.object(crash_handler.QCoreApplication, "instance", return_value=None):
            self.handler.handle(*capture())
        self.assertEqual(self.dialogs, [])
        self.assertIn("ValueError", self.log_text())

    def test_default_dialog_text_has_no_technical_wording(self):
        with mock.patch.object(crash_handler, "QMessageBox") as box_class:
            crash_handler.show_error_dialog(Path("C:/logs/error.log"))
        args = box_class.call_args.args
        shown = " ".join(str(a) for a in args) + box_class.return_value.setInformativeText.call_args.args[0]
        self.assertIn("예기치 않은 문제가 발생했습니다", shown)
        self.assertIn("프로그램을 다시 실행해 주세요", shown)
        self.assertIn("error.log", shown)
        for word in ("Traceback", "Exception", "Error:", "ValueError"):
            self.assertNotIn(word, shown)
        box_class.return_value.exec.assert_called_once()

    def _shown_text(self, log_path) -> str:
        with mock.patch.object(crash_handler, "QMessageBox") as box_class:
            crash_handler.show_error_dialog(log_path)
        args = box_class.call_args.args
        return " ".join(str(a) for a in args) + box_class.return_value.setInformativeText.call_args.args[0]

    def test_dialog_shows_unexpanded_localappdata_without_user_name(self):
        base = "C:\\Users\\bob\\AppData\\Local"
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": base}):
            shown = self._shown_text(default_log_dir() / "error.log")
        self.assertIn("%LOCALAPPDATA%\\SceneValidator\\logs", shown)
        for leak in ("bob", "Users", "C:\\", "AppData"):
            self.assertNotIn(leak, shown)

    def test_dialog_describes_temp_fallback_without_absolute_path(self):
        env = {k: v for k, v in os.environ.items() if k != "LOCALAPPDATA"}
        with mock.patch.dict(os.environ, env, clear=True):
            shown = self._shown_text(default_log_dir() / "error.log")
        self.assertIn("임시 폴더의 SceneValidator\\logs", shown)
        self.assertNotIn(tempfile.gettempdir(), shown)
        self.assertNotIn(Path.home().name, shown)
        self.assertNotIn("%LOCALAPPDATA%", shown)

    def test_dialog_with_other_folder_shows_file_name_only(self):
        shown = self._shown_text(Path("C:\\Users\\bob\\x\\error.log"))
        self.assertIn("error.log", shown)
        self.assertNotIn("bob", shown)

    def test_dialog_without_log_file_says_so(self):
        with mock.patch.object(crash_handler, "QMessageBox") as box_class:
            crash_handler.show_error_dialog(None)
        self.assertIn("기록 파일을 만들 수 없었습니다", box_class.return_value.setInformativeText.call_args.args[0])


class SafetyTest(CrashHandlerTestBase):
    def test_unwritable_log_folder_does_not_raise_and_dialog_still_shows(self):
        blocker = Path(self._tmp.name) / "blocker"
        blocker.write_text("a file, not a folder")
        handler = CrashHandler(__version__, blocker / "logs", self.dialogs.append)
        handler.handle(*capture())  # must not raise
        self.assertEqual(self.dialogs, [None])

    def test_failure_inside_the_handler_does_not_recurse_or_raise(self):
        with mock.patch.object(crash_handler, "format_entry", side_effect=RuntimeError("bug in handler")):
            self.handler.handle(*capture())
        self.assertEqual(self.dialogs, [])

    def test_exception_raised_by_the_dialog_is_swallowed(self):
        def broken_dialog(path):
            raise RuntimeError("dialog failed")
        handler = CrashHandler(__version__, self.log_dir, broken_dialog)
        handler.handle(*capture())
        handler.handle(*capture())  # the "dialog open" flag was reset, so a second try happens quietly

    def test_works_when_stderr_is_none(self):
        self.handler.install()
        self.addCleanup(self.handler.uninstall)
        with mock.patch.object(sys, "stderr", None):
            sys.excepthook(*capture())
        self.assertIn("ValueError", self.log_text())

    def test_keyboard_interrupt_and_system_exit_keep_default_behaviour(self):
        old = mock.Mock()
        self.handler._old_sys_hook = old
        for exc in (KeyboardInterrupt(), SystemExit(0)):
            self.handler._sys_hook(type(exc), exc, None)
        self.assertEqual(old.call_count, 2)
        self.assertFalse(self.log_dir.exists())
        self.assertEqual(self.dialogs, [])

    def test_uninstall_restores_the_old_hooks(self):
        before = (sys.excepthook, threading.excepthook)
        handler = install_excepthook(__version__, self.log_dir, self.dialogs.append)
        self.assertIsNot(sys.excepthook, before[0])
        handler.uninstall()
        self.assertEqual((sys.excepthook, threading.excepthook), before)


class RealHookTest(CrashHandlerTestBase):
    def setUp(self):
        super().setUp()
        self.handler.install()
        self.addCleanup(self.handler.uninstall)
        patcher = mock.patch.object(sys, "stderr", io.StringIO())  # keep the test output clean
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_exception_in_a_qt_slot_reaches_the_handler(self):
        def bad_slot():
            raise KeyError(SECRET)
        QTimer.singleShot(0, bad_slot)
        pump(150)
        self.assertIn("exception: KeyError", self.log_text())
        self.assertIn("in bad_slot", self.log_text())
        self.assertNotIn("SecretObject", self.log_text())
        self.assertEqual(len(self.dialogs), 1)

    def test_exception_in_a_python_thread_reaches_the_handler(self):
        def bad_thread():
            raise OSError(5, SECRET)
        worker = threading.Thread(target=bad_thread)
        worker.start()
        worker.join()
        pump(150)  # the message box request is queued to the GUI thread
        self.assertIn("exception: OSError (errno=5", self.log_text())
        self.assertNotIn("SecretObject", self.log_text())
        self.assertEqual(len(self.dialogs), 1)

    def test_system_exit_in_a_thread_is_ignored_like_the_default(self):
        worker = threading.Thread(target=lambda: sys.exit(3))
        worker.start()
        worker.join()
        pump(50)
        self.assertFalse(self.log_dir.exists())


if __name__ == "__main__":
    unittest.main()
