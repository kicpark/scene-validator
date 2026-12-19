"""The product version has one Python source (gui.__version__) and one C++ source (engine/version.hpp).

These tests make sure the two agree and that packaging files derive the version instead of repeating it.
The README title line and the relative links in README.md and docs/ are checked at the end.
"""
import json
import re
import subprocess
import unittest
from pathlib import Path

from gui import __version__
from gui.messages_ko import ENGINE_MISSING_FIX, ENGINE_MISSING_REASON

ROOT = Path(__file__).resolve().parents[2]
ENGINE = ROOT / "build" / "scene-validator.exe"
VERSION_RE = re.compile(r"\d+\.\d+\.\d+")


def read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8-sig")


class VersionConsistencyTest(unittest.TestCase):
    def test_version_has_three_numbers(self):
        self.assertRegex(__version__, r"^\d+\.\d+\.\d+$")

    def test_cpp_version_matches_python_version(self):
        match = re.search(r'kVersion\s*=\s*"([^"]+)"', read("engine/version.hpp"))
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), __version__)

    def test_packaging_sources_use_the_placeholder(self):
        for name in ("packaging/usage_ko.txt", "packaging/THIRD_PARTY_NOTICES.txt"):
            text = read(name)
            self.assertIn("{VERSION}", text, name)
            self.assertNotRegex(text.splitlines()[0], VERSION_RE.pattern, name)  # no literal product version

    def test_packaging_scripts_do_not_hardcode_the_version(self):
        for name in ("scripts/package.cmd", "scripts/package_finish.py", "SceneValidator.spec"):
            text = read(name)
            self.assertNotIn(__version__, text, name)
            self.assertNotRegex(text, r"SceneValidator-v\d", name)

    def test_static_version_info_file_is_gone(self):
        self.assertFalse((ROOT / "packaging" / "version_info.txt").exists())
        self.assertIn("gui import __version__", read("SceneValidator.spec"))

    def test_zip_name_comes_from_the_version(self):
        text = read("scripts/package_finish.py")
        self.assertIn('"SceneValidator-v%s-Windows-x64.zip" % VERSION', text)

    def test_package_cmd_is_ascii_with_crlf(self):
        data = (ROOT / "scripts" / "package.cmd").read_bytes()
        data.decode("ascii")  # raises if any non-ASCII byte exists
        self.assertEqual(data.count(b"\n"), data.count(b"\r\n"))

    def test_usage_text_contains_the_screen_engine_missing_sentences(self):
        usage = " ".join(read("packaging/usage_ko.txt").split())
        self.assertIn(ENGINE_MISSING_REASON, usage)
        self.assertIn(ENGINE_MISSING_FIX, usage)
        self.assertNotIn("다시 내려받", usage)

    @unittest.skipUnless(ENGINE.is_file(), "build\\scene-validator.exe is missing (run scripts\\check-build.cmd)")
    def test_real_engine_reports_the_same_version(self):
        completed = subprocess.run([str(ENGINE), "--json", "-"], input=b"name,scale\nSM_A,1\n",
                                   capture_output=True, timeout=20)
        self.assertEqual(json.loads(completed.stdout)["engine_version"], __version__)


class ReadmeConsistencyTest(unittest.TestCase):
    def test_readme_shows_the_current_version(self):
        first_lines = "\n".join(read("README.md").splitlines()[:4])
        self.assertIn("v%s" % __version__, first_lines)

    def test_relative_links_point_to_existing_files(self):
        link = re.compile(r"\]\(([^)#\s]+)(?:#[^)]*)?\)")
        for doc in ["README.md"] + sorted(str(p.relative_to(ROOT)).replace("\\", "/") for p in (ROOT / "docs").glob("*.md")):
            base = (ROOT / doc).parent
            for target in link.findall(read(doc)):
                if re.match(r"[a-z]+://", target):
                    continue
                self.assertTrue((base / target).exists(), "%s links to a missing file: %s" % (doc, target))


if __name__ == "__main__":
    unittest.main()
