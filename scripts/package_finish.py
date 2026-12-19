"""Helper of scripts/package.cmd (standard library only).

  python -I scripts/package_finish.py --clean   before PyInstaller: delete the previous ZIP and .sha256
  python -I scripts/package_finish.py           after PyInstaller: add documents and licenses to
                                                dist/SceneValidator and create the release ZIP

The version comes from gui/__init__.py (__version__); the ZIP name is derived from it.
"""
from __future__ import annotations

import hashlib
import re
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))  # python -I does not add it; gui/__init__.py imports nothing heavy
from gui import __version__ as VERSION  # noqa: E402

DIST = ROOT / "dist"
APP = DIST / "SceneValidator"
ZIP_NAME = "SceneValidator-v%s-Windows-x64.zip" % VERSION
ZIP_PATH = DIST / ZIP_NAME
SITE = Path(sys.prefix) / "Lib" / "site-packages"
REPO_LICENSES = ROOT / "packaging" / "licenses"

# (destination name in licenses\, source file in the installed packages)
LICENSE_SOURCES = [
    ("Qt-PySide6-LicenseRef-Qt-Commercial.txt",
     SITE / "pyside6_essentials-6.12.1.dist-info" / "licenses" / "LicenseRef-Qt-Commercial.txt"),
    ("Python-LICENSE.txt", Path(sys.base_prefix) / "LICENSE.txt"),
    ("PyInstaller-COPYING.txt", SITE / "pyinstaller-6.22.3.dist-info" / "licenses" / "COPYING.txt"),
]
# Official FSF texts kept in the repository (downloaded from gnu.org). packaging/licenses/SOURCES.md
# lists their SHA256 (computed with LF line ends); a mismatch stops the build.
REPO_LICENSE_FILES = ["LGPL-3.0.txt", "GPL-3.0.txt"]
SOURCES_MD = "SOURCES.md"
EXPECTED_LICENSES = {name for name, _ in LICENSE_SOURCES} | set(REPO_LICENSE_FILES) | {SOURCES_MD}
ALLOWED_TOP_LEVEL = {"SceneValidator.exe", "_internal", "licenses", "THIRD_PARTY_NOTICES.txt", "사용방법.txt"}
SAMPLE_NAMES = {"01_valid_scene.csv", "02_invalid_scene.csv", "03_fixed_scene.csv", "04_malformed_scene.csv"}
FORBIDDEN_FOLDERS = {".git", ".claude", ".venv", "__pycache__", "tests", "build", "scripts", "engine_src"}
FORBIDDEN_SUFFIXES = {".py", ".pyc", ".cpp", ".h", ".md", ".obj", ".pdb", ".ilk", ".log", ".spec"}


def write_windows_text(source: Path, dest: Path) -> None:
    """UTF-8 with BOM and CRLF line ends (Notepad shows Korean correctly); {VERSION} is replaced."""
    text = source.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    text = text.replace("{VERSION}", VERSION).replace("\n", "\r\n")
    dest.write_bytes(b"\xef\xbb\xbf" + text.encode("utf-8"))


def expected_hashes() -> dict[str, str]:
    """File name -> SHA256 from the table in packaging/licenses/SOURCES.md."""
    text = (REPO_LICENSES / SOURCES_MD).read_text(encoding="utf-8")
    found = dict(re.findall(r"^\|\s*`([^`]+)`\s*\|.*\|\s*`([0-9a-f]{64})`\s*\|\s*$", text, re.MULTILINE))
    return found


def sha256_lf(path: Path) -> str:
    """SHA256 with line ends normalized to LF (git may have converted them to CRLF on checkout)."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def copy_repo_licenses(licenses: Path) -> bool:
    """Copy the LGPL/GPL texts and SOURCES.md from the repository after checking their hashes."""
    expected = expected_hashes()
    for name in REPO_LICENSE_FILES:
        source = REPO_LICENSES / name
        if not source.is_file() or name not in expected:
            print("[PACKAGE] license file or its SHA256 entry is missing: %s" % name)
            return False
        actual = sha256_lf(source)
        if actual != expected[name]:
            print("[PACKAGE] %s does not match the SHA256 in %s (expected %s, got %s)"
                  % (name, SOURCES_MD, expected[name], actual))
            return False
        shutil.copyfile(source, licenses / name)
        print("[PACKAGE] %s ok (SHA256 matches %s)" % (name, SOURCES_MD))
    shutil.copyfile(REPO_LICENSES / SOURCES_MD, licenses / SOURCES_MD)
    return True


def clean_previous_zip() -> int:
    """Delete this version's ZIP and .sha256 inside dist\\ (nothing else, nothing outside dist)."""
    dist = DIST.resolve()
    for target in (ZIP_PATH, Path(str(ZIP_PATH) + ".sha256")):
        resolved = target.resolve()
        if resolved.parent != dist or not resolved.name.startswith("SceneValidator-v"):
            print("[PACKAGE] refusing to delete outside dist: %s" % target)
            return 2
        resolved.unlink(missing_ok=True)
    return 0


