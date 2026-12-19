"""Data models, exceptions and JSON deserialization for the Scene Validator engine.

The C++ engine decides what is valid. This module only checks that the engine's
JSON has the documented shape and is internally consistent; it never re-implements
validation rules (name / duplicate / scale checks).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Literal, Optional

SUPPORTED_SCHEMA_VERSION = 1

Status = Literal["ok", "validation_error", "input_error"]

STATUS_EXIT_CODE: dict[str, int] = {"ok": 0, "validation_error": 1, "input_error": 2}


# --------------------------------------------------------------------------- exceptions
class EngineError(Exception):
    """Base class for every error raised by the engine integration layer."""


class EngineNotFoundError(EngineError):
    """The engine executable does not exist. `searched` lists the checked paths."""

    def __init__(self, message: str, searched: tuple[str, ...] = ()) -> None:
        super().__init__(message)
        self.searched = searched


class InputFileError(EngineError):
    """The CSV file could not be read (missing, directory, permission, other OSError)."""

    def __init__(self, message: str, path: str = "") -> None:
        super().__init__(message)
        self.path = path


class EngineExecutionError(EngineError):
    """The engine could not be started, crashed, or exited with a code other than 0/1/2.

    `started` is False when the operating system could not even create the process (so no engine
    time passed); the window then hides the engine duration.
    """

    def __init__(self, message: str, returncode: Optional[int] = None, stderr: str = "",
                 started: bool = True) -> None:
        super().__init__(message)
        self.returncode = returncode
        self.stderr = stderr
        self.started = started


class EngineTimeoutError(EngineError):
    """The engine did not finish within the time limit."""

    def __init__(self, message: str, timeout_seconds: float = 0.0) -> None:
        super().__init__(message)
        self.timeout_seconds = timeout_seconds


class InvalidResponseError(EngineError):
    """The engine output could not be interpreted (also raised for missing fields / wrong types)."""


class InvalidJsonError(InvalidResponseError):
    """Empty stdout, invalid UTF-8, JSON syntax error, NaN/Infinity constants, duplicate keys."""


class UnsupportedSchemaVersionError(InvalidResponseError):
    """schema_version is an integer but not a supported one."""


class ResponseInconsistentError(InvalidResponseError):
    """status vs. exit code mismatch, or summary vs. objects mismatch."""


# --------------------------------------------------------------------------- data models
@dataclass(frozen=True)
class ValidationSummary:
    total: int
    valid: int
    error: int


@dataclass(frozen=True)
class ObjectResult:
    line: int
    name: str
    scale: str  # original numeric text, kept as a string on purpose
    errors: tuple[str, ...]  # fixed engine error codes, e.g. "INVALID_SCALE"

    @property
    def is_valid(self) -> bool:
        """True when the engine reported no errors for this object."""
        return not self.errors


@dataclass(frozen=True)
class InputError:
    code: str
    line: Optional[int]


@dataclass(frozen=True)
class ValidationResult:
    status: Status
    exit_code: int
    schema_version: int
    engine_version: str
    summary: Optional[ValidationSummary]
    objects: tuple[ObjectResult, ...]
    input_error: Optional[InputError]


# --------------------------------------------------------------------------- deserialization
def _reject_constant(name: str) -> Any:
    raise ValueError("non-standard JSON constant: " + name)


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [key for key, _ in pairs]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate keys: %r" % (keys,))
    return dict(pairs)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _require(obj: dict[str, Any], key: str, where: str) -> Any:
    if key not in obj:
        raise InvalidResponseError("missing required field: %s.%s" % (where, key))
    return obj[key]


def _require_dict(value: Any, where: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise InvalidResponseError("%s must be an object, got %s" % (where, type(value).__name__))
    return value


def _require_count(value: Any, where: str) -> int:
    if not _is_int(value) or value < 0:
        raise InvalidResponseError("%s must be a non-negative integer, got %r" % (where, value))
    return value


def _parse_object(raw: Any, index: int) -> ObjectResult:
    where = "objects[%d]" % index
    obj = _require_dict(raw, where)
    line = _require(obj, "line", where)
    if not _is_int(line) or line < 1:
        raise InvalidResponseError("%s.line must be an integer >= 1, got %r" % (where, line))
    name = _require(obj, "name", where)
    if not isinstance(name, str):
        raise InvalidResponseError("%s.name must be a string, got %r" % (where, name))
    scale = _require(obj, "scale", where)
    if not isinstance(scale, str):
        raise InvalidResponseError("%s.scale must be a string, got %r" % (where, scale))
    errors = _require(obj, "errors", where)
    if not isinstance(errors, list) or not all(isinstance(e, str) for e in errors):
        raise InvalidResponseError("%s.errors must be a list of strings, got %r" % (where, errors))
    return ObjectResult(line=line, name=name, scale=scale, errors=tuple(errors))


def _stderr_hint(stderr: str) -> str:
    stderr = stderr.strip()
    return (" stderr: " + stderr[:200]) if stderr else ""


def parse_engine_output(stdout: bytes, exit_code: int, stderr: str = "") -> ValidationResult:
    """Deserialize engine stdout (UTF-8 JSON) into a ValidationResult.

    `stderr` is only used to make error messages more helpful.
    """
    if not stdout.strip():
        raise InvalidJsonError(
            "engine produced empty stdout (exit code %d).%s" % (exit_code, _stderr_hint(stderr))
        )
    try:
        text = stdout.decode("utf-8")  # strict
        doc = json.loads(
            text,
            parse_constant=_reject_constant,
            object_pairs_hook=_reject_duplicate_keys,
        )
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:  # JSONDecodeError is a ValueError
        raise InvalidJsonError(
            "engine stdout is not valid strict JSON (exit code %d): %s.%s"
            % (exit_code, exc, _stderr_hint(stderr))
        ) from exc

    root = _require_dict(doc, "root")

    schema_version = _require(root, "schema_version", "root")
    if not _is_int(schema_version):
        raise InvalidResponseError("schema_version must be an integer, got %r" % (schema_version,))
    if schema_version != SUPPORTED_SCHEMA_VERSION:
        raise UnsupportedSchemaVersionError(
            "unsupported schema_version %d (supported: %d)"
            % (schema_version, SUPPORTED_SCHEMA_VERSION)
        )

    engine_version = _require(root, "engine_version", "root")
    if not isinstance(engine_version, str):
        raise InvalidResponseError("engine_version must be a string, got %r" % (engine_version,))

    status = _require(root, "status", "root")
    if not isinstance(status, str) or status not in STATUS_EXIT_CODE:
        raise InvalidResponseError("status must be one of %s, got %r" % (list(STATUS_EXIT_CODE), status))
    if STATUS_EXIT_CODE[status] != exit_code:
        raise ResponseInconsistentError(
            "status %r does not match exit code %d (expected %d)"
            % (status, exit_code, STATUS_EXIT_CODE[status])
        )

    if status == "input_error":
        err = _require_dict(_require(root, "error", "root"), "error")
        code = _require(err, "code", "error")
        if not isinstance(code, str) or not code:
            raise InvalidResponseError("error.code must be a non-empty string, got %r" % (code,))
        line = _require(err, "line", "error")
        if line is not None and (not _is_int(line) or line < 1):
            raise InvalidResponseError("error.line must be null or an integer >= 1, got %r" % (line,))
        # The engine never mixes an input error with validation results: contract violation.
        extra = [key for key in ("summary", "objects") if key in root]
        if extra:
            raise ResponseInconsistentError(
                "status 'input_error' must not contain %s" % ", ".join(extra)
            )
        return ValidationResult(
            status="input_error", exit_code=exit_code, schema_version=schema_version,
            engine_version=engine_version, summary=None, objects=(),
            input_error=InputError(code=code, line=line),
        )

    summary_raw = _require_dict(_require(root, "summary", "root"), "summary")
    summary = ValidationSummary(
        total=_require_count(_require(summary_raw, "total", "summary"), "summary.total"),
        valid=_require_count(_require(summary_raw, "valid", "summary"), "summary.valid"),
        error=_require_count(_require(summary_raw, "error", "summary"), "summary.error"),
    )
    objects_raw = _require(root, "objects", "root")
    if not isinstance(objects_raw, list):
        raise InvalidResponseError("objects must be a list, got %s" % type(objects_raw).__name__)
    objects = tuple(_parse_object(item, i) for i, item in enumerate(objects_raw))

    error_count = sum(1 for o in objects if not o.is_valid)
    if summary.total != len(objects):
        raise ResponseInconsistentError(
            "summary.total (%d) != number of objects (%d)" % (summary.total, len(objects))
        )
    if summary.error != error_count:
        raise ResponseInconsistentError(
            "summary.error (%d) != objects with errors (%d)" % (summary.error, error_count)
        )
    if summary.valid != len(objects) - error_count:
        raise ResponseInconsistentError(
            "summary.valid (%d) != valid objects (%d)" % (summary.valid, len(objects) - error_count)
        )
    if status == "ok" and summary.error != 0:
        raise ResponseInconsistentError("status 'ok' but summary.error is %d" % summary.error)
    if status == "validation_error" and summary.error < 1:
        raise ResponseInconsistentError("status 'validation_error' but summary.error is 0")

    return ValidationResult(
        status=status, exit_code=exit_code, schema_version=schema_version,  # type: ignore[arg-type]
        engine_version=engine_version, summary=summary, objects=objects, input_error=None,
    )
