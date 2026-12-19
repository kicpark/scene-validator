"""Korean display texts for engine codes and errors.

This module only translates codes into explanations. It never decides whether an
object is valid: that is always the C++ engine's job.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Mapping, Optional, Sequence

from .models import (
    EngineError,
    EngineExecutionError,
    EngineNotFoundError,
    EngineTimeoutError,
    InputFileError,
    InvalidResponseError,
    ObjectResult,
)


@dataclass(frozen=True)
class Message:
    title: str  # short name of the problem
    cause: str  # what is wrong
    fix: str  # how to fix it


# Missing-engine guidance. packaging/usage_ko.txt must contain exactly these two sentences
# (checked by gui/tests/test_version_consistency.py), so the screen and the manual say the same.
ENGINE_MISSING_REASON = "프로그램 폴더가 손상되었거나 일부 파일이 삭제되었을 수 있습니다."
ENGINE_MISSING_CAUSE = "검사 프로그램 파일을 찾을 수 없습니다. " + ENGINE_MISSING_REASON
ENGINE_MISSING_FIX = "ZIP 파일을 다시 압축 해제한 뒤 SceneValidator.exe를 실행해 주세요."


# One-line summary of what is checked (start screen footer). The rules themselves live in the engine.
RULES_SUMMARY = ("검사 항목: 이름 규칙(SM_로 시작하고 영문·숫자·밑줄만 사용) · 중복된 이름 · "
                 "Scale은 0보다 큰 숫자")

UTF8_GUIDE = (
    "파일이 UTF-8로 저장되어 있지 않습니다.\n"
    "엑셀: 다른 이름으로 저장 > 파일 형식에서 \"CSV UTF-8(쉼표로 분리)\"를 선택하세요.\n"
    "메모장: 다른 이름으로 저장 > 인코딩에서 \"UTF-8\"을 선택하세요."
)

# Codes from `objects[].errors` (validation errors).
VALIDATION_MESSAGES: dict[str, Message] = {
    "INVALID_NAME": Message(
        "이름 규칙 위반",
        "이름이 규칙에 맞지 않습니다. 이름은 SM_로 시작하고, 그 뒤에 영문자·숫자·밑줄(_)이 "
        "한 글자 이상 있어야 하며 대소문자를 구분합니다.",
        "예: SM_Chair_01 처럼 고쳐 주세요. 공백, 한글, 하이픈(-) 같은 문자는 쓸 수 없습니다.",
    ),
    "DUPLICATE_NAME": Message(
        "이름 중복",
        "같은 이름이 CSV 안에 두 번 이상 있습니다.",
        "오브젝트마다 서로 다른 이름이 되도록 하나 이상을 바꿔 주세요.",
    ),
    "INVALID_SCALE": Message(
        "Scale 값 오류",
        "Scale은 0보다 큰 유한한 숫자여야 합니다.",
        "0보다 큰 숫자로 고쳐 주세요. 예: 1.0",
    ),
}

# Codes from `error.code` (the file itself cannot be checked).
INPUT_ERROR_MESSAGES: dict[str, Message] = {
    "FILE_EMPTY": Message(
        "파일이 비어 있습니다",
        "CSV 파일에 내용이 없습니다.",
        "첫 줄에 name,scale 을 쓰고, 그 아래에 오브젝트 이름과 Scale을 한 줄씩 입력해 주세요.",
    ),
    "INVALID_HEADER": Message(
        "첫 줄(헤더)이 올바르지 않습니다",
        "첫 줄은 정확히 name,scale 이어야 합니다.",
        "첫 줄을 name,scale 로 고쳐 주세요. 대소문자와 공백도 정확해야 합니다.",
    ),
    "INVALID_COLUMN_COUNT": Message(
        "열 개수가 맞지 않습니다",
        "각 줄은 쉼표로 구분된 열이 정확히 2개(이름, Scale)여야 합니다.",
        "쉼표가 너무 많거나 적은 줄을 찾아 name,scale 형식으로 고쳐 주세요.",
    ),
    "QUOTES_NOT_SUPPORTED": Message(
        "큰따옴표는 사용할 수 없습니다",
        "큰따옴표(\")가 들어 있는 줄이 있습니다. 이 프로그램은 큰따옴표를 지원하지 않습니다.",
        "큰따옴표를 모두 지우고 이름과 Scale만 남겨 주세요.",
    ),
    "EMPTY_NAME": Message(
        "이름이 비어 있습니다",
        "이름 칸이 비어 있는 줄이 있습니다.",
        "해당 줄에 오브젝트 이름을 입력하거나, 필요 없는 줄이면 지워 주세요.",
    ),
    "SCALE_NOT_A_NUMBER": Message(
        "Scale을 숫자로 읽을 수 없습니다",
        "Scale 칸이 비어 있거나 숫자가 아닌 글자가 들어 있습니다.",
        "Scale을 숫자로 고쳐 주세요. 예: 1.0",
    ),
    "READ_FAILED": Message(
        "파일을 읽지 못했습니다",
        "검사 엔진이 입력 내용을 읽는 중 문제가 생겼습니다.",
        "파일이 손상되지 않았는지 확인한 뒤 [다시 검사]를 눌러 주세요.",
    ),
    "INVALID_UTF8": Message(
        "UTF-8 파일이 아닙니다",
        UTF8_GUIDE,
        "위 방법으로 UTF-8로 다시 저장한 뒤 [다시 검사]를 눌러 주세요.",
    ),
}


def unknown_message(code: str) -> Message:
    return Message(
        "알 수 없는 오류(코드: %s)" % code,
        "이 프로그램이 알지 못하는 오류 코드입니다.",
        "프로그램을 최신 버전으로 업데이트하거나 개발자에게 이 코드를 알려 주세요.",
    )


def validation_message(code: str) -> Message:
    return VALIDATION_MESSAGES.get(code) or unknown_message(code)


# --------------------------------------------------------------------------- concrete error guides
# The engine already decided that an object has INVALID_NAME / DUPLICATE_NAME / INVALID_SCALE. The
# functions below only choose WHICH sentence to show for that verdict, by looking at the raw text the
# engine returned (name, scale text, line number). They never decide validity: an object without an
# engine error code gets no guide, and text that does not clearly match a known shape gets the
# general message (validation_message) instead of a guess.
SCALE_EXAMPLE = "1.0"
NAME_EXAMPLE = "SM_Tree"
MAX_LISTED = 5  # at most this many line numbers / characters are named in a sentence

_DECIMAL_RE = re.compile(r"([+-]?)(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?", re.ASCII)
_INF_RE = re.compile(r"([+-]?)(inf|infinity)", re.ASCII | re.IGNORECASE)
_NAN_RE = re.compile(r"[+-]?nan", re.ASCII | re.IGNORECASE)
_NAME_CHAR_RE = re.compile(r"[A-Za-z0-9_]", re.ASCII)
NAME_PREFIX = "SM_"


@dataclass(frozen=True)
class ErrorGuide:
    """Everything the user sees about ONE engine error of ONE object."""
    code: str
    title: str
    cause: str  # "오류 원인"
    fix: str  # "해결 방법"
    example: Optional[str]  # "수정 예시" (a format example, not a promise that it is free to use)
    current_value: Optional[str]  # "현재 값"
    specific: bool  # False: only the general message could be given
    rule: str  # general text of this code (cause + fix), shown as a footnote next to a specific guide
    rule_fix: str

    def fix_with_example(self) -> str:
        return self.fix if not self.example else "%s 수정 예시: %s" % (self.fix, self.example)


def _classify_scale(text: str) -> Optional[str]:
    """'zero' / 'negative' / 'nan' / 'inf' / 'neg_inf' from the raw Scale text, or None if unsure."""
    cleaned = text.strip()
    if _NAN_RE.fullmatch(cleaned):
        return "nan"
    match = _INF_RE.fullmatch(cleaned)
    if match:
        return "neg_inf" if match.group(1) == "-" else "inf"
    match = _DECIMAL_RE.fullmatch(cleaned)
    if match:
        if not any(ch in "123456789" for ch in match.group(2)):  # 0, 0.0, -0, 0e5: all digits zero
            return "zero"
        if match.group(1) == "-":
            return "negative"
    return None  # e.g. a positive number or an unexpected shape: do not guess


def _scale_guide(obj: ObjectResult, general: Message) -> ErrorGuide:
    where = "CSV 파일의 %d번째 줄에서 Scale을 " % obj.line
    kind = _classify_scale(obj.scale)
    texts = {
        "zero": ("오브젝트의 크기가 0으로 설정되어 있습니다.",
                 where + "0보다 큰 값으로 변경한 후 다시 검사하세요."),
        "negative": ("오브젝트의 크기가 음수(%s)로 설정되어 있습니다." % obj.scale.strip(),
                     where + "0보다 큰 값으로 변경한 후 다시 검사하세요."),
        "nan": ("Scale 값이 숫자가 아닌 값(NaN)으로 설정되어 있습니다.",
                where + "0보다 큰 숫자로 변경한 후 다시 검사하세요."),
        "inf": ("오브젝트의 크기가 무한대(%s)로 설정되어 있습니다." % obj.scale.strip(),
                where + "0보다 큰 유한한 숫자로 변경한 후 다시 검사하세요."),
        "neg_inf": ("오브젝트의 크기가 음의 무한대(%s)로 설정되어 있습니다." % obj.scale.strip(),
                    where + "0보다 큰 유한한 숫자로 변경한 후 다시 검사하세요."),
    }
    if kind is None:
        return ErrorGuide("INVALID_SCALE", general.title, general.cause,
                          "CSV 파일의 %d번째 줄을 확인하세요. %s" % (obj.line, general.fix),
                          None, obj.scale, False, general.cause, general.fix)
    cause, fix = texts[kind]
    return ErrorGuide("INVALID_SCALE", general.title, cause, fix, SCALE_EXAMPLE, obj.scale, True,
                      general.cause, general.fix)


def _describe_char(ch: str) -> str:
    if ch.isspace():
        return "공백"
    if ch == "-":
        return "하이픈(-)"
    if "\uac00" <= ch <= "\ud7a3":
        return "한글(%s)" % ch
    return "'%s'" % ch


def _bad_characters(name: str, start: int) -> list[tuple[int, str]]:
    """(1-based position in the whole name, character) for characters outside A-Z a-z 0-9 _."""
    return [(i + 1, ch) for i, ch in enumerate(name) if i >= start and not _NAME_CHAR_RE.fullmatch(ch)]


def _name_guide(obj: ObjectResult, general: Message) -> ErrorGuide:
    name = obj.name

    def make(cause: str, fix: str, example: str) -> ErrorGuide:
        fix = "CSV 파일의 %d번째 줄에서 %s" % (obj.line, fix)
        return ErrorGuide("INVALID_NAME", general.title, cause, fix, example, name, True, general.cause, general.fix)

    def fallback() -> ErrorGuide:
        return ErrorGuide("INVALID_NAME", general.title, general.cause,
                          "CSV 파일의 %d번째 줄을 확인하세요. %s" % (obj.line, general.fix),
                          None, name, False, general.cause, general.fix)

    if name == NAME_PREFIX:
        return make('이름이 "SM_"뿐이고, 그 뒤에 영문자·숫자·밑줄로 된 이름 부분이 없습니다.',
                    "SM_ 뒤에 오브젝트 이름을 붙여 주세요.", NAME_EXAMPLE)
    bad = _bad_characters(name, len(NAME_PREFIX) if name.startswith(NAME_PREFIX) else 0)
    sanitized = "".join("_" if not _NAME_CHAR_RE.fullmatch(ch) else ch for ch in name)
    # A changed name is only proposed when every replaced character is plain ASCII (space, hyphen, ...)
    # and real letters/digits remain: "SM___" made of replaced Korean letters would mean nothing.
    body = sanitized[len(NAME_PREFIX):] if sanitized.startswith(NAME_PREFIX) else sanitized
    can_propose = all(ch.isascii() for _, ch in bad) and any(ch.isalnum() for ch in body)

    bad_text = ""
    if bad:
        listed = ", ".join("%d번째 글자 %s" % (pos, _describe_char(ch)) for pos, ch in bad[:MAX_LISTED])
        if len(bad) > MAX_LISTED:
            listed += " 외 %d개" % (len(bad) - MAX_LISTED)
        bad_text = "이름에 사용할 수 없는 문자가 있습니다: %s." % listed
    char_fix = "사용할 수 없는 문자를 지우거나 밑줄(_)로 바꿔 주세요."

    if name.startswith(NAME_PREFIX):
        if not bad:
            return fallback()  # looks fine to a human; the engine knows better: do not guess a reason
        return make(bad_text, char_fix, sanitized if can_propose else NAME_EXAMPLE)
    if name.casefold().startswith(NAME_PREFIX.casefold()):
        shown = name[:len(NAME_PREFIX)]
        cause = '이름이 대문자 "SM_"로 시작하지 않습니다. 현재 앞부분은 "%s"입니다. 대소문자를 구분합니다.' % shown
        if bad:
            cause += " " + bad_text
            return make(cause, "앞부분을 SM_로 고치고 " + char_fix,
                        NAME_PREFIX + body if can_propose else NAME_EXAMPLE)
        return make(cause, "앞부분을 SM_(대문자)로 고쳐 주세요.", NAME_PREFIX + name[len(NAME_PREFIX):])
    cause = '이름이 "SM_"로 시작하지 않습니다.'
    if bad:
        cause += " " + bad_text
    # Only propose a changed name when it is made of plain ASCII text we can fix with certainty.
    if name.isascii() and can_propose and any(_NAME_CHAR_RE.fullmatch(ch) and ch != "_" for ch in name):
        example = NAME_PREFIX + sanitized
        fix = "이름 앞에 SM_를 붙여 주세요." if not bad else "이름 앞에 SM_를 붙이고 " + char_fix
    else:
        example = NAME_EXAMPLE
        fix = "이름을 SM_로 시작하고 영문자·숫자·밑줄만 쓰는 형식으로 바꿔 주세요."
    return make(cause, fix, example)


def duplicate_line_index(objects: Sequence[ObjectResult]) -> dict[str, tuple[int, ...]]:
    """name -> CSV lines of the objects the ENGINE flagged DUPLICATE_NAME (display information only)."""
    lines: dict[str, list[int]] = {}
    for obj in objects:
        if "DUPLICATE_NAME" in obj.errors:
            lines.setdefault(obj.name, []).append(obj.line)
    return {name: tuple(sorted(found)) for name, found in lines.items()}


def _duplicate_guide(obj: ObjectResult, general: Message,
                     duplicates: Optional[Mapping[str, Sequence[int]]]) -> ErrorGuide:
    others = [line for line in (duplicates or {}).get(obj.name, ()) if line != obj.line]
    if not others:  # the engine result gives no partner line: say it in general terms
        return ErrorGuide("DUPLICATE_NAME", general.title, general.cause,
                          "CSV 파일의 %d번째 줄을 확인하세요. %s" % (obj.line, general.fix),
                          None, obj.name, False, general.cause, general.fix)
    listed = ", ".join(str(line) for line in others[:MAX_LISTED])
    if len(others) > MAX_LISTED:
        listed += " 외 %d곳" % (len(others) - MAX_LISTED)
    cause = '같은 이름("%s")이 CSV의 다른 줄에도 있습니다. 같은 이름이 있는 다른 줄 번호: %s.' % (obj.name, listed)
    fix = ("CSV 파일의 %d번째 줄 또는 같은 이름의 다른 줄에서 이름을 서로 다르게 바꾼 후 다시 검사하세요. "
           "번호를 붙일 때는 CSV에 이미 있는 다른 이름과 겹치지 않게 하세요." % obj.line)
    # A descriptive example on purpose: we only know the duplicated names, not every name in the file,
    # so a concrete new name could collide with an existing one.
    # The base of "<base>_01, <base>_02" must itself follow the naming rule. This only chooses the
    # wording of the example (it never re-judges validity): when the ENGINE also flagged INVALID_NAME,
    # the base is the corrected name that the name guide of this same object proposes.
    if "INVALID_NAME" in obj.errors:
        base = _name_guide(obj, validation_message("INVALID_NAME")).example or NAME_EXAMPLE
    else:
        is_plain = bool(obj.name) and all(_NAME_CHAR_RE.fullmatch(ch) for ch in obj.name)
        base = obj.name if is_plain else NAME_EXAMPLE
    example = "%s_01, %s_02 처럼 줄마다 서로 다른 이름" % (base, base)
    return ErrorGuide("DUPLICATE_NAME", general.title, cause, fix, example, obj.name, True, general.cause, general.fix)


def describe_errors(obj: ObjectResult,
                    duplicates: Optional[Mapping[str, Sequence[int]]] = None) -> tuple[ErrorGuide, ...]:
    """One guide per engine error code of `obj`, in the engine's order. Valid objects give ()."""
    guides: list[ErrorGuide] = []
    for code in obj.errors:
        general = validation_message(code)
        if code == "INVALID_SCALE":
            guides.append(_scale_guide(obj, general))
        elif code == "INVALID_NAME":
            guides.append(_name_guide(obj, general))
        elif code == "DUPLICATE_NAME":
            guides.append(_duplicate_guide(obj, general, duplicates))
        else:  # a code this version does not know: the general "unknown" text, no example
            guides.append(ErrorGuide(code, general.title, general.cause, general.fix, None, None,
                                     False, general.cause, general.fix))
    return tuple(guides)


