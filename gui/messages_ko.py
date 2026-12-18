"""Korean display texts for engine codes and errors.

This module only translates codes into explanations. It never decides whether an
object is valid: that is always the C++ engine's job.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .models import (
    EngineError,
    EngineExecutionError,
    EngineNotFoundError,
    EngineTimeoutError,
    InputFileError,
    InvalidResponseError,
)


@dataclass(frozen=True)
class Message:
    title: str  # short name of the problem
    cause: str  # what is wrong
    fix: str  # how to fix it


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
        "Scale이 0 이하이거나 숫자가 아닌 값(NaN, 무한대)입니다.",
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
        return Message(
            "검사 엔진을 찾을 수 없습니다",
            "검사 프로그램 파일을 찾을 수 없습니다. 프로그램 폴더가 손상되었거나 일부 파일이 "
            "삭제되었을 수 있습니다.",
            "프로그램을 다시 내려받아 압축을 푼 뒤 실행해 주세요.",
        )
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
