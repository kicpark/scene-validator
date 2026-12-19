"""Tests for the example files in samples/ and the example menu of the start screen.

The expected results below were designed by hand together with the files (what each line is meant to
show). They are NOT computed by Python rules: the real engine (build\\scene-validator.exe) gives the
actual results and the tests compare the two. QT_QPA_PLATFORM=offscreen: no window appears.
"""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import csv
import hashlib
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication, QLabel

from gui import main_window as main_window_module
from gui.engine_client import EngineClient
from gui.main_window import SAMPLE_FILES, MainWindow, find_samples_dir

APP = QApplication.instance() or QApplication([])
REPO_ROOT = Path(__file__).resolve().parents[2]
ENGINE = REPO_ROOT / "build" / "scene-validator.exe"
SAMPLES = REPO_ROOT / "samples"

NAME, DUP, SCALE = "INVALID_NAME", "DUPLICATE_NAME", "INVALID_SCALE"

# 01: 20 objects, all fine.
EXPECTED_VALID = {"total": 20, "valid": 20, "error": 0, "errors_by_line": {}}
# 02: 30 objects (CSV lines 2..31). line -> error codes, designed per line:
#   NAME only: invalid prefix / lower case sm_ / space / hyphen / Korean / "SM_" only
#   SCALE only: 0 and negative; DUP: pair (Hydrant), triple (Fence); both kinds mixed in one row below
EXPECTED_INVALID = {
    "total": 30, "valid": 13, "error": 17,
    "errors_by_line": {
        5: {NAME, DUP},      # Car_Taxi (no SM_ prefix) and a second Car_Taxi on line 30
        6: {NAME},           # sm_Bench_01 (lower case prefix)
        9: {SCALE},          # SM_Tree_Oak,0.0
        11: {SCALE},         # SM_Road_Straight,-1.0
        13: {NAME},          # "SM_Bench Wood" (space)
        14: {NAME},          # SM-Trash-Bin (hyphen)
        15: {NAME},          # SM_쓰레기통 (Korean)
        16: {NAME},          # "SM_" only
        17: {DUP},           # SM_Hydrant_01 (pair with line 22)
        19: {DUP},           # SM_Fence_Short (triple with lines 20, 26)
        20: {DUP},
        22: {DUP},
        24: {NAME, SCALE},   # planter_01,0
        25: {DUP, SCALE},    # SM_Billboard_01,-2.0 (pair with line 29)
        26: {DUP},
        29: {DUP},
        30: {NAME, DUP},
    },
    "code_counts": {NAME: 8, DUP: 9, SCALE: 4},
}
EXPECTED_FIXED = {"total": 30, "valid": 30, "error": 0, "errors_by_line": {}}
# 04: the file itself cannot be read: a 3rd column on line 5.
EXPECTED_MALFORMED = {"status": "input_error", "code": "INVALID_COLUMN_COUNT", "line": 5}

SAMPLE_NAMES = ("01_valid_scene.csv", "02_invalid_scene.csv", "03_fixed_scene.csv", "04_malformed_scene.csv")


def pump(ms: int = 50) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def wait_finished(window: MainWindow, timeout_ms: int = 20000) -> None:
    if window.state != "validating":
        return
    loop = QEventLoop()
    window.validation_finished.connect(loop.quit)
    QTimer.singleShot(timeout_ms, loop.quit)
    loop.exec()
    window.validation_finished.disconnect(loop.quit)
    assert window.state != "validating", "check did not finish in time"


def fingerprint(path: Path) -> tuple[str, int]:
    return hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_mtime_ns