def main() -> int:
    if "--clean" in sys.argv[1:]:
        return clean_previous_zip()
    if not (APP / "SceneValidator.exe").is_file():
        print("[PACKAGE] dist\\SceneValidator\\SceneValidator.exe is missing (run PyInstaller first).")
        return 2
    write_windows_text(ROOT / "packaging" / "usage_ko.txt", APP / "사용방법.txt")
    write_windows_text(ROOT / "packaging" / "THIRD_PARTY_NOTICES.txt", APP / "THIRD_PARTY_NOTICES.txt")
    for doc in (APP / "사용방법.txt", APP / "THIRD_PARTY_NOTICES.txt"):
        content = doc.read_text(encoding="utf-8-sig")
        if "{VERSION}" in content or (doc.name == "사용방법.txt" and VERSION not in content):
            print("[PACKAGE] version text was not substituted correctly in %s" % doc.name)
            return 2
    licenses = APP / "licenses"
    licenses.mkdir(exist_ok=True)
    for name, source in LICENSE_SOURCES:
        if not source.is_file():
            print("[PACKAGE] license file not found: %s" % source)
            return 2
        shutil.copyfile(source, licenses / name)
    if not copy_repo_licenses(licenses):
        return 2
    if {p.name for p in licenses.iterdir()} != EXPECTED_LICENSES:
        print("[PACKAGE] unexpected content in licenses\\: %s" % sorted(p.name for p in licenses.iterdir()))
        return 2

    ZIP_PATH.unlink(missing_ok=True)
    count = 0
    with zipfile.ZipFile(ZIP_PATH, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for path in sorted(APP.rglob("*")):
            if path.is_file():
                arcname = "SceneValidator/" + path.relative_to(APP).as_posix()
                zf.write(path, arcname)  # non-ASCII names get the UTF-8 flag automatically
                count += 1

    # Inspect the finished ZIP: only the app folder, nothing from the development environment.
    with zipfile.ZipFile(ZIP_PATH) as zf:
        names = zf.namelist()
    bad = [n for n in names
           if not n.startswith("SceneValidator/") or "\\" in n
           or set(n.split("/")[:-1]) & FORBIDDEN_FOLDERS
           or (Path(n).suffix.lower() in FORBIDDEN_SUFFIXES and n != "SceneValidator/licenses/" + SOURCES_MD)]
    with zipfile.ZipFile(ZIP_PATH) as zf:
        broken = zf.testzip()
    if broken:
        print("[PACKAGE] ZIP is corrupt, first bad entry: %s" % broken)
        return 2
    for n in names:
        parts = n.split("/")
        if len(parts) > 1 and parts[1] not in ALLOWED_TOP_LEVEL:
            bad.append(n)
        if n.lower().endswith(".csv") and not (parts[-2:-1] == ["samples"] and parts[-1] in SAMPLE_NAMES
                                              and parts[1] == "_internal"):
            bad.append(n)
    if len([n for n in names if n.endswith(".csv")]) != len(SAMPLE_NAMES):
        bad.append("expected exactly %d sample CSV files" % len(SAMPLE_NAMES))
    if bad:
        print("[PACKAGE] unexpected ZIP entries: %s" % bad[:10])
        return 2
    sha = hashlib.sha256(ZIP_PATH.read_bytes()).hexdigest()
    print("[PACKAGE] ZIP: %s" % ZIP_PATH)
    print("[PACKAGE] entries: %d, bytes: %d" % (count, ZIP_PATH.stat().st_size))
    Path(str(ZIP_PATH) + ".sha256").write_text("%s *%s\n" % (sha, ZIP_PATH.name), encoding="utf-8")
    print("[PACKAGE] SHA256: %s" % sha)
    return 0


if __name__ == "__main__":
    sys.exit(main())
