"""Save validation results as a CSV report. No Qt in this module (the window only calls it).

Report file format
------------------
* Encoding UTF-8 with BOM (`utf-8-sig`) so that Excel shows Korean text correctly; line breaks CRLF.
* Columns: CSV 줄 번호, 오브젝트 이름, Scale, 검사 상태 (정상/오류), 오류 코드, 오류 원인, 해결 방법.
* One row per object. An object with several errors keeps ONE row:
    - 오류 코드: the engine codes joined by "; "          e.g. "INVALID_NAME; INVALID_SCALE"
    - 오류 원인 / 해결 방법: with one error the plain sentence; with several errors each entry is
      numbered "1) ...", "2) ..." in the same order as the codes and joined by a line break inside the
      cell (the csv module quotes it). So entry N of every column belongs to the same error.
    - Valid objects have empty error columns.
* The guide texts come from gui.messages_ko (the same function the detail panel uses). Whether an
  object is valid is never decided here: it is the engine's `errors` list.

CSV formula injection defense
-----------------------------
Spreadsheet programs run a cell as a formula when its text starts with = + - @ (or a tab / line break
that some versions skip). Every text cell that starts with one of these characters gets a leading
apostrophe ('). Leading white space (spaces, tabs, full-width spaces, ...) is skipped when looking
for that character, and the full-width forms ＝ ＋ － ＠ count as well. The only exception is the Scale column (and the line number column): a cell that is
EXACTLY a plain decimal number such as -2.0 or +1e-3 stays unchanged, because it is a number and not a
formula. Anything else (-2+3, =1+1, -inf, @SUM(...)) is protected.

Safe saving
-----------
The report is written to a temporary file in the destination folder, flushed and fsync'ed, and then
moved over the destination with os.replace (atomic on the same drive). On any failure or cancel the
temporary file is deleted and an already existing destination file is left untouched. The destination
must not be the source CSV (any spelling of the same file); this is checked before writing and again
just before the replace.

Known, accepted limits
----------------------
* Time of check / time of use: between the overwrite question ("파일이 이미 있습니다") and the final
  os.replace another program may create or change the destination. We then replace what is there at that
  moment; the source-file check is repeated right before the replace, so the source stays protected.
* If the window is closed during a save, the writer is asked to cancel and is waited for at most
  10 seconds (main_window.EXPORT_CLOSE_WAIT_MS). If it is stuck longer (e.g. a hanging network drive),
  its temporary ".report_*.tmp" file may stay in the destination folder.
"""
from __future__ import annotations

import csv
import errno
import os
import re
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterable, Iterator, Optional, Sequence

from .messages_ko import describe_errors, duplicate_line_index
from .models import ObjectResult

COLUMNS = ("CSV 줄 번호", "오브젝트 이름", "Scale", "검사 상태", "오류 코드", "오류 원인", "해결 방법")
STATUS_OK, STATUS_ERROR = "정상", "오류"
CODE_SEPARATOR = "; "

SCOPE_ALL, SCOPE_ERRORS, SCOPE_FILTERED = "all", "errors", "filtered"
SCOPE_LABELS = {SCOPE_ALL: "전체 검사 결과", SCOPE_ERRORS: "오류 항목만",
                SCOPE_FILTERED: "현재 필터링된 결과"}

CANCEL_CHECK_EVERY = 500  # rows between two cancel checks (and two short pauses, see save_report)
PAUSE_SECONDS = 0.001  # building rows is pure Python: this pause lets the GUI thread have the GIL
DANGEROUS_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n", "＝", "＋", "－", "＠")
_PLAIN_NUMBER = re.compile(r"[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?", re.ASCII)

ShouldCancel = Callable[[], bool]


class ExportError(Exception):
    """Saving failed. `user_message` is a Korean sentence without technical wording."""

    def __init__(self, user_message: str, detail: str = "") -> None:
        super().__init__(detail or user_message)
        self.user_message = user_message


class ProtectedPathError(ExportError):
    """The destination is the source CSV (or the same file under another name)."""


class ExportCancelled(Exception):
    """The save was cancelled (window closing); nothing was left behind."""


@dataclass(frozen=True)
class SaveResult:
    path: Path
    rows: int  # data rows written (without the header)