def input_error_message(code: str, line: Optional[int] = None) -> Message:
    base = INPUT_ERROR_MESSAGES.get(code) or unknown_message(code)
    if line is None:
        return base
    return Message(base.title, "%d번째 줄에서 문제가 발견되었습니다.\n%s" % (line, base.cause), base.fix)


def engine_error_message(exc: BaseException) -> Message:
    """User-facing text for an exception. Never includes the exception's own (English) message."""
    if isinstance(exc, InputFileError):
        return Message(
            "파일을 열 수 없습니다",
            "선택한 파일을 읽지 못했습니다. 다른 프로그램(예: 엑셀)에서 사용 중이거나, "
            "파일이 삭제·이동되었거나, 읽기 권한이 없을 수 있습니다.",
            "파일이 열려 있다면 닫고, 파일이 그 위치에 있는지 확인한 뒤 [다시 검사]를 눌러 주세요.",
        )
    if isinstance(exc, EngineNotFoundError):
        return Message("검사 엔진을 찾을 수 없습니다", ENGINE_MISSING_CAUSE, ENGINE_MISSING_FIX)
    if isinstance(exc, EngineTimeoutError):
        return Message(
            "검사 시간이 너무 오래 걸립니다",
            "정해진 시간 안에 검사가 끝나지 않아 중단했습니다.",
            "파일이 지나치게 크지 않은지 확인하고, 나누어서 다시 검사해 보세요.",
        )
    if isinstance(exc, EngineExecutionError):
        return Message(
            "검사 엔진을 실행하지 못했습니다",
            "검사 엔진이 시작되지 않았거나 비정상적으로 종료되었습니다.",
            "잠시 후 [다시 검사]를 눌러 보세요. 계속되면 보안 프로그램이 엔진을 막고 있지 않은지 "
            "확인하거나 프로그램을 다시 설치해 주세요.",
        )
    if isinstance(exc, InvalidResponseError):
        return Message(
            "검사 결과를 해석하지 못했습니다",
            "검사 엔진의 응답이 예상한 형식이 아닙니다. 프로그램 문제일 가능성이 높습니다.",
            "[다시 검사]를 눌러 보세요. 계속되면 프로그램을 다시 설치해 주세요.",
        )
    if isinstance(exc, EngineError):
        return Message(
            "검사를 완료하지 못했습니다",
            "검사 중 문제가 발생했습니다.",
            "[다시 검사]를 눌러 보세요. 계속되면 프로그램을 다시 설치해 주세요.",
        )
    return Message(
        "예상하지 못한 오류가 발생했습니다",
        "검사 중 알 수 없는 문제가 발생했습니다.",
        "[다시 검사]를 눌러 보세요. 계속되면 프로그램을 다시 시작해 주세요.",
    )