class SampleFileFormatTest(unittest.TestCase):
    """File properties that do not need the engine."""

    def test_files_exist_and_scene_csv_is_kept(self):
        for name in SAMPLE_NAMES:
            self.assertTrue((SAMPLES / name).is_file(), name)
        self.assertTrue((REPO_ROOT / "scene.csv").is_file())

    def test_utf8_without_bom_lf_and_final_newline(self):
        for name in SAMPLE_NAMES:
            data = (SAMPLES / name).read_bytes()
            self.assertFalse(data.startswith(b"\xef\xbb\xbf"), name)
            self.assertNotIn(b"\r", data, name)
            self.assertTrue(data.endswith(b"\n"), name)
            self.assertFalse(data.endswith(b"\n\n"), name)
            data.decode("utf-8")  # raises if it is not UTF-8
            self.assertEqual(data.split(b"\n", 1)[0], b"name,scale")

    def test_row_counts_and_row_order(self):
        def rows(name: str) -> list[str]:
            return (SAMPLES / name).read_text(encoding="utf-8").splitlines()[1:]

        self.assertEqual(len(rows("01_valid_scene.csv")), 20)
        invalid, fixed = rows("02_invalid_scene.csv"), rows("03_fixed_scene.csv")
        self.assertEqual(len(invalid), 30)
        self.assertEqual(len(fixed), 30)
        # a row that was fine in 02 is unchanged in 03: the same line is the same object
        for line, (before, after) in enumerate(zip(invalid, fixed), start=2):
            if line not in EXPECTED_INVALID["errors_by_line"]:
                self.assertEqual(before, after, "line %d" % line)

    def test_valid_scene_has_20_different_names(self):
        names = [row.split(",")[0] for row in
                 (SAMPLES / "01_valid_scene.csv").read_text(encoding="utf-8").splitlines()[1:]]
        self.assertEqual(len(set(names)), 20)


@unittest.skipUnless(ENGINE.is_file(), "build\\scene-validator.exe is missing (run scripts\\check-build.cmd)")
class SampleEngineResultTest(unittest.TestCase):
    """What the REAL engine says about each sample must match the design above."""

    @classmethod
    def setUpClass(cls):
        client = EngineClient(ENGINE, timeout_seconds=20)
        cls.results = {name: client.validate_file(SAMPLES / name) for name in SAMPLE_NAMES}

    def assert_matches(self, result, expected):
        self.assertEqual(result.status, "ok" if expected["error"] == 0 else "validation_error")
        summary = result.summary
        self.assertEqual((summary.total, summary.valid, summary.error),
                         (expected["total"], expected["valid"], expected["error"]))
        actual = {obj.line: set(obj.errors) for obj in result.objects if obj.errors}
        self.assertEqual(actual, expected["errors_by_line"])
        self.assertEqual(len(result.objects), expected["total"])

    def test_valid_scene(self):
        self.assert_matches(self.results["01_valid_scene.csv"], EXPECTED_VALID)

    def test_invalid_scene(self):
        result = self.results["02_invalid_scene.csv"]
        self.assert_matches(result, EXPECTED_INVALID)
        counts = {code: sum(code in obj.errors for obj in result.objects) for code in (NAME, DUP, SCALE)}
        self.assertEqual(counts, EXPECTED_INVALID["code_counts"])

    def test_fixed_scene_has_same_lines_as_invalid_scene(self):
        fixed = self.results["03_fixed_scene.csv"]
        self.assert_matches(fixed, EXPECTED_FIXED)
        invalid = self.results["02_invalid_scene.csv"]
        self.assertEqual([o.line for o in fixed.objects], [o.line for o in invalid.objects])
        self.assertEqual(len({o.name for o in fixed.objects}), 30)

    def test_duplicate_examples_follow_the_naming_rule_for_every_duplicate_in_sample_02(self):
        import re
        from gui.messages_ko import describe_errors, duplicate_line_index
        result = self.results["02_invalid_scene.csv"]
        index = duplicate_line_index(result.objects)
        rule = re.compile(r"SM_[A-Za-z0-9_]+")
        checked = {}
        for obj in result.objects:
            if DUP not in obj.errors:
                continue
            guide = next(g for g in describe_errors(obj, index) if g.code == DUP)
            names = re.findall(r"(\S+_0[12])", guide.example)
            self.assertEqual(len(names), 2, obj.line)
            self.assertTrue(all(rule.fullmatch(n) for n in names), (obj.line, guide.example))
            checked[obj.line] = names
        self.assertEqual(set(checked), {5, 17, 19, 20, 22, 25, 26, 29, 30})
        self.assertEqual(checked[5], ["SM_Car_Taxi_01", "SM_Car_Taxi_02"])
        self.assertEqual(checked[30], ["SM_Car_Taxi_01", "SM_Car_Taxi_02"])
        self.assertEqual(checked[17], ["SM_Hydrant_01_01", "SM_Hydrant_01_02"])

    def test_valid_scene_names_are_unique(self):
        self.assertEqual(len({o.name for o in self.results["01_valid_scene.csv"].objects}), 20)

    def test_malformed_scene(self):
        result = self.results["04_malformed_scene.csv"]
        self.assertEqual(result.status, EXPECTED_MALFORMED["status"])
        self.assertEqual(result.input_error.code, EXPECTED_MALFORMED["code"])
        self.assertEqual(result.input_error.line, EXPECTED_MALFORMED["line"])


