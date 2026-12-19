"""Tests for gui.exporter (no Qt). Every file lives in a temporary folder."""
import csv
import ctypes
import hashlib
import io
import os
import sys
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from gui import exporter
from gui.exporter import (
    COLUMNS, ExportCancelled, ExportError, ProtectedPathError, build_row, sanitize_cell, save_report,
    select_objects,
)
from gui.models import ObjectResult

HANGUL = "[가-힣]"


def obj(line, name, scale, *errors):
    return ObjectResult(line=line, name=name, scale=scale, errors=tuple(errors))


SAMPLE = (
    obj(2, "SM_Chair", "1.0"),
    obj(3, "SM_Tree", "0.0", "INVALID_SCALE"),
    obj(4, "bad name", "-2.0", "INVALID_NAME", "INVALID_SCALE"),
    obj(5, "SM_Tree", "1", "DUPLICATE_NAME"),
    obj(6, "SM_Tree", "1", "DUPLICATE_NAME"),
)


def read_report(path: Path):
    raw = path.read_bytes()
    text = raw.decode("utf-8-sig")
    return raw, list(csv.reader(io.StringIO(text, newline="")))


def file_state(path: Path):
    return hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_mtime_ns


class SanitizeTest(unittest.TestCase):
    def test_dangerous_prefixes_are_defused(self):
        for text in ("=1+1", "-1+2", "@SUM(A1)", "\tx", "\rx", "\nx", "-inf", "=cmd|' /C calc'!A0", "+cmd"):
            self.assertEqual(sanitize_cell(text), "'" + text, text)
            self.assertEqual(sanitize_cell(text, number_ok=True), "'" + text, text)
        self.assertEqual(sanitize_cell("+1"), "'+1")  # a plain number is only exempt where allowed

    def test_leading_white_space_and_full_width_forms_are_defused(self):
        for text in (" =x", "\u3000=x", "＝x", " -2.0", "  +1", "＋1", "－1", "＠x", " \t@x", "\u00a0=1"):
            self.assertEqual(sanitize_cell(text), "'" + text, repr(text))
            self.assertEqual(sanitize_cell(text, number_ok=True), "'" + text, repr(text))  # not a plain number
        row = build_row(obj(2, " =evil", " -2.0", "INVALID_NAME", "INVALID_SCALE"))
        self.assertEqual((row[1], row[2]), ("' =evil", "' -2.0"))
        self.assertEqual(build_row(obj(2, "SM_A", "-2.0", "INVALID_SCALE"))[2], "-2.0")  # still a number

    def test_safe_text_is_unchanged(self):
        for text in ("", "SM_Tree", "한글", "a=b", "1) text", "  ", " abc", "a =b"):
            self.assertEqual(sanitize_cell(text), text)

    def test_plain_numbers_stay_numbers_only_where_allowed(self):
        for text in ("-2.0", "+1", "-.5", "-1e-3", "-0", "-3."):
            self.assertEqual(sanitize_cell(text, number_ok=True), text, text)
            self.assertEqual(sanitize_cell(text), "'" + text)  # a name column never gets the exception
        for text in ("-2+3", "-2.0.1", "-1e", "-nan", "--1", "-1 ", "-１"):
            self.assertEqual(sanitize_cell(text, number_ok=True), "'" + text, text)


