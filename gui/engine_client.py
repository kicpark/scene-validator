"""Runs the C++ validation engine (`scene-validator.exe --json -`) and returns typed results."""
from __future__ import annotations

import math
import os
import subprocess
import sys
from pathlib import Path
from typing import Optional, Union

from .models import (
    EngineError,
    EngineExecutionError,
    EngineNotFoundError,
    EngineTimeoutError,
    InputError,
    InputFileError,
    InvalidJsonError,
    InvalidResponseError,
    ObjectResult,
    ResponseInconsistentError,
    UnsupportedSchemaVersionError,
    ValidationResult,
    ValidationSummary,
    parse_engine_output,
)

__all__ = [
    "ENGINE_ENV_VAR", "EngineClient", "find_engine_path",
    "EngineError", "EngineExecutionError", "EngineNotFoundError", "EngineTimeoutError",
    "InputError", "InputFileError", "InvalidJsonError", "InvalidResponseError", "ObjectResult",
    "ResponseInconsistentError", "UnsupportedSchemaVersionError", "ValidationResult",
    "ValidationSummary",
]

ENGINE_ENV_VAR = "SCENE_VALIDATOR_ENGINE"
ENGINE_EXE_NAME = "scene-validator.exe"
_NORMAL_EXIT_CODES = (0, 1, 2)  # all three are well-defined engine answers


def find_engine_path(explicit: Union[Path, str, None] = None) -> Path:
    """Locate the engine executable.

    Priority: 1) explicit argument, 2) env var SCENE_VALIDATOR_ENGINE (not used when running as a
    packaged PyInstaller app), 3) packaged (PyInstaller) layout, 4) repository build/ folder.
    An explicitly given path (1, 2) never falls back to other candidates.
    """
    if explicit is not None:
        path = Path(explicit)
        if path.is_file():
            return path
        raise EngineNotFoundError("engine not found at explicit path: %s" % path, (str(path),))

    # In the packaged app the env var is ignored: only the bundled engine may be used.
    env_value = None if getattr(sys, "frozen", False) else os.environ.get(ENGINE_ENV_VAR)
    if env_value:
        path = Path(env_value)
        if path.is_file():
            return path
        raise EngineNotFoundError(
            "engine not found at path from %s: %s" % (ENGINE_ENV_VAR, path), (str(path),)
        )

    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(Path(meipass) / "engine" / ENGINE_EXE_NAME)
        candidates.append(Path(sys.executable).resolve().parent / "engine" / ENGINE_EXE_NAME)
    candidates.append(Path(__file__).resolve().parents[1] / "build" / ENGINE_EXE_NAME)

    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise EngineNotFoundError(
        "engine not found. searched: " + ", ".join(str(c) for c in candidates),
        tuple(str(c) for c in candidates),
    )


class EngineClient:
    def __init__(self, engine_path: Union[Path, str, None] = None, timeout_seconds: float = 30.0) -> None:
        if (
            isinstance(timeout_seconds, bool)
            or not isinstance(timeout_seconds, (int, float))
            or not math.isfinite(timeout_seconds)
            or timeout_seconds <= 0
        ):
            raise ValueError(
                "timeout_seconds must be a finite number > 0, got %r" % (timeout_seconds,)
            )
        self._explicit_path = engine_path
        self.timeout_seconds = timeout_seconds

    def validate_file(self, csv_path: Union[Path, str]) -> ValidationResult:
        """Validate a CSV file. The file is opened read-only in binary mode.

        Raises TypeError if csv_path is not str/PathLike (caller bug), InputFileError otherwise.
        """
        if os.fspath(csv_path) == "":  # Path("") would silently become "."
            raise InputFileError("cannot read CSV file: empty path", "")
        path = Path(csv_path)
        try:
            with open(path, "rb") as f:
                data = f.read()
        except (OSError, ValueError) as exc:  # ValueError: e.g. NUL character in the path
            raise InputFileError("cannot read CSV file %s: %s" % (path, exc), str(path)) from exc
        return self.validate_bytes(data)

    def validate_bytes(self, data: bytes) -> ValidationResult:
        """Validate raw CSV bytes. The bytes are sent to the engine unchanged."""
        if not isinstance(data, (bytes, bytearray, memoryview)):
            raise TypeError("data must be bytes-like, got %s" % type(data).__name__)
        engine = find_engine_path(self._explicit_path)
        try:
            completed = subprocess.run(
                [str(engine), "--json", "-"],
                input=data,
                capture_output=True,
                timeout=self.timeout_seconds,
                shell=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except FileNotFoundError as exc:
            raise EngineNotFoundError(
                "engine not found: %s" % engine, (str(engine),)
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise EngineTimeoutError(
                "engine did not finish within %s seconds" % self.timeout_seconds,
                self.timeout_seconds,
            ) from exc
        except OSError as exc:
            raise EngineExecutionError(
                "cannot start engine %s: %s" % (engine, exc), started=False
            ) from exc

        stderr_text = completed.stderr.decode("utf-8", errors="replace")  # diagnostics only
        if completed.returncode not in _NORMAL_EXIT_CODES:
            raise EngineExecutionError(
                "engine exited with unexpected code %d. %s" % (completed.returncode, stderr_text.strip()[:200]),
                completed.returncode,
                stderr_text,
            )
        return parse_engine_output(completed.stdout, completed.returncode, stderr_text)
