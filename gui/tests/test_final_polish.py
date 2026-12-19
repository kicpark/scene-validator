"""Step 9 tests: engine time hidden when the engine never started, and the Documents folder choice."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from gui import exporter
from gui import main_window as main_window_module
from gui.engine_client import EngineClient
from gui.main_window import MainWindow, documents_location
from gui.models import (
    EngineExecutionError, EngineNotFoundError, EngineTimeoutError, InputFileError, InvalidJsonError,
)
from gui.tests.test_main_window import ENGINE, GOOD, pump, wait_finished
from gui.tests.test_main_window_export import StepClock
from gui.worker import engine_never_started


class EngineNeverStartedTest(unittest.TestCase):
    def test_classification(self):
        self.assertTrue(engine_never_started(EngineNotFoundError("x")))
        self.assertTrue(engine_never_started(InputFileError("x")))
        self.assertTrue(engine_never_started(EngineExecutionError("cannot start", started=False)))
        # The engine really ran (and failed / timed out / answered garbage): its time is meaningful.
        self.assertFalse(engine_never_started(EngineExecutionError("exit 7", 7, "")))
        self.assertFalse(engine_never_started(EngineExecutionError("no flag given")))
        self.assertFalse(engine_never_started(EngineTimeoutError("slow", 1.0)))
        self.assertFalse(engine_never_started(InvalidJsonError("bad")))

    def test_client_marks_os_start_failure_as_not_started(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "engine.exe"
            fake.write_bytes(b"not a program")  # exists, but Windows cannot start it
            with self.assertRaises(EngineExecutionError) as caught:
                EngineClient(fake, timeout_seconds=10).validate_bytes(b"name,scale\n")
            self.assertFalse(caught.exception.started)


@unittest.skipUnless(ENGINE.is_file(), "build\\scene-validator.exe is missing (run scripts\\check-build.cmd)")
class EngineTimeLabelTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.windows = []

    def tearDown(self):
        for window in self.windows:
            window.close()
        pump(10)
        self._tmp.cleanup()

    def run_check(self, client) -> MainWindow:
        window = MainWindow(client, clock=StepClock(0.25))
        window.show()
        self.windows.append(window)
        path = self.dir / "a.csv"
        path.write_bytes(GOOD.encode("utf-8"))
        self.assertTrue(window.open_file(path))
        wait_finished(window)
        return window

    def test_missing_engine_hides_engine_time_but_keeps_total(self):
        window = self.run_check(EngineClient(self.dir / "no" / "engine.exe"))
        self.assertEqual(window.state, "error")
        self.assertEqual(window.engine_label.text(), "")
        self.assertIn("검사 중단 · ", window.status_label.text())  # the total time is still shown
        self.assertIn("전체", window.status_widget.toolTip())
        self.assertNotIn("엔진", window.status_widget.toolTip())

    def test_engine_that_ran_and_failed_shows_engine_time(self):
        bad = self.dir / "bad engine.cmd"
        bad.write_text("@echo off\r\nexit /b 7\r\n")
        window = self.run_check(EngineClient(bad, timeout_seconds=10))
        self.assertEqual(window.state, "error")
        self.assertRegex(window.engine_label.text(), r"^엔진 \d")
        self.assertIn("엔진", window.status_widget.toolTip())

    def test_engine_that_answered_garbage_shows_engine_time(self):
        junk = self.dir / "junk engine.cmd"
        junk.write_text("@echo off\r\necho this is not json\r\nexit /b 0\r\n")
        window = self.run_check(EngineClient(junk, timeout_seconds=10))
        self.assertEqual(window.state, "error")
        self.assertRegex(window.engine_label.text(), r"^엔진 \d")

    def test_normal_check_still_shows_engine_time(self):
        window = self.run_check(EngineClient(ENGINE, timeout_seconds=20))
        self.assertEqual(window.state, "result")
        self.assertEqual(window.engine_label.text(), "엔진 0.25초")


class DocumentsFolderTest(unittest.TestCase):
    def test_exporter_prefers_the_reported_documents_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            (home / "Documents").mkdir(parents=True)
            moved = Path(tmp) / "OneDrive" / "Documents"
            moved.mkdir(parents=True)
            self.assertEqual(exporter.default_save_folder(home, documents=moved), moved)

    def test_exporter_falls_back_when_reported_folder_is_missing_or_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            home.mkdir()
            missing = Path(tmp) / "gone"
            self.assertEqual(exporter.default_save_folder(home, documents=missing), home)
            self.assertEqual(exporter.default_save_folder(home, documents=None), home)
            (home / "Documents").mkdir()
            self.assertEqual(exporter.default_save_folder(home, documents=missing), home / "Documents")
            self.assertEqual(exporter.default_save_folder(home), home / "Documents")  # old call style

    def test_documents_location_reads_qt_and_handles_empty(self):
        with mock.patch.object(main_window_module.QStandardPaths, "writableLocation", return_value=""):
            self.assertIsNone(documents_location())
        with mock.patch.object(main_window_module.QStandardPaths, "writableLocation",
                               return_value="C:/Users/x/Documents"):
            self.assertEqual(documents_location(), Path("C:/Users/x/Documents"))

    def test_real_qt_location_is_a_path_or_none(self):
        result = documents_location()
        self.assertTrue(result is None or isinstance(result, Path))

    def test_window_uses_the_reported_folder_as_default_save_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            reported = Path(tmp) / "My Documents 문서"
            reported.mkdir()
            with mock.patch.object(main_window_module, "documents_location", return_value=reported):
                window = MainWindow(EngineClient(Path(tmp) / "none.exe"))
            try:
                self.assertEqual(window._save_dir, reported)
            finally:
                window.close()
                pump(10)


if __name__ == "__main__":
    unittest.main()
