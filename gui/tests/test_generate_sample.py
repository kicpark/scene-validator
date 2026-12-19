"""Tests for scripts/generate_sample.py (run as a real command, like a user would).

The expected counts printed by the generator are compared with the REAL engine's answer. Files are
created in a temporary folder only, never in the repository.
"""
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from gui.engine_client import EngineClient

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "generate_sample.py"
ENGINE = REPO_ROOT / "build" / "scene-validator.exe"


def run_generator(*args: str) -> subprocess.CompletedProcess:
    # A pipe has no console code page: "-X utf8" makes the child write UTF-8 so the text can be checked.
    return subprocess.run([sys.executable, "-I", "-X", "utf8", str(SCRIPT), *args], capture_output=True,
                          timeout=120, encoding="utf-8", errors="replace")


def expected_counts(stdout: str) -> tuple[int, int, int]:
    rows = int(re.search(r"행 수: (\d+)", stdout).group(1))
    valid = int(re.search(r"예상 정상 오브젝트: (\d+)", stdout).group(1))
    error = int(re.search(r"예상 오류 오브젝트: (\d+)", stdout).group(1))
    return rows, valid, error


class GenerateSampleTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_same_options_give_the_same_bytes_and_other_seed_differs(self):
        a, b, c = (self.dir / name for name in ("a.csv", "b.csv", "c.csv"))
        for path, seed in ((a, "5"), (b, "5"), (c, "6")):
            done = run_generator("--rows", "2000", "--error-rate", "0.3", "--seed", seed, "--output", str(path))
            self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(a.read_bytes(), b.read_bytes())
        self.assertNotEqual(a.read_bytes(), c.read_bytes())

    def test_file_format(self):
        path = self.dir / "f.csv"
        self.assertEqual(run_generator("--rows", "300", "--output", str(path)).returncode, 0)
        data = path.read_bytes()
        self.assertFalse(data.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\r", data)
        self.assertTrue(data.endswith(b"\n"))
        lines = data.decode("utf-8").split("\n")
        self.assertEqual(lines[0], "name,scale")
        self.assertEqual(len(lines), 1 + 300 + 1)  # header + rows + empty piece after the last newline

    def test_existing_file_is_never_overwritten(self):
        path = self.dir / "keep.csv"
        path.write_bytes(b"precious")
        done = run_generator("--rows", "10", "--output", str(path))
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("이미 같은 이름의 파일", done.stderr)
        self.assertEqual(path.read_bytes(), b"precious")
        self.assertEqual([p.name for p in self.dir.iterdir()], ["keep.csv"])  # no temporary file left

    def test_wrong_arguments_give_korean_messages_and_nonzero_exit(self):
        out = str(self.dir / "x.csv")
        cases = [
            (("--rows", "-5", "--output", out), "행 수"),
            (("--rows", "0", "--output", out), "행 수"),
            (("--rows", "abc", "--output", out), "행 수"),
            (("--rows", "1000001", "--output", out), "1,000,000 이하"),
            (("--rows", "10", "--error-rate", "1.5", "--output", out), "오류 비율"),
            (("--rows", "10", "--error-rate", "-0.1", "--output", out), "오류 비율"),
            (("--rows", "10", "--error-rate", "nan", "--output", out), "오류 비율"),
            (("--rows", "10", "--seed", "x", "--output", out), "시드"),
            (("--rows", "10", "--output", str(self.dir / "no_folder" / "x.csv")), "폴더를 찾을 수 없습니다"),
            (("--rows", "10", "--output", str(self.dir)), "폴더입니다"),
            (("--rows", "10"), "output"),  # --output is required
        ]
        for args, word in cases:
            done = run_generator(*args)
            self.assertNotEqual(done.returncode, 0, args)
            self.assertIn(word, done.stderr, args)
            self.assertNotIn("Traceback", done.stderr, args)
        self.assertEqual(list(self.dir.iterdir()), [])  # nothing was created

    @unittest.skipUnless(ENGINE.is_file(), "build\\scene-validator.exe is missing (run scripts\\check-build.cmd)")
    def test_expected_counts_match_the_real_engine(self):
        client = EngineClient(ENGINE, timeout_seconds=30)
        cases = [(1, 0.0, 1), (1, 1.0, 1), (2, 0.5, 2), (3, 0.34, 3), (10, 0.5, 4), (50, 0.2, 5),
                 (100, 1.0, 6), (1000, 0.0, 7), (1000, 0.25, 8), (1000, 0.9, 9), (5000, 0.2, 10),
                 (50000, 0.2, 11)]
        for rows, rate, seed in cases:
            path = self.dir / ("r%d_%s_%d.csv" % (rows, rate, seed))
            done = run_generator("--rows", str(rows), "--error-rate", str(rate), "--seed", str(seed),
                                 "--output", str(path))
            self.assertEqual(done.returncode, 0, done.stderr)
            total, valid, error = expected_counts(done.stdout)
            result = client.validate_file(path)
            summary = result.summary
            self.assertEqual((total, valid, error), (summary.total, summary.valid, summary.error),
                             (rows, rate, seed))
            self.assertEqual(sum(1 for o in result.objects if o.errors), error)

    @unittest.skipUnless(ENGINE.is_file(), "build\\scene-validator.exe is missing (run scripts\\check-build.cmd)")
    def test_all_error_kinds_appear_in_a_bigger_file(self):
        path = self.dir / "kinds.csv"
        self.assertEqual(run_generator("--rows", "3000", "--error-rate", "0.4", "--seed", "3",
                                       "--output", str(path)).returncode, 0)
        result = EngineClient(ENGINE, timeout_seconds=30).validate_file(path)
        codes = {code for obj in result.objects for code in obj.errors}
        self.assertEqual(codes, {"INVALID_NAME", "DUPLICATE_NAME", "INVALID_SCALE"})
        self.assertTrue(any(len(obj.errors) > 1 for obj in result.objects))  # mixed errors too


if __name__ == "__main__":
    unittest.main()