@unittest.skipUnless(ENGINE.is_file(), "build\\scene-validator.exe is missing (run scripts\\check-build.cmd)")
class SampleMenuTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.windows: list[MainWindow] = []

    def tearDown(self):
        for window in self.windows:
            window.close()
        pump(10)
        self._tmp.cleanup()

    def make_window(self, samples_dir=None) -> MainWindow:
        window = MainWindow(EngineClient(ENGINE, timeout_seconds=20), samples_dir=samples_dir)
        window.show()
        self.windows.append(window)
        return window

    def test_menu_has_four_items_in_order(self):
        window = self.make_window()
        self.assertEqual([a.text() for a in window.sample_menu.actions()],
                         ["정상 데이터", "오류가 포함된 데이터", "오류를 수정한 데이터", "잘못된 파일 형식"])
        self.assertEqual([entry[2] for entry in SAMPLE_FILES], list(SAMPLE_NAMES))
        self.assertEqual(find_samples_dir(), SAMPLES)

    def test_each_item_opens_its_file_and_shows_the_real_engine_result(self):
        window = self.make_window()
        expectations = {
            "valid": ("01_valid_scene.csv", EXPECTED_VALID),
            "invalid": ("02_invalid_scene.csv", EXPECTED_INVALID),
            "fixed": ("03_fixed_scene.csv", EXPECTED_FIXED),
        }
        for key, (file_name, expected) in expectations.items():
            window.sample_actions[key].trigger()
            wait_finished(window)
            self.assertEqual(window.state, "result", key)
            self.assertEqual(window.file_label.full_text(), file_name + " (예제)")
            summary = window.result.summary
            self.assertEqual((summary.total, summary.valid, summary.error),
                             (expected["total"], expected["valid"], expected["error"]), key)
            self.assertEqual(window.card_error.value_label.text(), str(expected["error"]))
            self.assertEqual(window.proxy.rowCount(), expected["total"])
        self.assertEqual(window.ratio_label.text(), "정상 100%")  # the last one was the fixed file

    def test_malformed_item_shows_the_korean_input_error_screen(self):
        window = self.make_window()
        window.sample_actions["malformed"].trigger()
        wait_finished(window)
        self.assertEqual(window.state, "error")
        text = "\n".join(label.text() for label in window.body.widget(1).findChildren(QLabel))
        self.assertIn("5번째 줄", text)
        self.assertIn("04_malformed_scene.csv (예제)", text)
        for technical in ("INVALID_COLUMN_COUNT", "input_error", "Traceback"):
            self.assertNotIn(technical, text)

    def test_missing_files_show_a_plain_korean_notice_for_every_item(self):
        window = self.make_window(samples_dir=self.dir / "no_such_folder")
        for key, label, _name in SAMPLE_FILES:
            window.sample_actions[key].trigger()
            self.assertEqual(window.state, "idle", key)
            self.assertIn("예제 파일(%s)을 찾을 수 없습니다" % label, window.notice.label.text())
            self.assertNotIn(".csv", window.notice.label.text())
        # a folder that exists but lacks one file
        folder = self.dir / "partial"
        folder.mkdir()
        window = self.make_window(samples_dir=folder)
        window.open_sample("fixed")
        self.assertEqual(window.state, "idle")

    def test_busy_notice_wins_over_missing_file_notice(self):
        window = self.make_window()
        window.sample_actions["invalid"].trigger()  # a check is running now
        self.assertEqual(window.state, "validating")
        window._samples_dir = self.dir / "no_such_folder"
        window.open_sample("fixed")
        self.assertIn("검사 중", window.notice.label.text())
        self.assertNotIn("찾을 수 없습니다", window.notice.label.text())
        wait_finished(window)

    def test_unknown_key_is_a_programming_error(self):
        window = self.make_window()
        with self.assertRaises(ValueError):
            window.open_sample("nope")

    def test_menu_goes_through_open_file(self):
        from unittest import mock
        window = self.make_window()
        with mock.patch.object(MainWindow, "open_file", return_value=True) as opened:
            window.sample_actions["fixed"].trigger()
        opened.assert_called_once_with(SAMPLES / "03_fixed_scene.csv", is_sample=True)

    def test_sample_buttons_are_disabled_while_checking(self):
        window = self.make_window()
        window.sample_actions["invalid"].trigger()
        self.assertEqual(window.state, "validating")
        self.assertFalse(window.drop_zone.sample_button.isEnabled())
        self.assertFalse(window.sample_button.isEnabled())
        wait_finished(window)
        self.assertTrue(window.sample_button.isEnabled())

    def test_result_screen_has_the_same_menu_so_examples_can_be_switched(self):
        # The result screen has no way back to the start screen: its own button shares the menu.
        window = self.make_window()
        self.assertIs(window.sample_button.menu(), window.sample_menu)
        window.sample_actions["invalid"].trigger()
        wait_finished(window)
        self.assertEqual(window.state, "result")
        self.assertTrue(window.sample_button.isVisible())
        window.sample_actions["fixed"].trigger()
        wait_finished(window)
        self.assertEqual(window.card_error.value_label.text(), "0")

    def test_opening_samples_never_changes_them(self):
        before = {name: fingerprint(SAMPLES / name) for name in SAMPLE_NAMES}
        window = self.make_window()
        for key, _label, _name in SAMPLE_FILES:
            window.sample_actions[key].trigger()
            wait_finished(window)
            if window.state == "result":
                window.rescan()
                wait_finished(window)
        after = {name: fingerprint(SAMPLES / name) for name in SAMPLE_NAMES}
        self.assertEqual(before, after)

    def test_demo_flow_error_sample_filter_save_then_fixed_sample(self):
        """The portfolio flow without a real window: error sample -> error filter -> save -> fixed sample."""
        window = self.make_window()
        window.sample_actions["invalid"].trigger()
        wait_finished(window)
        window.filter_buttons["error"].click()
        self.assertEqual(window.proxy.rowCount(), EXPECTED_INVALID["error"])
        window.table.selectRow(0)
        # first row = CSV line 5 ("Car_Taxi": name error + duplicate): the real, concrete guide texts
        detail_text = " ".join(label.text() for label in window.detail.findChildren(QLabel))
        for expected in ("Car_Taxi", "오류 2건", "이름 규칙 위반", "이름 중복",
                         '이름이 "SM_"로 시작하지 않습니다.',
                         "CSV 파일의 5번째 줄에서 이름 앞에 SM_를 붙여 주세요.",
                         '같은 이름("Car_Taxi")이 CSV의 다른 줄에도 있습니다.',
                         "다른 줄 번호: 30.",
                         "SM_Car_Taxi_01, SM_Car_Taxi_02 처럼 줄마다 서로 다른 이름"):
            self.assertIn(expected, detail_text)
        self.assertNotIn("Car_Taxi_01, Car_Taxi_02", detail_text.replace("SM_Car_Taxi_01, SM_Car_Taxi_02", ""))
        dest = self.dir / "errors.csv"
        loop = QEventLoop()
        window.export_finished.connect(loop.quit)
        finished = []
        window.export_finished.connect(lambda: finished.append(True))
        QTimer.singleShot(20000, loop.quit)
        self.assertTrue(window.export_report("errors", dest))
        loop.exec()
        self.assertTrue(finished, "the save did not finish within 20 seconds")
        with open(dest, encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.reader(handle))
        self.assertEqual(len(rows), 1 + 17)  # header + one row per error object
        self.assertEqual({row[3] for row in rows[1:]}, {"오류"})
        window.sample_actions["fixed"].trigger()
        wait_finished(window)
        self.assertEqual(window.state, "result")
        self.assertEqual(window.card_error.value_label.text(), "0")
        self.assertEqual(window.ratio_label.text(), "정상 100%")


if __name__ == "__main__":
    unittest.main()