# --------------------------------------------------------------------------- rows
def sanitize_cell(text: str, number_ok: bool = False) -> str:
    """Defend against CSV formula injection (see the module comment for the rule)."""
    if not text:
        return text
    first = text[0] if text[0] in DANGEROUS_PREFIXES else next(
        (ch for ch in text if not ch.isspace()), "")  # first character after leading white space
    if first not in DANGEROUS_PREFIXES or first == "":
        return text
    if number_ok and _PLAIN_NUMBER.fullmatch(text):
        return text
    return "'" + text


def select_objects(scope: str, all_objects: Sequence[ObjectResult],
                   filtered: Sequence[ObjectResult] = ()) -> tuple[ObjectResult, ...]:
    """The objects a scope means. `filtered` is what the table shows now, in the table's order."""
    if scope == SCOPE_ALL:
        return tuple(all_objects)
    if scope == SCOPE_ERRORS:
        return tuple(obj for obj in all_objects if obj.errors)
    if scope == SCOPE_FILTERED:
        return tuple(filtered)
    raise ValueError("unknown export scope: %r" % (scope,))


def _join_entries(entries: list[str]) -> str:
    if len(entries) <= 1:
        return entries[0] if entries else ""
    return "\n".join("%d) %s" % (number, entry) for number, entry in enumerate(entries, 1))


def build_row(obj: ObjectResult, duplicates: Optional[dict[str, tuple[int, ...]]] = None) -> tuple[str, ...]:
    guides = describe_errors(obj, duplicates)
    cells = (
        sanitize_cell(str(obj.line), number_ok=True),
        sanitize_cell(obj.name),
        sanitize_cell(obj.scale, number_ok=True),
        STATUS_ERROR if obj.errors else STATUS_OK,
        sanitize_cell(CODE_SEPARATOR.join(obj.errors)),
        sanitize_cell(_join_entries([g.cause for g in guides])),
        sanitize_cell(_join_entries([g.fix_with_example() for g in guides])),
    )
    return cells


def build_rows(objects: Iterable[ObjectResult],
               all_objects: Optional[Sequence[ObjectResult]] = None) -> Iterator[tuple[str, ...]]:
    """Report rows for `objects`. `all_objects` (the whole result) is used to find the other lines of
    a duplicated name even when only some objects are exported."""
    objects = objects if isinstance(objects, (tuple, list)) else tuple(objects)
    duplicates = duplicate_line_index(all_objects if all_objects is not None else objects)
    for obj in objects:
        yield build_row(obj, duplicates)


# --------------------------------------------------------------------------- default name / folder
def default_report_filename(now: datetime) -> str:
    """scene_validation_report_20261219_093000.csv (from the given time, the real clock in the app)."""
    return "scene_validation_report_%s.csv" % now.strftime("%Y%m%d_%H%M%S")


def default_save_folder(home: Optional[Path] = None, documents: Optional[Path] = None) -> Path:
    """Documents folder of the user if it exists, else the home folder.

    `documents` is the folder the operating system reports (the GUI asks Qt for it; this module stays
    free of Qt). It is used first if it exists; otherwise home/Documents, otherwise home.

    Not the source CSV's folder on purpose: that folder may be a shared, synchronized or version-
    controlled folder where a new report file would be unexpected, and keeping reports away from the
    source files makes an accidental overwrite of the source impossible by default.
    """
    if documents is not None and documents.is_dir():
        return documents
    home = home or Path.home()
    fallback = home / "Documents"
    return fallback if fallback.is_dir() else home


# --------------------------------------------------------------------------- path protection
def _strip_extended_prefix(path: str) -> str:
    for prefix in ("\\\\?\\UNC\\", "\\\\?\\"):
        if path.startswith(prefix):
            return ("\\\\" + path[len(prefix):]) if prefix.endswith("UNC\\") else path[len(prefix):]
    return path


def _normalized(path: Path | str) -> str:
    absolute = os.path.abspath(_strip_extended_prefix(os.fspath(path)))
    return os.path.normcase(os.path.realpath(absolute))


def _same_existing(a: Path | str, b: Path | str) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def is_same_file(a: Path | str, b: Path | str) -> bool:
    """True if both paths point at the same file, whatever the spelling.

    Covers upper/lower case, relative paths, "..", symbolic links, hard links, 8.3 short names, UNC /
    extended-length prefixes (os.path.samefile compares the real file identity) and, for a destination
    that does not exist yet, "same folder + same file name".
    """
    if _same_existing(a, b):
        return True
    if _normalized(a) == _normalized(b):
        return True
    pa, pb = Path(_strip_extended_prefix(os.fspath(a))), Path(_strip_extended_prefix(os.fspath(b)))
    return (os.path.normcase(pa.name) == os.path.normcase(pb.name)
            and _same_existing(pa.parent, pb.parent))


