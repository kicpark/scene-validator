"""Window tests for step 6: start screen, durations, detail guides and saving the report.

Real engine (build\\scene-validator.exe), offscreen Qt, temporary folders only.
"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import csv
import io
import itertools
import tempfile
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from PySide6.QtCore import QEventLoop, QTimer, Qt
from PySide6.QtWidgets import QLabel

from gui import exporter
from gui import main_window as main_window_module
from gui.engine_client import EngineClient
from gui.main_window import SAVING_TEXT, MainWindow
from gui.tests.test_main_window import (
    ENGINE, GOOD, HANGUL_RE, MIXED, all_text, pump, sha, wait_finished,
)

DUPS = "name,scale\nSM_Tree,1\nSM_Tree,2\nSM_B,0\nbad name,-2.0\n"


def file_state(path: Path):
    return sha(path), path.stat().st_mtime_ns


def read_report(path: Path):
    return list(csv.reader(io.StringIO(path.read_bytes().decode("utf-8-sig"), newline="")))


def wait_export(window: MainWindow, timeout_ms: int = 20000) -> None:
    deadline = time.monotonic() + timeout_ms / 1000
    while window._saving and time.monotonic() < deadline:
        pump(20)
    assert not window._saving, "save did not finish in time"
    pump(20)


class StepClock:
    """Each call returns the next multiple of `step`: deterministic 'durations' for tests."""

    def __init__(self, step=0.25):
        self._counter = itertools.count()
        self._lock = threading.Lock()
        self._step = step

    def __call__(self):
        with self._lock:
            return next(self._counter) * self._step


@unittest.skipUnless(ENGINE.is_file(), "build\\scene-validator.exe is missing (run scripts\\check-build.cmd)")
class Step6WindowTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.out = self.dir / "out"
        self.out.mkdir()
        self.windows = []

    def tearDown(self):
        for window in self.windows:
            window.close()
        pump(10)
        self._tmp.cleanup()

    def make_window(self, **kwargs) -> MainWindow:
        window = MainWindow(EngineClient(ENGINE, timeout_seconds=20), **kwargs)
        window.show()
        self.windows.append(window)
        return window

    def write(self, name: str, text: str) -> Path:
        path = self.dir / name
        path.write_bytes(text.encode("utf-8"))
        return path

    def checked(self, text=MIXED, name="scene.csv", **kwargs):
        window = self.make_window(**kwargs)
        path = self.write(name, text)
        self.assertTrue(window.open_file(path))
        wait_finished(window)
        return window, path

    def leftovers(self):
        return [p.name for p in self.out.iterdir() if p.name.endswith(".tmp")]

    # ------------------------------------------------------------------ start screen
    def test_start_screen_has_title_description_and_three_cards(self):
        window = self.make_window()
        text = all_text(window)
        self.assertIn("3D 오브젝트 검사", text)
        self.assertIn("제작 과정에서 발생하는 오브젝트 설정 오류를 자동으로 찾아보세요.", text)
        pairs = [(c.title_label.text(), c.text_label.text()) for c in window.feature_cards]
        self.assertEqual(pairs, [("이름 규칙", "오브젝트 명명 규칙 검사"),
                                 ("중복 검사", "동일한 이름의 오브젝트 탐지"),
                                 ("크기 검사", "Scale 유효성 검사")])
        self.assertIn("수정되지 않습니다", text)  # the "source file is not changed" notice stays
        self.assertTrue(window.drop_zone.sample_button.isEnabled())
        self.assertTrue(window.drop_zone.choose_button.isEnabled())
        self.assertLessEqual(window.drop_zone.maximumHeight(), 300)

    def test_start_screen_fits_the_minimum_window_size(self):
        window = self.make_window()
        window.resize(860, 560)
        pump(100)
        page = window.stack.currentWidget()
        self.assertLessEqual(page.minimumSizeHint().height(), page.height())
        self.assertLessEqual(page.minimumSizeHint().width(), page.width())
        for label in window.findChildren(QLabel):
            if label.isVisible() and label.text() and not label.wordWrap() and label.pixmap().isNull():
                needed = label.fontMetrics().horizontalAdvance(label.text())
                self.assertLessEqual(needed, label.width() + 2, label.text())

    # ------------------------------------------------------------------ durations
    def test_durations_use_the_injected_clock_and_two_intervals(self):
        # clock calls in order: request (1st), worker start (2nd), worker stop (3rd), result shown (4th)
        window, _ = self.checked(clock=StepClock(0.25))
        self.assertEqual(window.status_label.text(), "검사 완료 · 0.75초")  # request -> screen filled in
        self.assertEqual(window.engine_label.text(), "엔진 0.25초")  # the engine call only
        self.assertIn("전체 0.75초", window.status_widget.toolTip())
        self.assertIn("엔진 0.25초", window.status_widget.toolTip())
        self.assertTrue(window.status_widget.isVisible())
        self.assertIn("scene.csv", window.file_label.full_text())

    def test_duration_with_real_clock_is_small_and_consistent(self):
        window, _ = self.checked()
        self.assertRegex(window.status_label.text(), r"^검사 완료 · \d+\.\d\d초$")
        self.assertLessEqual(window._engine_seconds, window._total_seconds)
        self.assertGreater(window._engine_seconds, 0)

    def test_header_only_file_shows_a_duration(self):
        window, _ = self.checked("name,scale\n", clock=StepClock())
        self.assertEqual(window.state, "result")
        self.assertTrue(window.status_label.text().startswith("검사 완료 · "))

    def test_input_error_shows_stopped_with_duration(self):
        window, _ = self.checked("wrong,header\n", clock=StepClock())
        self.assertEqual(window.state, "error")
        self.assertTrue(window.status_label.text().startswith("검사 중단 · "))
        self.assertTrue(window.status_widget.isVisible())

    def test_duration_disappears_while_checking_again(self):
        window, _ = self.checked()
        window.rescan_button.click()
        self.assertEqual(window.state, "validating")
        self.assertEqual(window.status_label.text(), "")
        self.assertFalse(window.status_widget.isVisible())
        wait_finished(window)
        self.assertTrue(window.status_label.text())

    def test_engine_failure_shows_stopped(self):
        window = self.make_window(clock=StepClock())
        missing = MainWindow(EngineClient(self.dir / "none.exe", timeout_seconds=5), clock=StepClock())
        missing.show()
        self.windows.append(missing)
        missing.open_file(self.write("a.csv", GOOD))
        wait_finished(missing)
        self.assertEqual(missing.state, "error")
        self.assertTrue(missing.status_label.text().startswith("검사 중단"))

    # ------------------------------------------------------------------ detail panel guides
    def test_detail_panel_shows_the_concrete_guide(self):
        window, _ = self.checked()
        text = all_text(window.detail)  # first error (line 3, SM_Tree, 0.0) is selected
        self.assertIn("SM_Tree", text)
        self.assertIn("오브젝트의 크기가 0으로 설정되어 있습니다.", text)
        self.assertIn("CSV 파일의 3번째 줄에서 Scale을 0보다 큰 값으로 변경한 후 다시 검사하세요.", text)
        self.assertIn("현재 값", text)
        self.assertIn("수정 예시", text)
        self.assertIn("1.0", text)

    def test_detail_panel_names_the_other_duplicate_lines(self):
        window, _ = self.checked(DUPS)
        window.search_edit.setText("SM_Tree")
        window.table.selectRow(0)
        text = all_text(window.detail)
        self.assertIn("다른 줄 번호: 3", text)  # the other SM_Tree line (selected: line 2)

    # ------------------------------------------------------------------ save button state
    def test_save_button_enabled_only_with_a_result(self):
        window = self.make_window()
        self.assertFalse(window.save_button.isEnabled())  # start screen
        path = self.write("a.csv", MIXED)
        window.open_file(path)
        self.assertEqual(window.state, "validating")
        self.assertFalse(window.save_button.isEnabled())  # checking
        wait_finished(window)
        self.assertTrue(window.save_button.isEnabled())
        window.rescan_button.click()
        self.assertFalse(window.save_button.isEnabled())
        wait_finished(window)
        window.open_file(self.write("bad.csv", "x,y\n"))
        wait_finished(window)
        self.assertEqual(window.state, "error")
        self.assertFalse(window.save_button.isEnabled())  # error screen
        window.open_file(self.write("empty.csv", "name,scale\n"))
        wait_finished(window)
        self.assertEqual(window.state, "result")
        self.assertFalse(window.save_button.isEnabled())  # nothing to save in a header-only file
        self.assertFalse(window.export_report(exporter.SCOPE_ALL, self.out / "x.csv"))
        self.assertFalse((self.out / "x.csv").exists())

    def test_save_menu_shows_counts_for_each_scope(self):
        window, _ = self.checked()
        window.filter_buttons["ok"].click()
        window._update_save_menu()
        self.assertEqual(window.save_actions[exporter.SCOPE_ALL].text(), "전체 검사 결과 (4행)")
        self.assertEqual(window.save_actions[exporter.SCOPE_ERRORS].text(), "오류 항목만 (2행)")
        self.assertEqual(window.save_actions[exporter.SCOPE_FILTERED].text(), "현재 필터링된 결과 (2행)")

    # ------------------------------------------------------------------ saving
    def save(self, window, scope, name="r.csv"):
        dest = self.out / name
        started = window.export_report(scope, dest)
        self.assertTrue(started)
        wait_export(window)
        return dest

    def test_save_all_errors_only_and_filtered(self):
        window, source = self.checked()
        before = file_state(source)
        rows = read_report(self.save(window, exporter.SCOPE_ALL, "all.csv"))
        self.assertEqual(tuple(rows[0]), exporter.COLUMNS)
        self.assertEqual([r[0] for r in rows[1:]], ["2", "3", "4", "5"])
        rows = read_report(self.save(window, exporter.SCOPE_ERRORS, "err.csv"))
        self.assertEqual([r[0] for r in rows[1:]], ["3", "4"])
        self.assertTrue(all(r[3] == "오류" for r in rows[1:]))
        self.assertEqual(rows[2][4], "INVALID_NAME; INVALID_SCALE")  # two errors, one row
        # filtered: status filter + search + the table's sort order (name, descending)
        window.filter_buttons["error"].click()
        window.table.sortByColumn(1, Qt.SortOrder.DescendingOrder)
        rows = read_report(self.save(window, exporter.SCOPE_FILTERED, "filtered.csv"))
        self.assertEqual([r[1] for r in rows[1:]], ["SM_Tree", "bad name"])
        window.filter_buttons["all"].click()
        window.search_edit.setText("sm_")
        window.table.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        rows = read_report(self.save(window, exporter.SCOPE_FILTERED, "search.csv"))
        self.assertEqual([r[1] for r in rows[1:]], ["SM_A", "SM_Tree", "SM_B"])
        self.assertEqual(file_state(source), before)  # source content and modification time unchanged
        self.assertEqual(self.leftovers(), [])

    def test_success_message_and_open_folder_button(self):
        window, _ = self.checked()
        dest = self.save(window, exporter.SCOPE_ALL, "한글 보고서.csv")
        self.assertTrue(window.notice.isVisible())
        self.assertIn("저장했습니다", window.notice.label.text())
        self.assertIn("한글 보고서.csv", window.notice.label.text())
        self.assertIn("(4행)", window.notice.label.text())
        self.assertTrue(window.notice.action_button.isVisible())
        self.assertEqual(window.notice.action_button.text(), "저장 폴더 열기")
        with mock.patch.object(main_window_module.QDesktopServices, "openUrl", return_value=True) as opened:
            window.notice.action_button.click()
        url = opened.call_args[0][0]
        self.assertEqual(Path(url.toLocalFile()), dest.parent)
        self.assertTrue(window.save_button.isEnabled())
        self.assertEqual(window._save_dir, self.out)

    def test_opening_the_folder_can_fail_with_a_korean_notice(self):
        window, _ = self.checked()
        with mock.patch.object(main_window_module.QDesktopServices, "openUrl", return_value=False):
            self.assertFalse(window.open_folder(self.out))
        self.assertRegex(window.notice.label.text(), HANGUL_RE)

    def test_cancelling_the_dialog_is_silent(self):
        window, _ = self.checked()
        window.notice.hide()
        with mock.patch.object(window, "_ask_save_path", return_value=None) as ask:
            self.assertFalse(window.export_report(exporter.SCOPE_ALL))
        ask.assert_called_once()
        self.assertFalse(window.notice.isVisible())
        self.assertFalse(window._saving)
        self.assertIsNone(window._save_thread)

    def test_dialog_is_used_with_a_time_based_default_name(self):
        window, _ = self.checked(now=lambda: datetime(2026, 12, 19, 9, 30, 0))
        dest = self.out / "dialog.csv"
        with mock.patch.object(main_window_module.QFileDialog, "getSaveFileName",
                               return_value=(str(dest), "")) as dialog:
            self.assertTrue(window.export_report(exporter.SCOPE_ERRORS))
        wait_export(window)
        proposed = Path(dialog.call_args[0][2])
        self.assertEqual(proposed.name, "scene_validation_report_20261219_093000.csv")
        self.assertNotEqual(proposed.parent, self.dir)  # not the source folder by default
        self.assertTrue(dest.is_file())

    def test_dialog_result_without_extension_gets_csv(self):
        window, _ = self.checked()
        with mock.patch.object(main_window_module.QFileDialog, "getSaveFileName",
                               return_value=(str(self.out / "noext"), "")):
            self.assertTrue(window.export_report(exporter.SCOPE_ALL))
        wait_export(window)
        self.assertTrue((self.out / "noext.csv").is_file())

    def test_zero_filtered_results_show_a_notice_and_create_no_file(self):
        window, _ = self.checked()
        window.search_edit.setText("no such object")
        self.assertEqual(window.proxy.rowCount(), 0)
        with mock.patch.object(window, "_ask_save_path") as ask:
            self.assertFalse(window.export_report(exporter.SCOPE_FILTERED))
        ask.assert_not_called()
        self.assertIn("0건", window.notice.label.text())
        self.assertEqual(list(self.out.iterdir()), [])
        self.assertTrue(window.save_button.isEnabled())

    def test_errors_only_without_errors_shows_a_notice(self):
        window, _ = self.checked(GOOD)
        self.assertFalse(window.export_report(exporter.SCOPE_ERRORS, self.out / "e.csv"))
        self.assertIn("오류 항목이 없어", window.notice.label.text())
        self.assertFalse((self.out / "e.csv").exists())

    def test_existing_file_asks_before_overwriting(self):
        window, _ = self.checked()
        dest = self.out / "exists.csv"
        dest.write_text("old", encoding="utf-8")
        with mock.patch.object(window, "_confirm_overwrite", return_value=False) as ask:
            self.assertFalse(window.export_report(exporter.SCOPE_ALL, dest))
        ask.assert_called_once()
        self.assertEqual(dest.read_text(encoding="utf-8"), "old")
        self.assertFalse(window._saving)
        with mock.patch.object(window, "_confirm_overwrite", return_value=True):
            self.assertTrue(window.export_report(exporter.SCOPE_ALL, dest))
        wait_export(window)
        self.assertEqual(len(read_report(dest)), 5)

    def test_new_file_does_not_ask(self):
        window, _ = self.checked()
        with mock.patch.object(window, "_confirm_overwrite") as ask:
            self.assertTrue(window.export_report(exporter.SCOPE_ALL, self.out / "fresh.csv"))
        wait_export(window)
        ask.assert_not_called()

    def test_source_csv_cannot_be_the_destination(self):
        window, source = self.checked()
        before = file_state(source)
        for dest in (source, Path(str(source).upper()), source.parent / "." / source.name):
            with mock.patch.object(window, "_confirm_overwrite") as ask:
                self.assertFalse(window.export_report(exporter.SCOPE_ALL, dest))
            ask.assert_not_called()
            self.assertIn("원본", window.notice.label.text())
            self.assertFalse(window._saving)
        self.assertEqual(file_state(source), before)

    def test_source_is_protected_again_at_write_time(self):
        """The dialog check passed, but the 2nd check (inside the writer) still refuses."""
        window, source = self.checked()
        before = file_state(source)
        real = exporter.check_destination
        calls = []

        def check(dest, protected):
            calls.append(1)
            if len(calls) >= 2:
                raise exporter.ProtectedPathError("원본과 같은 파일입니다.")
            real(dest, protected)

        with mock.patch.object(exporter, "check_destination", check):
            self.assertTrue(window.export_report(exporter.SCOPE_ALL, self.out / "late.csv"))
            wait_export(window)
        self.assertIn("원본", window.notice.label.text())
        self.assertFalse((self.out / "late.csv").exists())
        self.assertEqual(file_state(source), before)
        self.assertEqual(self.leftovers(), [])

    def test_missing_folder_and_failed_write_show_korean_messages(self):
        window, _ = self.checked()
        self.assertFalse(window.export_report(exporter.SCOPE_ALL, self.out / "nope" / "r.csv"))
        self.assertIn("폴더", window.notice.label.text())
        with mock.patch.object(exporter, "_replace", side_effect=PermissionError(13, "denied")):
            self.assertTrue(window.export_report(exporter.SCOPE_ALL, self.out / "r.csv"))
            wait_export(window)
        self.assertRegex(window.notice.label.text(), HANGUL_RE)
        self.assertNotIn("denied", window.notice.label.text())
        self.assertTrue(window.notice.isVisible())
        self.assertEqual(self.leftovers(), [])
        self.assertTrue(window.save_button.isEnabled())  # the user can try again

    def test_unexpected_exception_in_the_writer_is_reported_in_korean(self):
        window, _ = self.checked()
        with mock.patch.object(exporter, "save_report", side_effect=RuntimeError("boom")):
            window.export_report(exporter.SCOPE_ALL, self.out / "r.csv")
            wait_export(window)
        self.assertIn("예상하지 못한", window.notice.label.text())
        self.assertNotIn("boom", window.notice.label.text())
        self.assertFalse(window._saving)

    # ------------------------------------------------------------------ running save
    def blocking_save(self):
        """A save_report replacement that waits for `release` (or for the cancel request)."""
        release = threading.Event()
        started = threading.Event()
        saw_cancel = threading.Event()

        def fake(objects, dest, protected=(), all_objects=None, should_cancel=None):
            started.set()
            while not release.is_set():
                if should_cancel and should_cancel():
                    saw_cancel.set()
                    raise exporter.ExportCancelled()
                time.sleep(0.01)
            return exporter.SaveResult(Path(dest), len(objects))

        return fake, release, started, saw_cancel

    def test_second_save_and_new_check_are_blocked_while_saving(self):
        window, source = self.checked()
        fake, release, started, _ = self.blocking_save()
        with mock.patch.object(exporter, "save_report", fake):
            self.assertTrue(window.export_report(exporter.SCOPE_ALL, self.out / "a.csv"))
            self.assertTrue(started.wait(5))
            self.assertTrue(window._saving)
            self.assertFalse(window.save_button.isEnabled())
            self.assertFalse(window.choose_button.isEnabled())
            self.assertFalse(window.rescan_button.isEnabled())
            self.assertTrue(window.busy_label.isVisible())
            self.assertEqual(window.busy_label.text(), "저장 중...")
            thread = window._save_thread
            self.assertFalse(window.export_report(exporter.SCOPE_ERRORS, self.out / "b.csv"))
            self.assertEqual(window.notice.label.text(), SAVING_TEXT)
            self.assertIs(window._save_thread, thread)  # no second thread
            self.assertFalse(window.open_file(source))
            window.rescan()
            self.assertEqual(window.state, "result")
            self.assertEqual(window.notice.label.text(), SAVING_TEXT)
            release.set()
            wait_export(window)
        self.assertTrue(window.save_button.isEnabled())
        self.assertFalse(window.busy_label.isVisible())
        self.assertIn("저장했습니다", window.notice.label.text())

    def test_closing_the_window_while_saving_cancels_and_cleans_up(self):
        window, _ = self.checked()
        fake, release, started, saw_cancel = self.blocking_save()
        with mock.patch.object(exporter, "save_report", fake):
            window.export_report(exporter.SCOPE_ALL, self.out / "a.csv")
            self.assertTrue(started.wait(5))
            thread = window._save_thread
            begin = time.monotonic()
            window.close()
            self.assertLess(time.monotonic() - begin, 5)
        self.assertTrue(saw_cancel.is_set())
        self.assertFalse(thread.isRunning())
        self.assertIsNone(window._save_thread)
        self.assertFalse(window._saving)
        window.shutdown_thread()  # a second call (aboutToQuit after closeEvent) is harmless

    def test_closing_while_really_saving_cancels_and_leaves_no_file(self):
        """Deterministic: the real writer is made slow (20 ms per 100 rows), so the close always
        arrives in the middle of the writing and the real cancel / clean-up path runs."""
        rows = ["name,scale"] + ["SM_Obj_%d,1.0" % i for i in range(20000)]
        window, _ = self.checked("\n".join(rows) + "\n", name="many.csv")
        with mock.patch.object(exporter, "CANCEL_CHECK_EVERY", 100), \
                mock.patch.object(exporter, "PAUSE_SECONDS", 0.02):
            window.export_report(exporter.SCOPE_ALL, self.out / "big.csv")
            thread = window._save_thread
            begin = time.monotonic()
            window.close()
            self.assertLess(time.monotonic() - begin, 3)  # a full save would need about 4 seconds
        self.assertFalse(thread.isRunning())
        pump(20)
        self.assertEqual(self.leftovers(), [])
        self.assertFalse((self.out / "big.csv").exists())  # it really was cancelled: nothing was moved in

    def test_stuck_save_thread_is_kept_alive_not_destroyed(self):
        window, _ = self.checked()
        release = threading.Event()

        def stubborn(objects, dest, protected=(), all_objects=None, should_cancel=None):
            release.wait(30)
            return exporter.SaveResult(Path(dest), 0)

        before = len(main_window_module._STUCK_THREADS)
        with mock.patch.object(exporter, "save_report", stubborn), \
                mock.patch.object(main_window_module, "EXPORT_CLOSE_WAIT_MS", 200):
            window.export_report(exporter.SCOPE_ALL, self.out / "a.csv")
            thread = window._save_thread
            window.shutdown_thread()
            try:
                self.assertEqual(len(main_window_module._STUCK_THREADS), before + 1)
                self.assertTrue(thread.isRunning())
            finally:
                release.set()
                thread.wait(5000)
                if thread in main_window_module._STUCK_THREADS:
                    main_window_module._STUCK_THREADS.remove(thread)

    def test_outdated_save_signal_is_ignored(self):
        window, _ = self.checked()
        window._on_export_succeeded(999, exporter.SaveResult(self.out / "x.csv", 1))
        self.assertFalse(window.notice.isVisible() and "저장했습니다" in window.notice.label.text())

    def test_error_inside_the_save_slot_recovers(self):
        window, _ = self.checked()
        with mock.patch.object(window.notice, "show_message", side_effect=[RuntimeError("x"), None]):
            window.export_report(exporter.SCOPE_ALL, self.out / "r.csv")
            wait_export(window)
        self.assertFalse(window._saving)
        self.assertTrue(window.save_button.isEnabled())

    # ------------------------------------------------------------------ sort / filter locked while saving
    def test_sort_filter_and_search_are_locked_only_while_saving(self):
        window, _ = self.checked()
        header = window.table.horizontalHeader()
        controls = [*window.filter_buttons.values(), window.search_edit]
        self.assertTrue(all(c.isEnabled() for c in controls) and header.sectionsClickable())
        fake, release, started, _ = self.blocking_save()
        with mock.patch.object(exporter, "save_report", fake):
            window.export_report(exporter.SCOPE_ALL, self.out / "a.csv")
            self.assertTrue(started.wait(5))
            self.assertFalse(any(c.isEnabled() for c in controls))
            self.assertFalse(header.sectionsClickable())
            before = [window.proxy.index(r, 0).data() for r in range(window.proxy.rowCount())]
            window.table.sortByColumn(1, Qt.SortOrder.DescendingOrder)  # even a programmatic sort is ignored
            self.assertEqual([window.proxy.index(r, 0).data() for r in range(window.proxy.rowCount())], before)
            release.set()
            wait_export(window)
        self.assertTrue(all(c.isEnabled() for c in controls) and header.sectionsClickable())
        window.table.sortByColumn(1, Qt.SortOrder.DescendingOrder)  # works again
        self.assertNotEqual([window.proxy.index(r, 0).data() for r in range(window.proxy.rowCount())], before)

    def test_controls_come_back_after_failure_cancel_and_slot_error(self):
        window, _ = self.checked()
        controls = [*window.filter_buttons.values(), window.search_edit]
        header = window.table.horizontalHeader()

        def all_back():
            return all(c.isEnabled() for c in controls) and header.sectionsClickable() \
                and not window.proxy.sort_locked

        with mock.patch.object(exporter, "_replace", side_effect=PermissionError(13, "x")):
            window.export_report(exporter.SCOPE_ALL, self.out / "f.csv")
            wait_export(window)
        self.assertTrue(all_back(), "after a failed save")
        with mock.patch.object(exporter, "save_report", side_effect=exporter.ExportCancelled()):
            window.export_report(exporter.SCOPE_ALL, self.out / "c.csv")
            wait_export(window)
        self.assertTrue(all_back(), "after a cancelled save")
        with mock.patch.object(window.notice, "show_message", side_effect=[RuntimeError("x"), None]):
            window.export_report(exporter.SCOPE_ALL, self.out / "s.csv")
            wait_export(window)
        self.assertTrue(all_back(), "after an error inside the result slot")

    # ------------------------------------------------------------------ status colour
    def test_status_colour_kind_follows_done_or_stopped(self):
        window, _ = self.checked()
        self.assertEqual(window.status_label.property("kind"), "done")
        window.open_file(self.write("bad.csv", "x,y\n"))
        wait_finished(window)
        self.assertTrue(window.status_label.text().startswith("검사 중단"))
        self.assertEqual(window.status_label.property("kind"), "stopped")
        window.open_file(self.write("ok.csv", GOOD))
        wait_finished(window)
        self.assertEqual(window.status_label.property("kind"), "done")

    # ------------------------------------------------------------------ guides from the REAL engine
    def engine_guides(self, rows: str):
        """Check a CSV with the real engine; map each CSV line to its guides (so a changed engine rule
        breaks these tests)."""
        from gui.messages_ko import describe_errors, duplicate_line_index
        path = self.write("guides.csv", "name,scale\n" + rows)
        result = EngineClient(ENGINE, timeout_seconds=20).validate_file(path)
        index = duplicate_line_index(result.objects)
        return {o.line: describe_errors(o, index) for o in result.objects}

    def test_guides_for_real_engine_scale_errors(self):
        guides = self.engine_guides("SM_A,0.0\nSM_B,-2.0\nSM_C,nan\nSM_D,inf\nSM_E,-inf\nSM_F,1.0\n")
        expected = {2: "크기가 0으로", 3: "음수(-2.0)", 4: "NaN", 5: "무한대(inf)", 6: "음의 무한대(-inf)"}
        for line, word in expected.items():
            guide, = guides[line]
            self.assertEqual(guide.code, "INVALID_SCALE")
            self.assertTrue(guide.specific, line)
            self.assertIn(word, guide.cause)
            self.assertIn("%d번째 줄" % (line,), guide.fix)
        self.assertEqual(guides[7], ())

    def test_guides_for_real_engine_name_errors(self):
        guides = self.engine_guides("SM_a-b,1\nbad name,1\nSM_나무,1\nsm_tree,1\nSM_,1\nTree,1\n")
        one = {line: g[0] for line, g in guides.items()}
        self.assertTrue(all(g.code == "INVALID_NAME" and g.specific for g in one.values()))
        self.assertIn("하이픈(-)", one[2].cause)
        self.assertEqual(one[2].example, "SM_a_b")
        self.assertIn("공백", one[3].cause)
        self.assertEqual(one[3].example, "SM_bad_name")
        self.assertIn("한글(나)", one[4].cause)
        self.assertEqual(one[4].example, "SM_Tree")
        self.assertIn("대문자", one[5].cause)
        self.assertEqual(one[5].example, "SM_tree")
        self.assertIn("뒤에", one[6].cause)
        self.assertEqual(one[7].example, "SM_Tree")

    def test_guides_for_real_engine_duplicates(self):
        guides = self.engine_guides("SM_A,1\nSM_A,1\nSM_A,1\nSM_B,1\nSM_a,1\n")
        first, = guides[2]
        self.assertEqual(first.code, "DUPLICATE_NAME")
        self.assertIn("다른 줄 번호: 3, 4.", first.cause)
        self.assertIn("다른 줄 번호: 2, 3.", guides[4][0].cause)
        self.assertEqual(guides[5], ())
        self.assertEqual(guides[6], ())  # different case is a different name for the engine

    # ------------------------------------------------------------------ 50,000 rows
    def test_save_of_50000_rows_keeps_the_window_responsive(self):
        rows = ["name,scale"] + ["SM_Obj_%d,%s" % (i, "1.0" if i % 5 else "0") for i in range(50000)]
        window, _ = self.checked("\n".join(rows) + "\n", name="big.csv")
        self.assertEqual(window.result.summary.total, 50000)
        gaps = []
        last = [time.perf_counter()]

        def tick():
            now = time.perf_counter()
            gaps.append(now - last[0])
            last[0] = now

        ticker = QTimer()
        ticker.setInterval(16)
        ticker.timeout.connect(tick)
        window.filter_buttons["error"].click()
        pump(50)
        ticker.start()
        begin = time.perf_counter()
        self.assertTrue(window.export_report(exporter.SCOPE_FILTERED, self.out / "big.csv"))
        started = time.perf_counter() - begin  # time the GUI thread needed to start the save
        wait_export(window)
        ticker.stop()
        self.assertLess(started, 1.0, "starting the save blocked the GUI thread for %.2f s" % started)
        self.assertLess(max(gaps), 1.0, "GUI thread was blocked for %.2f s" % max(gaps))
        report = read_report(self.out / "big.csv")
        self.assertEqual(len(report), 10001)
        self.assertEqual(report[1][2], "0")


if __name__ == "__main__":
    unittest.main()