class RowsTest(unittest.TestCase):
    def test_valid_row_has_empty_error_columns(self):
        self.assertEqual(build_row(SAMPLE[0]), ("2", "SM_Chair", "1.0", "정상", "", "", ""))

    def test_single_error_row(self):
        row = build_row(SAMPLE[1])
        self.assertEqual(row[:5], ("3", "SM_Tree", "0.0", "오류", "INVALID_SCALE"))
        self.assertIn("0으로 설정", row[5])
        self.assertIn("3번째 줄", row[6])
        self.assertNotIn("1)", row[5])  # one error: no numbering

    def test_several_errors_stay_in_one_row_with_matching_numbers(self):
        row = build_row(SAMPLE[2])
        self.assertEqual(row[4], "INVALID_NAME; INVALID_SCALE")
        cause_lines = row[5].split("\n")
        fix_lines = row[6].split("\n")
        self.assertEqual(len(cause_lines), 2)
        self.assertEqual(len(fix_lines), 2)
        self.assertTrue(cause_lines[0].startswith("1) ") and cause_lines[1].startswith("2) "))
        self.assertTrue(fix_lines[0].startswith("1) ") and fix_lines[1].startswith("2) "))
        self.assertIn("SM_", cause_lines[0])  # entry 1 belongs to INVALID_NAME
        self.assertIn("음수", cause_lines[1])  # entry 2 belongs to INVALID_SCALE

    def test_negative_scale_is_a_number_but_text_columns_are_defused(self):
        row = build_row(obj(2, "-evil", "-2.0", "INVALID_NAME", "INVALID_SCALE"))
        self.assertEqual(row[1], "'-evil")
        self.assertEqual(row[2], "-2.0")

    def test_scales_that_are_not_plain_numbers_are_defused(self):
        self.assertEqual(build_row(obj(2, "SM_A", "-inf", "INVALID_SCALE"))[2], "'-inf")
        self.assertEqual(build_row(obj(2, "SM_A", "=1+1", "INVALID_SCALE"))[2], "'=1+1")

    def test_duplicate_row_names_the_other_lines_from_the_whole_result(self):
        rows = list(exporter.build_rows([SAMPLE[3]], all_objects=SAMPLE))  # only one object exported
        self.assertIn("다른 줄 번호: 6.", rows[0][5])

    def test_select_objects(self):
        self.assertEqual(select_objects(exporter.SCOPE_ALL, SAMPLE), SAMPLE)
        self.assertEqual([o.line for o in select_objects(exporter.SCOPE_ERRORS, SAMPLE)], [3, 4, 5, 6])
        shown = (SAMPLE[4], SAMPLE[0])
        self.assertEqual(select_objects(exporter.SCOPE_FILTERED, SAMPLE, shown), shown)  # order kept
        with self.assertRaises(ValueError):
            select_objects("nope", SAMPLE)

    def test_default_name_uses_the_given_time(self):
        self.assertEqual(exporter.default_report_filename(datetime(2026, 12, 19, 9, 30, 0)),
                         "scene_validation_report_20261219_093000.csv")
        self.assertEqual(exporter.default_report_filename(datetime(2026, 1, 2, 3, 4, 5)),
                         "scene_validation_report_20260102_030405.csv")

    def test_default_folder_is_documents_or_home(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            self.assertEqual(exporter.default_save_folder(home), home)
            (home / "Documents").mkdir()
            self.assertEqual(exporter.default_save_folder(home), home / "Documents")


class SaveTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.source = self.dir / "scene.csv"
        self.source.write_bytes("name,scale\nSM_A,1\n".encode("utf-8"))

    def tearDown(self):
        self._tmp.cleanup()

    def leftovers(self, folder=None):
        return sorted(p.name for p in (folder or self.dir).iterdir() if p.name.endswith(".tmp"))

    def test_file_format_bom_crlf_columns_and_reread(self):
        dest = self.dir / "report.csv"
        result = save_report(SAMPLE, dest, [self.source])
        self.assertEqual((result.path, result.rows), (dest, 5))
        raw, rows = read_report(dest)
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
        self.assertEqual(raw.count(b"\xef\xbb\xbf"), 1)
        self.assertEqual(raw.count(b"\r\n"), 6)  # every record ends with CRLF (header + 5 rows)
        # the only bare LF are the line breaks INSIDE the quoted cells of the two-error row
        self.assertEqual(raw.replace(b"\r\n", b"").count(b"\n"), 2)
        self.assertEqual(tuple(rows[0]), COLUMNS)
        self.assertEqual(COLUMNS, ("CSV 줄 번호", "오브젝트 이름", "Scale", "검사 상태", "오류 코드",
                                   "오류 원인", "해결 방법"))
        self.assertEqual(len(rows), 6)
        self.assertTrue(all(len(r) == 7 for r in rows))
        self.assertEqual(rows[1], ["2", "SM_Chair", "1.0", "정상", "", "", ""])
        self.assertEqual(rows[3][4], "INVALID_NAME; INVALID_SCALE")
        self.assertRegex(rows[3][5], HANGUL)
        self.assertEqual(self.leftovers(), [])

    def test_korean_and_space_paths(self):
        folder = self.dir / "한글 폴더 (1)"
        folder.mkdir()
        dest = folder / "검사 결과 보고서.csv"
        save_report(SAMPLE, dest, [self.source])
        self.assertEqual(read_report(dest)[1][2][1], "SM_Tree")
        self.assertEqual(self.leftovers(folder), [])

    def test_source_file_is_never_touched(self):
        before = file_state(self.source)
        save_report(SAMPLE, self.dir / "r.csv", [self.source])
        self.assertEqual(file_state(self.source), before)

    # ---- the source file must never be the destination
    def assert_refused(self, dest):
        before = file_state(self.source)
        with self.assertRaises(ProtectedPathError) as ctx:
            save_report(SAMPLE, dest, [self.source])
        self.assertRegex(ctx.exception.user_message, HANGUL)
        self.assertEqual(file_state(self.source), before)
        self.assertEqual(self.leftovers(), [])

    def test_same_path_is_refused(self):
        self.assert_refused(self.source)

    def test_other_spellings_of_the_same_file_are_refused(self):
        self.assert_refused(Path(str(self.source).upper()))  # case
        self.assert_refused(self.dir / "." / "scene.csv")
        sub = self.dir / "sub"
        sub.mkdir()
        self.assert_refused(sub / ".." / "scene.csv")
        self.assert_refused(Path("\\\\?\\" + str(self.source)))  # extended-length prefix
        old = os.getcwd()
        try:
            os.chdir(self.dir)
            self.assert_refused(Path("scene.csv"))  # relative
        finally:
            os.chdir(old)

    def test_hard_link_is_refused(self):
        link = self.dir / "hard.csv"
        try:
            os.link(self.source, link)
        except OSError:
            self.skipTest("hard links not available")
        self.assert_refused(link)

    def test_symbolic_link_is_refused(self):
        link = self.dir / "sym.csv"
        try:
            os.symlink(self.source, link)
        except OSError:
            self.skipTest("symbolic links need a privilege here")
        self.assert_refused(link)

    def test_symbolic_link_resolution_is_refused_without_a_real_link(self):
        # Runs everywhere (a real symbolic link needs a privilege on Windows, see the test above):
        # the operating system's answer "this name resolves to the source file" is simulated.
        link = self.dir / "sym.csv"  # does not exist, so only the resolved path can match
        real_realpath = os.path.realpath
        with mock.patch("gui.exporter.os.path.realpath",
                        side_effect=lambda p: str(self.source) if Path(p).name == "sym.csv"
                        else real_realpath(p)):
            self.assert_refused(link)

    @unittest.skipUnless(sys.platform == "win32", "junctions exist on Windows only")
    def test_directory_junction_to_the_source_folder_is_refused(self):
        import subprocess
        junction = self.dir / "junction"
        done = subprocess.run(["cmd", "/c", "mklink", "/J", str(junction), str(self.dir)],
                              capture_output=True)
        if done.returncode != 0:
            self.skipTest("cannot create a junction")
        self.assert_refused(junction / "scene.csv")

    @unittest.skipUnless(sys.platform == "win32", "8.3 short names exist on Windows only")
    def test_short_8_3_name_is_refused(self):
        long_dir = self.dir / "a long folder name"
        long_dir.mkdir()
        source = long_dir / "a long source file name.csv"
        source.write_text("name,scale\n")
        buffer = ctypes.create_unicode_buffer(520)
        if not ctypes.windll.kernel32.GetShortPathNameW(str(source), buffer, 520) or buffer.value == str(source):
            self.skipTest("8.3 short names are disabled on this volume")
        with self.assertRaises(ProtectedPathError):
            save_report(SAMPLE, Path(buffer.value), [source])

    @unittest.skipUnless(sys.platform == "win32", "UNC admin share is Windows only")
    def test_unc_spelling_is_refused(self):
        drive, rest = os.path.splitdrive(str(self.source))
        unc = Path("\\\\localhost\\" + drive[0] + "$" + rest)
        if not unc.exists():
            self.skipTest("administrative share is not reachable")
        self.assert_refused(unc)

    def test_check_is_repeated_right_before_the_replace(self):
        """Even if the destination turns into the source after the first check, nothing is written."""
        dest = self.dir / "later.csv"
        calls = []
        real = exporter.check_destination

        def check(path, protected):
            calls.append(1)
            if len(calls) == 2:
                raise ProtectedPathError("same file")
            real(path, protected)

        with mock.patch.object(exporter, "check_destination", check):
            with self.assertRaises(ProtectedPathError):
                save_report(SAMPLE, dest, [self.source])
        self.assertEqual(len(calls), 2)
        self.assertFalse(dest.exists())
        self.assertEqual(self.leftovers(), [])

    # ---- failures leave nothing behind and keep an existing file
    def test_missing_folder(self):
        with self.assertRaises(ExportError) as ctx:
            save_report(SAMPLE, self.dir / "nope" / "r.csv", [self.source])
        self.assertIn("폴더", ctx.exception.user_message)

    def test_destination_is_a_folder(self):
        with self.assertRaises(ExportError):
            save_report(SAMPLE, self.dir, [self.source])

    def test_failed_replace_keeps_existing_file_and_removes_temp(self):
        dest = self.dir / "r.csv"
        dest.write_text("old content", encoding="utf-8")
        for error, word in ((PermissionError(13, "denied"), "권한"), (OSError(28, "no space"), "공간")):
            with mock.patch.object(exporter, "_replace", side_effect=error):
                with self.assertRaises(ExportError) as ctx:
                    save_report(SAMPLE, dest, [self.source])
            self.assertIn(word, ctx.exception.user_message)
            self.assertNotIn("denied", ctx.exception.user_message)  # no technical text
            self.assertEqual(dest.read_text(encoding="utf-8"), "old content")
            self.assertEqual(self.leftovers(), [])

    def test_failure_while_writing_leaves_no_file(self):
        dest = self.dir / "r.csv"
        with mock.patch.object(exporter, "build_rows", side_effect=OSError(28, "disk full")):
            with self.assertRaises(ExportError):
                save_report(SAMPLE, dest, [self.source])
        self.assertFalse(dest.exists())
        self.assertEqual(self.leftovers(), [])

    def test_bug_while_writing_is_not_swallowed_and_cleans_up(self):
        dest = self.dir / "r.csv"
        with mock.patch.object(exporter, "build_rows", side_effect=RuntimeError("bug")):
            with self.assertRaises(RuntimeError):
                save_report(SAMPLE, dest, [self.source])
        self.assertEqual(self.leftovers(), [])
        self.assertFalse(dest.exists())

    def test_cancel_removes_temp_and_keeps_existing_file(self):
        dest = self.dir / "r.csv"
        dest.write_text("old content", encoding="utf-8")
        many = tuple(obj(i + 2, "SM_Obj_%d" % i, "1.0") for i in range(3500))
        seen = []

        def cancel():
            seen.append(1)
            return len(seen) >= 2  # cancels in the middle of the writing

        with self.assertRaises(ExportCancelled):
            save_report(many, dest, [self.source], should_cancel=cancel)
        self.assertEqual(dest.read_text(encoding="utf-8"), "old content")
        self.assertEqual(self.leftovers(), [])
        with self.assertRaises(ExportCancelled):
            save_report(SAMPLE, self.dir / "new.csv", [self.source], should_cancel=lambda: True)
        self.assertFalse((self.dir / "new.csv").exists())

    def test_overwrite_replaces_an_existing_report(self):
        dest = self.dir / "r.csv"
        dest.write_text("old content", encoding="utf-8")
        save_report(SAMPLE, dest, [self.source])
        self.assertEqual(len(read_report(dest)[1]), 6)

    @unittest.skipUnless(sys.platform == "win32", "file locking semantics of Windows")
    def test_file_locked_by_another_program(self):
        """A real lock: the file is opened with share mode 0 (like Excel holding a report open)."""
        dest = self.dir / "locked.csv"
        dest.write_text("old content", encoding="utf-8")
        kernel32 = ctypes.windll.kernel32
        kernel32.CreateFileW.restype = ctypes.c_void_p
        handle = kernel32.CreateFileW(str(dest), 0x80000000 | 0x40000000, 0, None, 3, 0x80, None)
        self.assertNotEqual(handle, ctypes.c_void_p(-1).value)
        try:
            with self.assertRaises(ExportError) as ctx:
                save_report(SAMPLE, dest, [self.source])
            self.assertRegex(ctx.exception.user_message, "다른 프로그램")
            self.assertNotIn("WinError", ctx.exception.user_message)
        finally:
            kernel32.CloseHandle(ctypes.c_void_p(handle))
        self.assertEqual(dest.read_text(encoding="utf-8"), "old content")
        self.assertEqual(self.leftovers(), [])

    @unittest.skipUnless(sys.platform == "win32", "alternate path spellings of Windows")
    def test_alternate_windows_spellings_are_refused(self):
        self.assert_refused(Path(str(self.source) + "::$DATA"))  # the default data stream of the file
        self.assert_refused(Path(str(self.source) + "."))  # Windows ignores a trailing dot
        self.assert_refused(Path(str(self.source) + ".."))
        self.assertEqual(self.leftovers(), [])

    def test_translation_of_os_errors(self):
        locked = OSError(13, "x")
        locked.winerror = 32
        self.assertIn("다른 프로그램", exporter.translate_os_error(locked).user_message)
        for error in (PermissionError(13, "x"), FileNotFoundError(2, "x"), OSError(28, "x"), OSError(5, "x")):
            self.assertRegex(exporter.translate_os_error(error).user_message, HANGUL)

    def test_large_report_50000_rows(self):
        many = tuple(obj(i + 2, "SM_Obj_%d" % i, "1.0" if i % 5 else "0", *(("INVALID_SCALE",) if i % 5 == 0 else ()))
                     for i in range(50000))
        dest = self.dir / "big.csv"
        started = time.perf_counter()
        result = save_report(many, dest, [self.source])
        seconds = time.perf_counter() - started
        self.assertEqual(result.rows, 50000)
        self.assertLess(seconds, 20)
        _, rows = read_report(dest)
        self.assertEqual(len(rows), 50001)
        self.assertEqual(rows[1][1], "SM_Obj_0")
        self.assertEqual(rows[-1][1], "SM_Obj_49999")


if __name__ == "__main__":
    unittest.main()