def _replace(source: Path, dest: Path) -> None:
    """os.replace as a small function of our own, so a test can replace just this one call."""
    os.replace(source, dest)


def check_destination(dest: Path, protected: Sequence[Path]) -> None:
    for path in protected:
        if is_same_file(dest, path):
            raise ProtectedPathError(
                "선택한 저장 위치가 검사한 원본 CSV 파일과 같습니다. 원본 파일은 덮어쓸 수 없으니 "
                "다른 파일 이름이나 다른 폴더를 선택해 주세요.")
    if dest.is_dir():
        raise ExportError("선택한 저장 위치가 폴더입니다. 파일 이름까지 입력해 주세요.")
    if not dest.parent.is_dir():
        raise ExportError("저장할 폴더를 찾을 수 없습니다. 폴더가 있는지 확인하고 다시 선택해 주세요.")


def translate_os_error(exc: OSError) -> ExportError:
    """Plain Korean text for a failed file operation (never the system's own message)."""
    winerror = getattr(exc, "winerror", None)
    if winerror in (32, 33):
        return ExportError("다른 프로그램(예: 엑셀)이 이 파일을 사용 중이라 저장할 수 없습니다. "
                           "그 프로그램에서 파일을 닫은 뒤 다시 저장하거나 다른 이름으로 저장해 주세요.", repr(exc))
    if isinstance(exc, PermissionError) or exc.errno == errno.EACCES:
        return ExportError("이 위치에 저장할 권한이 없거나, 같은 이름의 파일이 다른 프로그램(예: 엑셀)에서 "
                           "열려 있습니다. 파일을 닫거나 다른 폴더를 선택해 주세요.", repr(exc))
    if exc.errno == errno.ENOSPC or winerror in (39, 112):
        return ExportError("저장 공간이 부족합니다. 디스크 공간을 확보하거나 다른 드라이브를 선택해 주세요.", repr(exc))
    if isinstance(exc, FileNotFoundError) or winerror in (2, 3):
        return ExportError("저장할 폴더를 찾을 수 없습니다. 폴더가 있는지 확인하고 다시 선택해 주세요.", repr(exc))
    return ExportError("파일을 저장하지 못했습니다. 저장 위치와 파일 이름을 확인하고 다시 시도해 주세요.", repr(exc))


# --------------------------------------------------------------------------- saving
def save_report(objects: Sequence[ObjectResult], dest: Path | str, protected: Sequence[Path] = (),
                all_objects: Optional[Sequence[ObjectResult]] = None,
                should_cancel: Optional[ShouldCancel] = None) -> SaveResult:
    """Write the report for `objects` to `dest` safely (see the module comment).

    Raises ProtectedPathError / ExportError (Korean `user_message`) or ExportCancelled. Never leaves a
    temporary or half-written file, and never touches an existing `dest` unless the new file is complete.
    """
    dest = Path(dest)
    check_destination(dest, protected)
    cancelled = should_cancel or (lambda: False)
    try:
        fd, tmp_name = tempfile.mkstemp(prefix=".report_", suffix=".tmp", dir=dest.parent)
    except OSError as exc:
        raise translate_os_error(exc) from exc
    tmp = Path(tmp_name)
    try:
        try:
            handle = os.fdopen(fd, "w", encoding="utf-8-sig", newline="")
        except BaseException:
            os.close(fd)
            raise
        count = 0
        with handle:
            writer = csv.writer(handle, lineterminator="\r\n")
            writer.writerow(COLUMNS)
            for row in build_rows(objects, all_objects):
                writer.writerow(row)
                count += 1
                if count % CANCEL_CHECK_EVERY == 0:
                    if cancelled():
                        raise ExportCancelled()
                    time.sleep(PAUSE_SECONDS)  # a worker thread that never pauses can starve the window
            handle.flush()
            os.fsync(handle.fileno())
        if cancelled():
            raise ExportCancelled()
        check_destination(dest, protected)  # again, right before the file appears under its final name
        _replace(tmp, dest)
    except BaseException as exc:
        try:
            tmp.unlink()
        except OSError:
            pass
        if isinstance(exc, OSError):
            raise translate_os_error(exc) from exc
        raise
    return SaveResult(dest, count)
