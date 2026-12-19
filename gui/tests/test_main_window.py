"""Tests for gui.main_window using the real C++ engine (build\\scene-validator.exe).

QT_QPA_PLATFORM=offscreen: no window is shown on screen. All files are in temp folders.
"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import hashlib
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid
import warnings
from pathlib import Path
from unittest import mock

from PySide6.QtCore import QEventLoop, QMimeData, QPoint, QPointF, Qt, QTimer, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QFont, QFontMetrics, QShortcut
from PySide6.QtWidgets import QApplication, QLabel

from gui import __version__
from gui import main_window as main_window_module
from gui.app import load_stylesheet
from gui.engine_client import EngineClient
from gui.main_window import (
    BUSY_TEXT, CLOSE_GRACE_SECONDS, CLOSE_WAIT_MS, ENGINE_TIMEOUT_SECONDS, SEGMENT_EXTRA_WIDTH,
    MainWindow, find_samples_dir,
)
from gui.messages_ko import validation_message
from gui.models import ObjectResult, ValidationSummary
from gui.table_model import COLUMN_LINE, COLUMN_NAME, COLUMN_SCALE
from gui.worker import ValidationThread

APP = QApplication.instance() or QApplication([])
REPO_ROOT = Path(__file__).resolve().parents[2]
ENGINE = REPO_ROOT / "build" / "scene-validator.exe"
GOOD = "name,scale\nSM_A,1.0\nSM_B,2.5\n"
MIXED = "name,scale\nSM_A,1.0\nSM_Tree,0.0\nbad name,0\nSM_B,2\n"  # line 3 and 4 have errors
HANGUL_RE = "[가-힣]"


def pump(ms: int = 50) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def wait_finished(window: MainWindow, timeout_ms: int = 20000) -> None:
    """Run the Qt event loop until the window reports that the check finished."""
    if window.state != "validating":
        return
    loop = QEventLoop()
    window.validation_finished.connect(loop.quit)
    QTimer.singleShot(timeout_ms, loop.quit)
    loop.exec()
    window.validation_finished.disconnect(loop.quit)
    assert window.state != "validating", "check did not finish in time"


def all_text(widget) -> str:
    return "\n".join(label.text() for label in widget.findChildren(QLabel))


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@unittest.skipUnless(ENGINE.is_file(), "build\\scene-validator.exe is missing (run scripts\\check-build.cmd)")
class MainWindowTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.windows: list[MainWindow] = []

    def tearDown(self):
        for window in self.windows:
            window.close()
        pump(10)
        self._tmp.cleanup()

    def make_window(self, client=None, samples_dir=None) -> MainWindow:
        window = MainWindow(client or EngineClient(ENGINE, timeout_seconds=20), samples_dir=samples_dir)
        window.show()
        self.windows.append(window)
        return window

    def write(self, name: str, text: str, folder: Path | None = None) -> Path:
        path = (folder or self.dir) / name
        path.write_bytes(text.encode("utf-8"))
        return path

    def check(self, window: MainWindow, path: Path) -> None:
        self.assertTrue(window.open_file(path))
        wait_finished(window)

    def slow_engine(self) -> Path:
        """A fake engine that never answers (no child processes, so a timeout kills it fully).

        The file name is unique, so _engine_processes() counts only this test's processes."""
        path = self.dir / ("slow engine %s.cmd" % uuid.uuid4().hex[:8])
        path.write_text("@echo off\r\n:loop\r\ngoto loop\r\n")
        return path

    # ------------------------------------------------------------------ screens
    def test_initial_screen(self):
        window = self.make_window()
        self.assertEqual(window.state, "idle")
        self.assertEqual(window.stack.currentIndex(), 0)
        self.assertEqual(window.windowTitle(), "Scene Validator")
        self.assertIn("v" + __version__, all_text(window))
        self.assertIn("CSV 파일을 여기에 끌어다 놓으세요", all_text(window.drop_zone))
        self.assertIn("수정되지 않습니다", all_text(window))
        self.assertTrue(window.drop_zone.choose_button.isEnabled())
        self.assertFalse(window.notice.isVisible())
        self.assertGreaterEqual(window.minimumWidth(), 800)

    def test_valid_csv_shows_summary_and_success_banner(self):
        window = self.make_window()
        self.check(window, self.write("ok.csv", GOOD))
        self.assertEqual(window.state, "result")
        summary = window.result.summary
        self.assertEqual((summary.total, summary.valid, summary.error), (2, 2, 0))
        self.assertEqual(window.card_total.value_label.text(), "2")
        self.assertEqual(window.card_valid.value_label.text(), "2")
        self.assertEqual(window.card_error.value_label.text(), "0")
        self.assertEqual(window.ratio_label.text(), "정상 100%")
        self.assertFalse(window.banner.isHidden())
        self.assertIn("모든 오브젝트가 정상입니다. 2개를 검사했습니다.", window.banner.text())
        self.assertEqual(window.proxy.rowCount(), 2)
        self.assertIn("모든 검사를 통과", all_text(window.detail))  # first row auto-selected
        self.assertEqual(window.file_label.full_text(), "ok.csv")

    def test_error_csv_selects_first_error_and_shows_all_errors(self):
        window = self.make_window()
        self.check(window, self.write("mixed.csv", MIXED))
        summary = window.result.summary
        self.assertEqual((summary.total, summary.valid, summary.error), (4, 2, 2))
        self.assertEqual(window.card_error.value_label.text(), "2")
        self.assertEqual(window.ratio_label.text(), "정상 50%")
        self.assertTrue(window.banner.isHidden())
        self.assertEqual(window.proxy.rowCount(), 4)
        self.assertEqual(window.filter_buttons["error"].text(), "오류 2")
        selected = window.table.selectionModel().selectedRows()
        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0].siblingAtColumn(COLUMN_NAME).data(), "SM_Tree")
        self.assertEqual(window.detail.name_label.text(), "SM_Tree")
        self.assertEqual(window.detail.error_card_count(), 1)
        # pick the row with two errors
        window.search_edit.setText("bad")
        window.table.selectRow(0)
        self.assertEqual(window.detail.error_card_count(), 2)
        text = all_text(window.detail)
        for code in ("INVALID_NAME", "INVALID_SCALE"):
            message = validation_message(code)
            self.assertIn(message.cause, text)
            self.assertIn(message.fix, text)

    def test_detail_panel_resets_when_search_empties_the_list(self):
        window = self.make_window()
        self.check(window, self.write("mixed.csv", MIXED))
        self.assertEqual(window.detail.name_label.text(), "SM_Tree")  # first error auto-selected
        window.search_edit.setText("zzz")  # nothing matches: the selection is gone
        self.assertEqual(window.proxy.rowCount(), 0)
        self.assertEqual(window.table.selectionModel().selectedRows(), [])
        self.assertTrue(window.detail.placeholder.isVisible())  # "표에서 항목을 선택하면..." guidance
        self.assertTrue(window.detail.scroll.isHidden())  # the old object's details are gone
        window.search_edit.clear()  # recovery: rows are back, the panel stays calm until a pick
        self.assertEqual(window.proxy.rowCount(), 4)
        self.assertTrue(window.detail.placeholder.isVisible())
        window.table.selectRow(1)
        self.assertTrue(window.detail.placeholder.isHidden())
        self.assertEqual(window.detail.name_label.text(), "SM_Tree")
        # a status filter that empties the list does the same
        window.filter_buttons["ok"].click()
        window.search_edit.setText("tree")
        self.assertEqual(window.proxy.rowCount(), 0)
        self.assertTrue(window.detail.placeholder.isVisible())

    def test_detail_follows_new_selection_when_filter_hides_selected_row(self):
        window = self.make_window()
        self.check(window, self.write("mixed.csv", MIXED))
        window.search_edit.setText("sm_")  # SM_A, SM_Tree, SM_B stay; selection (SM_Tree) stays
        selected = window.table.selectionModel().selectedRows()
        shown = window.detail.name_label.text()
        if selected:  # whatever Qt selects now, the panel must agree with it
            self.assertEqual(shown, selected[0].siblingAtColumn(COLUMN_NAME).data())
        else:
            self.assertTrue(window.detail.placeholder.isVisible())
        window.filter_buttons["ok"].click()  # hides SM_Tree
        selected = window.table.selectionModel().selectedRows()
        if selected:
            self.assertEqual(window.detail.name_label.text(), selected[0].siblingAtColumn(COLUMN_NAME).data())
        else:
            self.assertTrue(window.detail.placeholder.isVisible())

    def test_first_error_is_selected_even_if_engine_order_is_not_line_order(self):
        window = self.make_window()
        objects = (ObjectResult(9, "last_ok", "1", ()), ObjectResult(7, "late_err", "0", ("INVALID_SCALE",)),
                   ObjectResult(3, "first_err", "0", ("INVALID_SCALE",)), ObjectResult(2, "first_ok", "1", ()))
        result = mock.Mock(status="ok", input_error=None, objects=objects,
                           summary=ValidationSummary(total=4, valid=2, error=2))
        window._current_path = self.write("a.csv", GOOD)
        window._generation += 1
        window._on_succeeded(window._generation, result)
        self.assertEqual(window.state, "result")
        selected = window.table.selectionModel().selectedRows()
        self.assertEqual(selected[0].siblingAtColumn(COLUMN_NAME).data(), "first_err")
        self.assertEqual(window.detail.name_label.text(), "first_err")
        # no error at all: the first row (smallest line) is chosen
        ok_result = mock.Mock(status="ok", input_error=None, objects=(objects[0], objects[3]),
                              summary=ValidationSummary(total=2, valid=2, error=0))
        window._generation += 1  # (no new check is started: the slot is called directly)
        window._on_succeeded(window._generation, ok_result)
        self.assertEqual(window.table.selectionModel().selectedRows()[0].siblingAtColumn(COLUMN_NAME).data(),
                         "first_ok")

    def test_counts_use_thousands_separators(self):
        window = self.make_window()
        window._set_filter_counts((50000, 43956, 6044))
        self.assertEqual([b.text() for b in window.filter_buttons.values()],
                         ["전체 50,000", "정상 43,956", "오류 6,044"])
        window.card_total.set_value(1234567)
        window.card_valid.set_value(999)
        window.card_error.set_value(0)
        self.assertEqual(window.card_total.value_label.text(), "1,234,567")
        self.assertEqual(window.card_valid.value_label.text(), "999")
        self.assertEqual(window.card_error.value_label.text(), "0")
        window.card_total.set_value(None)
        self.assertEqual(window.card_total.value_label.text(), "-")

    def test_format_error_shows_guidance_panel_with_line(self):
        window = self.make_window()
        self.check(window, self.write("bad.csv", "name,scale\nSM_A,abc\n"))
        self.assertEqual(window.state, "error")
        self.assertEqual(window.body.currentIndex(), 1)
        self.assertEqual(window.problem_title.text(), "파일 형식을 확인해 주세요")
        self.assertIn("2번째 줄", window.problem_cause.text())
        self.assertIn("bad.csv", window.problem_file.text())
        self.assertTrue(window.rescan_button.isEnabled())
        self.assertTrue(window.choose_button.isEnabled())

    def test_invalid_utf8_guidance(self):
        window = self.make_window()
        path = self.dir / "latin.csv"
        path.write_bytes(b"name,scale\nSM_\xff,1\n")
        self.check(window, path)
        self.assertEqual(window.state, "error")
        text = window.problem_cause.text() + window.problem_fix.text()
        self.assertIn("CSV UTF-8(쉼표로 분리)", text)
        self.assertEqual(path.read_bytes(), b"name,scale\nSM_\xff,1\n")  # untouched

    def test_header_only_file(self):
        window = self.make_window()
        self.check(window, self.write("empty.csv", "name,scale\n"))
        self.assertEqual(window.state, "result")
        self.assertEqual(window.model.rowCount(), 0)
        self.assertIn("검사할 오브젝트가 없습니다", window.banner.text())
        self.assertTrue(window.empty_hint.isHidden())
        self.assertEqual(window.card_total.value_label.text(), "0")
        self.assertEqual(window.ratio_label.text(), "-")
        self.assertIn("항목을 선택하면", all_text(window.detail))

    # ------------------------------------------------------------------ choosing files
    def test_bad_selections_show_korean_notice(self):
        window = self.make_window()
        txt = self.write("a.txt", "x")
        folder = self.dir / "folder.csv"
        folder.mkdir()
        for path, expected in ((txt, ".csv"), (folder, "폴더"), (self.dir / "missing.csv", "찾을 수 없습니다")):
            self.assertFalse(window.open_file(path))
            self.assertEqual(window.state, "idle")
            self.assertTrue(window.notice.isVisible())
            self.assertIn(expected, window.notice.label.text())
            self.assertRegex(window.notice.label.text(), HANGUL_RE)

    def test_uppercase_extension_is_accepted(self):
        window = self.make_window()
        self.check(window, self.write("UPPER.CSV", GOOD))
        self.assertEqual(window.state, "result")

    def test_korean_and_space_path(self):
        window = self.make_window()
        folder = self.dir / "내 폴더 with space"
        folder.mkdir()
        self.check(window, self.write("한글 파일.csv", "name,scale\nSM_한글,1.0\nSM_A,1\n", folder))
        self.assertEqual(window.state, "result")
        self.assertEqual(window.result.summary.total, 2)
        self.assertEqual(window.file_label.full_text(), "한글 파일.csv")

    def test_sample_button_opens_menu_and_menu_item_uses_sample_file(self):
        # The button now opens a menu of four examples (see test_samples.py for all of them).
        folder = self.dir / "samples"
        folder.mkdir()
        self.write("02_invalid_scene.csv", MIXED, folder)
        window = self.make_window(samples_dir=folder)
        self.assertIs(window.drop_zone.sample_button.menu(), window.sample_menu)
        window.sample_actions["invalid"].trigger()
        wait_finished(window)
        self.assertEqual(window.state, "result")
        self.assertEqual(window.file_label.full_text(), "02_invalid_scene.csv (예제)")

    def test_repository_samples_exist_and_missing_sample_notice(self):
        self.assertIsNotNone(find_samples_dir())
        window = self.make_window(samples_dir=self.dir / "nope")
        window.open_sample()
        self.assertEqual(window.state, "idle")
        self.assertIn("예제 파일", window.notice.label.text())

    def test_choose_file_dialog(self):
        path = self.write("pick.csv", GOOD)
        window = self.make_window()
        with mock.patch("gui.main_window.QFileDialog.getOpenFileName", return_value=(str(path), "")):
            window.choose_file()
        wait_finished(window)
        self.assertEqual(window.state, "result")
        with mock.patch("gui.main_window.QFileDialog.getOpenFileName", return_value=("", "")):
            window.choose_file()  # cancelled: nothing changes
        self.assertEqual(window.state, "result")

    def test_drop_event_with_several_files_uses_first_csv(self):
        first = self.write("first.csv", GOOD)
        second = self.write("second.csv", MIXED)
        window = self.make_window()
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(first)), QUrl.fromLocalFile(str(second))])
        event = QDropEvent(QPointF(10, 10), Qt.DropAction.CopyAction, mime,
                           Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        window.dropEvent(event)
        self.assertIn("첫 번째 CSV", window.notice.label.text())
        wait_finished(window)
        self.assertEqual(window.file_label.full_text(), "first.csv")
        self.assertEqual(window.result.summary.total, 2)

    def test_drop_of_bad_things(self):
        window = self.make_window()
        folder = self.dir / "dir"
        folder.mkdir()
        window.handle_dropped_paths([folder])
        self.assertIn("폴더", window.notice.label.text())
        window.handle_dropped_paths([self.write("x.txt", "x")])
        self.assertIn(".csv", window.notice.label.text())
        window.handle_dropped_paths([self.dir / "gone.csv"])
        self.assertEqual(window.state, "idle")
        mime = QMimeData()
        mime.setText("just text")
        event = QDropEvent(QPointF(1, 1), Qt.DropAction.CopyAction, mime,
                           Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        window.dropEvent(event)
        self.assertIn("CSV 파일만", window.notice.label.text())

    # ------------------------------------------------------------------ filter / search
    def test_filter_and_search_and_empty_hint(self):
        window = self.make_window()
        self.check(window, self.write("mixed.csv", MIXED))
        window.filter_buttons["ok"].click()
        self.assertEqual(window.proxy.rowCount(), 2)
        window.filter_buttons["error"].click()
        self.assertEqual(window.proxy.rowCount(), 2)
        window.search_edit.setText("TREE")
        self.assertEqual(window.proxy.rowCount(), 1)
        window.search_edit.setText("zzz")
        self.assertEqual(window.proxy.rowCount(), 0)
        self.assertFalse(window.empty_hint.isHidden())
        self.assertIn("조건에 맞는 항목이 없습니다", window.empty_hint.text())
        self.assertIn("항목을 선택하면", all_text(window.detail))  # selection vanished with the row
        window.search_edit.setText("")
        window.filter_buttons["all"].click()
        self.assertEqual(window.proxy.rowCount(), 4)
        self.assertTrue(window.empty_hint.isHidden())

    # ------------------------------------------------------------------ rescan
    def test_rescan_reads_changed_file_and_leaves_no_old_results(self):
        path = self.write("edit.csv", MIXED)
        window = self.make_window()
        self.check(window, path)
        window.filter_buttons["error"].click()
        window.search_edit.setText("bad")
        self.assertEqual(window.proxy.rowCount(), 1)
        digest, mtime = sha(path), path.stat().st_mtime_ns

        self.assertEqual((sha(path), path.stat().st_mtime_ns), (digest, mtime))  # reading changes nothing
        window.rescan_button.click()
        # immediately after the click: old results are already gone
        self.assertEqual(window.state, "validating")
        self.assertEqual(window.model.rowCount(), 0)
        self.assertEqual(window.card_total.value_label.text(), "-")
        self.assertIn("항목을 선택하면", all_text(window.detail))
        wait_finished(window)
        self.assertEqual((sha(path), path.stat().st_mtime_ns), (digest, mtime))  # untouched by the check
        self.assertEqual(window.result.summary.error, 2)
        self.assertTrue(window.filter_buttons["error"].isChecked())  # filter kept on rescan
        self.assertEqual(window.search_edit.text(), "bad")

        # the user fixes the file elsewhere, then presses "다시 검사"
        path.write_bytes(GOOD.encode("utf-8"))
        window.rescan_button.click()
        wait_finished(window)
        self.assertEqual(window.result.summary.total, 2)
        self.assertEqual(window.model.rowCount(), 2)
        self.assertEqual(window.card_error.value_label.text(), "0")
        self.assertIn("모든 오브젝트가 정상입니다", window.banner.text())
        self.assertEqual(window.proxy.rowCount(), 2)  # kept filter would show 0 rows: reset to "all"
        self.assertTrue(window.filter_buttons["all"].isChecked())
        self.assertEqual(window.search_edit.text(), "")

    def test_new_file_resets_filters(self):
        window = self.make_window()
        self.check(window, self.write("mixed.csv", MIXED))
        window.filter_buttons["error"].click()
        window.search_edit.setText("x")
        self.check(window, self.write("other.csv", GOOD))
        self.assertTrue(window.filter_buttons["all"].isChecked())
        self.assertEqual(window.search_edit.text(), "")

    def test_rescan_after_file_deleted_shows_guidance(self):
        path = self.write("gone.csv", GOOD)
        window = self.make_window()
        self.check(window, path)
        path.unlink()
        window.rescan()
        wait_finished(window)
        self.assertEqual(window.state, "error")
        self.assertIn("파일을 열 수 없습니다", window.problem_title.text())
        self.assertEqual(window.model.rowCount(), 0)

    # ------------------------------------------------------------------ busy / failures
    def test_busy_state_blocks_second_check_then_timeout_message(self):
        client = EngineClient(self.slow_engine(), timeout_seconds=1.5)
        window = self.make_window(client)
        path = self.write("a.csv", GOOD)
        self.assertTrue(window.open_file(path))
        self.assertEqual(window.state, "validating")
        self.assertFalse(window.choose_button.isEnabled())
        self.assertFalse(window.rescan_button.isEnabled())
        self.assertFalse(window.progress.isHidden())
        self.assertEqual(window.progress.maximum(), 0)  # indeterminate
        self.assertFalse(window.open_file(path))  # second start is refused
        self.assertEqual(window.notice.label.text(), BUSY_TEXT)
        window.handle_dropped_paths([path])
        window.rescan()
        wait_finished(window)
        self.assertEqual(window.state, "error")
        self.assertIn("너무 오래", window.problem_title.text())
        self.assertTrue(window.progress.isHidden())
        self.assertTrue(window.choose_button.isEnabled())
        self.assertNotRegex(all_text(window), "(?i)timeout|timed out|Traceback|Error:")

    def test_missing_engine_message(self):
        window = self.make_window(EngineClient(self.dir / "no" / "engine.exe"))
        self.check(window, self.write("a.csv", GOOD))
        self.assertEqual(window.state, "error")
        self.assertIn("검사 엔진을 찾을 수 없습니다", window.problem_title.text())
        self.assertNotIn(str(self.dir), all_text(window))  # no path list on screen

    def test_engine_failure_message(self):
        bad = self.dir / "bad engine.cmd"
        bad.write_text("@echo off\r\nexit /b 7\r\n")
        window = self.make_window(EngineClient(bad, timeout_seconds=10))
        self.check(window, self.write("a.csv", GOOD))
        self.assertEqual(window.state, "error")
        self.assertIn("실행하지 못했습니다", window.problem_title.text())
        self.assertNotIn("exited", all_text(window))

    def test_unexpected_exception_is_shown_in_korean(self):
        client = mock.Mock()
        client.validate_file.side_effect = RuntimeError("secret internal detail")
        window = self.make_window(client)
        with self.assertLogs("gui.worker", level="ERROR"):
            self.check(window, self.write("a.csv", GOOD))
        self.assertEqual(window.state, "error")
        self.assertNotIn("secret", all_text(window))
        self.assertRegex(window.problem_title.text(), HANGUL_RE)

    def test_engine_runs_outside_gui_thread(self):
        seen = []
        real = EngineClient(ENGINE, timeout_seconds=20)

        class Spy:
            def validate_file(self, path):
                seen.append(threading.current_thread())
                return real.validate_file(path)

        window = self.make_window(Spy())
        self.check(window, self.write("a.csv", GOOD))
        self.assertEqual(len(seen), 1)
        self.assertIsNot(seen[0], threading.main_thread())

    def test_close_during_check_waits_for_timeout_and_leaves_no_engine_process(self):
        engine = self.slow_engine()
        timeout = 10  # generous: the first (slow) process lookup must still see the engine running
        window = self.make_window(EngineClient(engine, timeout_seconds=timeout))
        opened = time.monotonic()
        self.assertTrue(window.open_file(self.write("a.csv", GOOD)))
        generation = window._generation
        thread = window._thread
        self.assertTrue(thread.isRunning())
        # positive control: the helper really sees the fake engine while it runs. Retry until
        # shortly before the engine timeout, so a slow machine does not make this test flaky.
        deadline = opened + timeout - 3
        seen = 0
        while seen < 1 and time.monotonic() < deadline:
            seen = self._engine_processes(engine)
            if seen < 1:
                pump(100)
        self.assertGreaterEqual(seen, 1)

        finished = []
        window.validation_finished.connect(lambda: finished.append(True))
        with mock.patch.object(ValidationThread, "terminate") as terminate:
            started = time.monotonic()
            window.close()
            elapsed = time.monotonic() - started
        # (b) no fake-engine process is left behind (looked up right after closing)
        self.assertEqual(self._engine_processes(engine), 0)
        terminate.assert_not_called()  # (a) the thread is never killed from outside
        self.assertFalse(thread.isRunning())
        self.assertIsNone(window._thread)
        self.assertFalse(window.isVisible())
        # (c) close returned when the client's own timeout ended the engine call
        self.assertGreater(time.monotonic() - opened, timeout - 0.5)
        self.assertLess(elapsed, timeout + CLOSE_GRACE_SECONDS)
        good = EngineClient(ENGINE, timeout_seconds=20).validate_bytes(GOOD.encode("utf-8"))
        thread.succeeded.emit(generation, good)  # a late signal (the window disconnected: no effect)
        pump(100)  # queued signals (if any) must be ignored
        self.assertIsNone(window.result)
        self.assertEqual(finished, [])
        # a late result of the closed window's check is also ignored when a slot is called directly
        window._on_succeeded(generation, good)
        window._on_failed(generation, RuntimeError("late"))
        pump(50)
        self.assertIsNone(window.result)
        self.assertEqual(finished, [])
        self.assertNotEqual(window.state, "error")

    def test_close_wait_is_longer_than_engine_timeout(self):
        self.assertGreater(CLOSE_WAIT_MS, ENGINE_TIMEOUT_SECONDS * 1000)
        self.assertEqual(CLOSE_WAIT_MS, (ENGINE_TIMEOUT_SECONDS + CLOSE_GRACE_SECONDS) * 1000)
        window = self.make_window(EngineClient(ENGINE, timeout_seconds=7))
        self.assertEqual(window._close_wait_ms(), (7 + CLOSE_GRACE_SECONDS) * 1000)
        self.assertEqual(self.make_window(mock.Mock())._close_wait_ms(), CLOSE_WAIT_MS)

    def test_thread_that_cannot_stop_in_time_is_kept_alive_not_destroyed(self):
        release = threading.Event()

        class Stubborn:
            timeout_seconds = 0.05  # (the close wait = this + CLOSE_GRACE_SECONDS, patched below)

            def validate_file(self, path):
                release.wait(30)  # ignores the timeout: the "wait did not finish" case
                raise RuntimeError("released")

        window = self.make_window(Stubborn())
        self.assertTrue(window.open_file(self.write("a.csv", GOOD)))
        thread = window._thread
        self.assertTrue(thread.isRunning())
        before = len(main_window_module._STUCK_THREADS)
        try:
            with mock.patch.object(main_window_module, "CLOSE_GRACE_SECONDS", 0.05), \
                    mock.patch.object(ValidationThread, "terminate") as terminate, \
                    self.assertLogs("gui.main_window", level="ERROR"):
                started = time.monotonic()
                window.close()
                self.assertLess(time.monotonic() - started, 5)
            terminate.assert_not_called()
            self.assertTrue(thread.isRunning())  # still running, but referenced: it is not destroyed
            self.assertEqual(len(main_window_module._STUCK_THREADS), before + 1)
            self.assertIn(thread, main_window_module._STUCK_THREADS)
            self.assertIsNone(window._thread)
            self.assertFalse(window.isVisible())
            window.shutdown_thread()  # a second call (e.g. aboutToQuit after closeEvent) is harmless
            self.assertEqual(len(main_window_module._STUCK_THREADS), before + 1)
        finally:  # always clean up: let the thread end and drop the reference
            release.set()
            thread.wait(10000)
            if thread in main_window_module._STUCK_THREADS:
                main_window_module._STUCK_THREADS.remove(thread)
        self.assertFalse(thread.isRunning())

    def test_shutdown_thread_is_idempotent(self):
        window = self.make_window()
        window.shutdown_thread()  # nothing running
        self.assertTrue(window.open_file(self.write("a.csv", GOOD)))
        thread = window._thread
        window.shutdown_thread()
        window.shutdown_thread()
        window.close()  # closeEvent calls it a third time
        self.assertFalse(thread.isRunning())
        self.assertIsNone(window._thread)

    def test_quit_without_closing_the_window_stops_the_thread_safely(self):
        script = (
            "import os, sys, threading\n"
            "os.environ['QT_QPA_PLATFORM'] = 'offscreen'\n"
            "sys.path.insert(0, sys.argv[1])\n"
            "from pathlib import Path\n"
            "from PySide6.QtCore import QTimer\n"
            "from PySide6.QtWidgets import QApplication\n"
            "from gui.engine_client import EngineClient\n"
            "from gui.main_window import MainWindow\n"
            "import time\n"
            "real = EngineClient(Path(sys.argv[2]), timeout_seconds=20)\n"
            "class Slow:\n"
            "    timeout_seconds = 5\n"
            "    def validate_file(self, path):\n"
            "        time.sleep(1.0)\n"
            "        return real.validate_file(path)\n"
            "app = QApplication([])\n"
            "window = MainWindow(Slow())\n"
            "if sys.argv[4] == 'connect':\n"
            "    from gui.app import install_quit_cleanup\n"
            "    install_quit_cleanup(app, window)\n"
            "window.show()\n"
            "assert window.open_file(Path(sys.argv[3]))\n"
            "thread = window._thread\n"
            "QTimer.singleShot(200, app.quit if sys.argv[5] == 'quit' else (lambda: app.exit(0)))\n"
            "code = app.exec()\n"
            "try:\n"
            "    running = thread.isRunning()\n"
            "except RuntimeError:  # the Qt object was already deleted: it has stopped\n"
            "    running = False\n"
            "print('running_after_quit', running)\n"
            "sys.stdout.flush()\n"
            "sys.exit(code)\n")
        csv_path = self.write("q.csv", GOOD)

        def run(connect: str, how: str) -> subprocess.CompletedProcess:
            return subprocess.run(
                [sys.executable, "-I", "-c", script, str(REPO_ROOT), str(ENGINE), str(csv_path), connect, how],
                capture_output=True, text=True, timeout=60, cwd=str(self.dir))

        # app.exit() does not close windows (no closeEvent): only aboutToQuit can clean up
        for how in ("exit", "quit"):
            done = run("connect", how)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn("running_after_quit False", done.stdout, how)  # finished before the process ended
            self.assertNotIn("Destroyed while thread is still running", done.stderr)
        # negative control: without the aboutToQuit connection app.exit() leaves the thread running
        control = run("none", "exit")
        self.assertIn("running_after_quit True", control.stdout, control.stderr + control.stdout)
        # app.quit() closes the windows first, so closeEvent already protects that path
        self.assertIn("running_after_quit False", run("none", "quit").stdout)

    def test_outdated_generation_is_ignored_while_running(self):
        window = self.make_window()
        self.assertTrue(window.open_file(self.write("a.csv", GOOD)))
        generation = window._generation
        window._on_failed(generation - 1, RuntimeError("old"))
        window._on_succeeded(generation + 1, None)  # would crash if it were not ignored
        self.assertEqual(window.state, "validating")
        self.assertIsNotNone(window._thread)
        wait_finished(window)
        self.assertEqual(window.state, "result")
        self.assertIsNone(window._thread)

    def test_error_inside_result_slot_recovers_to_error_screen(self):
        window = self.make_window()
        events = []
        window.validation_finished.connect(lambda: events.append(window.state))
        with mock.patch.object(MainWindow, "_show_result", side_effect=RuntimeError("secret boom")):
            with self.assertLogs("gui.main_window", level="ERROR"):
                self.check(window, self.write("a.csv", GOOD))
        self.assertEqual(window.state, "error")
        self.assertEqual(events, ["error"])
        self.assertIsNone(window.result)
        self.assertEqual(window.model.rowCount(), 0)
        self.assertTrue(window.choose_button.isEnabled())
        self.assertTrue(window.rescan_button.isEnabled())
        self.assertTrue(window.progress.isHidden())
        self.assertIn("예상하지 못한 오류", window.problem_title.text())
        self.assertNotIn("secret", all_text(window))
        self.check(window, window._current_path)  # the next check works normally
        self.assertEqual(window.state, "result")
        self.assertEqual(window.result.summary.total, 2)

    def test_error_inside_failure_slot_recovers(self):
        window = self.make_window(EngineClient(self.dir / "none.exe"))
        with mock.patch("gui.main_window.engine_error_message", side_effect=RuntimeError("x")):
            with self.assertLogs("gui.main_window", level="ERROR"):
                with mock.patch.object(MainWindow, "_show_problem", side_effect=[RuntimeError("y"), None]):
                    self.check(window, self.write("a.csv", GOOD))
        self.assertEqual(window.state, "idle")  # even the error screen failed: back to the start screen
        self.assertTrue(window.choose_button.isEnabled())
        self.assertRegex(window.notice.label.text(), HANGUL_RE)
        self.assertIn("예상하지 못한 오류", window.notice.label.text())

    def test_result_without_summary_is_handled(self):
        window = self.make_window()
        broken = mock.Mock(status="ok", input_error=None, summary=None, objects=())
        window._current_path = self.write("a.csv", GOOD)
        window._generation += 1
        with self.assertLogs("gui.main_window", level="ERROR"):
            window._on_succeeded(window._generation, broken)
        self.assertEqual(window.state, "error")
        self.assertIsNone(window.result)

    def test_empty_path_says_file_not_found(self):
        window = self.make_window()
        for empty in ("", "   "):
            self.assertFalse(window.open_file(empty))
            self.assertIn("파일을 찾을 수 없습니다", window.notice.label.text())
            self.assertNotIn("폴더", window.notice.label.text())
        self.assertEqual(window.state, "idle")

    def test_missing_engine_message_has_no_developer_instructions(self):
        window = self.make_window(EngineClient(self.dir / "no" / "engine.exe"))
        with self.assertLogs("gui.main_window", level="ERROR") as logs:
            self.check(window, self.write("a.csv", GOOD))
        text = all_text(window)
        for word in ("check-build", "scripts", "scene-validator", "build"):  # SceneValidator.exe is fine
            self.assertNotIn(word, text)
        self.assertIn("ZIP 파일을 다시 압축 해제한 뒤 SceneValidator.exe를 실행해 주세요.", text)
        self.assertIn("check-build", "\n".join(logs.output))  # the hint goes to the log only

    # ------------------------------------------------------------------ keyboard / widgets
    def shortcuts(self, window: MainWindow) -> dict[str, QShortcut]:
        return {s.key().toString(): s for s in window.findChildren(QShortcut)}

    def test_shortcuts(self):
        window = self.make_window()
        keys = self.shortcuts(window)
        self.assertEqual(set(keys), {"Ctrl+O", "F5", "Ctrl+F"})
        self.assertIn("Ctrl+O", window.choose_button.toolTip())
        self.assertIn("F5", window.rescan_button.toolTip())
        self.assertIn("Ctrl+F", window.search_edit.placeholderText())
        # nothing checked yet: F5 and Ctrl+F do nothing
        keys["F5"].activated.emit()
        keys["Ctrl+F"].activated.emit()
        self.assertEqual(window.state, "idle")
        self.assertIsNot(window.focusWidget(), window.search_edit)
        # Ctrl+O opens the file dialog
        path = self.write("pick.csv", GOOD)
        with mock.patch("gui.main_window.QFileDialog.getOpenFileName", return_value=(str(path), "")) as dialog:
            keys["Ctrl+O"].activated.emit()
        dialog.assert_called_once()
        wait_finished(window)
        self.assertEqual(window.state, "result")
        keys["Ctrl+F"].activated.emit()
        self.assertIs(window.focusWidget(), window.search_edit)
        keys["F5"].activated.emit()  # rescan
        self.assertEqual(window.state, "validating")
        keys["F5"].activated.emit()  # busy: ignored silently (no "please wait" notice)
        self.assertFalse(window.notice.isVisible())
        wait_finished(window)
        self.assertEqual(window.state, "result")

    def test_dropping_a_file_on_the_search_box_opens_it(self):
        path = self.write("drop.csv", GOOD)
        window = self.make_window()
        self.check(window, self.write("first.csv", MIXED))
        self.assertFalse(window.search_edit.acceptDrops())
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(path))])
        with warnings.catch_warnings():  # Qt marks this (only available) constructor as deprecated
            warnings.simplefilter("ignore", DeprecationWarning)
            enter = QDragEnterEvent(QPoint(5, 5), Qt.DropAction.CopyAction, mime,
                                    Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        APP.sendEvent(window.search_edit, enter)  # events travel up to the window
        self.assertTrue(enter.isAccepted())
        drop = QDropEvent(QPointF(5, 5), Qt.DropAction.CopyAction, mime,
                          Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        APP.sendEvent(window.search_edit, drop)
        self.assertEqual(window.search_edit.text(), "")  # no path pasted into the box
        wait_finished(window)
        self.assertEqual(window.file_label.full_text(), "drop.csv")

    def test_filter_buttons_are_wide_enough_for_big_counts(self):
        APP.setStyleSheet(load_stylesheet())
        self.addCleanup(APP.setStyleSheet, "")
        window = self.make_window()
        for counts in ((100, 60, 40), (1000, 600, 400), (50000, 43956, 6044)):
            window._set_filter_counts(counts)
            pump(20)
            for button in window.filter_buttons.values():
                bold = QFont(button.font())
                bold.setBold(True)
                needed = QFontMetrics(bold).horizontalAdvance(button.text()) + SEGMENT_EXTRA_WIDTH
                self.assertGreaterEqual(button.minimumWidth(), needed, button.text())
        for button in window.filter_buttons.values():
            self.assertTrue(button.text())

    def test_toolbar_icons_are_drawn_single_color_icons(self):
        window = self.make_window()
        for button in (window.choose_button, window.rescan_button, window.sample_button,
                       window.save_button):
            icon = button.icon()
            normal = icon.pixmap(16, 16).toImage()
            disabled = icon.pixmap(16, 16, mode=icon.Mode.Disabled).toImage()
            colors = {normal.pixelColor(x, y).name() for x in range(16) for y in range(16)
                      if normal.pixelColor(x, y).alpha() == 255}
            self.assertEqual(colors, {"#f1f5f9"})  # only the text color
            gray = {disabled.pixelColor(x, y).name() for x in range(16) for y in range(16)
                    if disabled.pixelColor(x, y).alpha() == 255}
            self.assertEqual(gray, {"#64748b"})

    def test_compact_layout_for_low_windows(self):
        window = self.make_window()
        window.resize(1100, 720)
        pump(50)
        self.assertFalse(window._compact)
        self.assertFalse(window.card_total.value_label.property("compact"))
        window.resize(860, 560)
        pump(50)
        self.assertTrue(window._compact)
        self.assertTrue(window.card_total.value_label.property("compact"))
        window.resize(1100, 720)
        pump(50)
        self.assertFalse(window._compact)

    def test_header_sort_and_new_result_resets_to_line_order(self):
        path = self.write("mixed.csv", MIXED)
        window = self.make_window()
        self.check(window, path)
        header = window.table.horizontalHeader()
        selected_name = window.detail.name_label.text()  # first error row is selected
        window.table.sortByColumn(COLUMN_NAME, Qt.SortOrder.DescendingOrder)
        order = [window.proxy.index(r, COLUMN_NAME).data() for r in range(window.proxy.rowCount())]
        self.assertEqual(order, ["SM_Tree", "SM_B", "SM_A", "bad name"])
        self.assertEqual(window.detail.name_label.text(), selected_name)
        selection = window.table.selectionModel().selectedRows()
        self.assertEqual(len(selection), 1)
        self.assertEqual(selection[0].siblingAtColumn(COLUMN_NAME).data(), selected_name)
        window.table.sortByColumn(COLUMN_SCALE, Qt.SortOrder.AscendingOrder)
        scales = [window.proxy.index(r, COLUMN_SCALE).data() for r in range(window.proxy.rowCount())]
        self.assertEqual(scales, ["0.0", "0", "1.0", "2"])
        window.rescan_button.click()
        wait_finished(window)
        self.assertEqual((header.sortIndicatorSection(), header.sortIndicatorOrder()),
                         (COLUMN_LINE, Qt.SortOrder.AscendingOrder))
        lines = [window.proxy.index(r, COLUMN_LINE).data() for r in range(window.proxy.rowCount())]
        self.assertEqual(lines, ["2", "3", "4", "5"])

    @staticmethod
    def _engine_processes(engine: Path) -> int:
        command = ("(Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'cmd.exe' -and $_.CommandLine -like '*%s*' } "
                   "| Measure-Object).Count" % engine.name)
        out = subprocess.run(["powershell", "-NoProfile", "-Command", command],
                             capture_output=True, text=True, timeout=60).stdout
        return int(out.strip() or 0)

    # ------------------------------------------------------------------ large data
    def test_large_file_keeps_the_window_responsive(self):
        rows = ["name,scale"]
        for i in range(50000):
            rows.append("SM_Obj_%d,%s" % (i, "1.0" if i % 5 else "0"))
        path = self.write("big.csv", "\n".join(rows) + "\n")
        window = self.make_window()
        gaps: list[float] = []
        last = [time.monotonic()]

        def tick() -> None:  # a 16 ms timer: a long gap means the GUI thread was blocked
            now = time.monotonic()
            gaps.append(now - last[0])
            last[0] = now

        ticker = QTimer()
        ticker.setInterval(16)
        ticker.timeout.connect(tick)
        ticker.start()
        started = time.monotonic()
        self.check(window, path)
        shown = time.monotonic() - started
        pump(50)
        ticker.stop()
        self.assertEqual(window.result.summary.total, 50000)
        self.assertEqual(window.result.summary.error, 10000)
        self.assertEqual(window.model.rowCount(), 50000)
        self.assertLess(shown, 15)
        # before the fix the GUI thread froze for about 6 seconds while showing the result
        self.assertLess(max(gaps), 3.0, "GUI thread was blocked for %.2f s" % max(gaps))

        def timed(action) -> float:
            begin = time.monotonic()
            action()
            pump(10)
            return time.monotonic() - begin

        self.assertLess(timed(lambda: window.filter_buttons["ok"].click()), 3)
        self.assertEqual(window.proxy.rowCount(), 40000)
        self.assertLess(timed(lambda: window.filter_buttons["all"].click()), 3)
        self.assertLess(timed(lambda: window.filter_buttons["error"].click()), 3)
        window.search_edit.setText("obj_4")
        self.assertGreater(window.proxy.rowCount(), 0)
        self.assertLess(window.proxy.rowCount(), 10000)
        window.search_edit.clear()
        window.filter_buttons["all"].click()
        for column in (COLUMN_NAME, 3, COLUMN_SCALE, COLUMN_LINE):
            self.assertLess(timed(lambda: window.table.sortByColumn(column, Qt.SortOrder.DescendingOrder)),
                            3, "sort column %d" % column)
        self.assertEqual(window.proxy.rowCount(), 50000)


if __name__ == "__main__":
    unittest.main()
