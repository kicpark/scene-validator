"""Second half of scripts/package.cmd: adds the user documents and licenses to dist/SceneValidator
and creates dist/SceneValidator-v0.6.0-Windows-x64.zip (standard library only).

Usage (from the repo root): python -I scripts/package_finish.py
"""
from __future__ import annotations

import hashlib
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
APP = DIST / "SceneValidator"
ZIP_PATH = DIST / "SceneValidator-v0.6.0-Windows-x64.zip"
SITE = Path(sys.prefix) / "Lib" / "site-packages"

# (destination name in licenses\, source file in the installed packages)
LICENSE_SOURCES = [
    ("Qt-PySide6-LicenseRef-Qt-Commercial.txt",
     SITE / "pyside6_essentials-6.12.1.dist-info" / "licenses" / "LicenseRef-Qt-Commercial.txt"),
    ("Python-LICENSE.txt", Path(sys.base_prefix) / "LICENSE.txt"),
    ("PyInstaller-COPYING.txt", SITE / "pyinstaller-6.22.3.dist-info" / "licenses" / "COPYING.txt"),
]
# Official FSF texts are not inside the PySide6 wheels. They are taken from license files of other
# software already installed on this computer (nothing is downloaded). A candidate is accepted only
# if its first line is the expected title.
GIT_LICENSES = Path(r"C:\Program Files\Git\mingw64\share\licenses")
FSF_TEXTS = [
    ("Qt-LGPL-3.0.txt", "GNU LESSER GENERAL PUBLIC LICENSE Version 3, 29 June 2007",
     [GIT_LICENSES / "libunistring" / "LICENSE.LIB"]),
    ("Qt-GPL-3.0.txt", "GNU GENERAL PUBLIC LICENSE Version 3, 29 June 2007",
     [GIT_LICENSES / "gcc-libs" / "COPYING3", GIT_LICENSES / "libiconv" / "COPYING"]),
]
ALLOWED_TOP_LEVEL = {"SceneValidator.exe", "_internal", "licenses", "THIRD_PARTY_NOTICES.txt", "사용방법.txt"}
SAMPLE_NAMES = {"01_valid_scene.csv", "02_invalid_scene.csv", "03_fixed_scene.csv", "04_malformed_scene.csv"}
FORBIDDEN_FOLDERS = {".git", ".claude", ".venv", "__pycache__", "tests", "build", "scripts", "engine_src"}
FORBIDDEN_SUFFIXES = {".py", ".pyc", ".cpp", ".h", ".md", ".obj", ".pdb", ".ilk", ".log", ".spec"}


def write_windows_text(source: Path, dest: Path) -> None:
    """UTF-8 with BOM and CRLF line ends, so Notepad shows the Korean text correctly."""
    text = source.read_text(encoding="utf-8-sig").replace("\r\n", "\n").replace("\n", "\r\n")
    dest.write_bytes(b"\xef\xbb\xbf" + text.encode("utf-8"))


def find_fsf_text(title: str, candidates: list[Path]) -> Path | None:
    for path in candidates:
        try:
            head = " ".join(path.read_bytes()[:600].decode("latin-1").split())
        except OSError:
            continue
        if head.startswith(title):
            return path
    return None


def copy_fsf_licenses(licenses: Path) -> list[str]:
    """Copies the LGPL/GPL texts. Returns the lines for licenses\\SOURCES.txt (warns if one is missing)."""
    lines = ["Where the license files in this folder were copied from (build computer paths):", ""]
    for name, title, candidates in FSF_TEXTS:
        found = find_fsf_text(title, candidates)
        if found is None:
            print("[PACKAGE] WARNING: no installed copy of '%s' found; %s is missing (required before any public release)"
                  % (title, name))
            lines.append("%s: NOT FOUND on the build computer" % name)
            continue
        shutil.copyfile(found, licenses / name)
        digest = hashlib.sha256(found.read_bytes()).hexdigest()
        lines.append("%s <- %s (SHA256 %s)" % (name, found, digest))
        first = (licenses / name).read_text(encoding="latin-1").split("\n", 1)[0].strip()
        print("[PACKAGE] %s ok, first line: %s" % (name, first))
    return lines


def main() -> int:
    if not (APP / "SceneValidator.exe").is_file():
        print("[PACKAGE] dist\\SceneValidator\\SceneValidator.exe is missing (run PyInstaller first).")
        return 2
    write_windows_text(ROOT / "packaging" / "usage_ko.txt", APP / "사용방법.txt")
    write_windows_text(ROOT / "packaging" / "THIRD_PARTY_NOTICES.txt", APP / "THIRD_PARTY_NOTICES.txt")
    licenses = APP / "licenses"
    licenses.mkdir(exist_ok=True)
    for name, source in LICENSE_SOURCES:
        if not source.is_file():
            print("[PACKAGE] license file not found: %s" % source)
            return 2
        shutil.copyfile(source, licenses / name)

    sources = copy_fsf_licenses(licenses)
    for name, source in LICENSE_SOURCES:
        sources.append("%s <- %s" % (name, source))
    (licenses / "SOURCES.txt").write_text("\r\n".join(sources) + "\r\n", encoding="utf-8")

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
           or Path(n).suffix.lower() in FORBIDDEN_SUFFIXES]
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
