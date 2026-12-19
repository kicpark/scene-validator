"""Background thread that runs the engine so the window never freezes."""
from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Optional, Sequence

from PySide6.QtCore import QThread, Signal

from . import exporter
from .engine_client import EngineClient
from .models import EngineError, EngineExecutionError, EngineNotFoundError, InputFileError, ObjectResult
from .timing import DEFAULT_CLOCK, Clock, Stopwatch

log = logging.getLogger(__name__)


def engine_never_started(exc: BaseException) -> bool:
    """True if the engine process never ran (CSV unreadable / engine missing / cannot be created)."""
    return isinstance(exc, (EngineNotFoundError, InputFileError)) or (
        isinstance(exc, EngineExecutionError) and not exc.started)


class ValidationThread(QThread):
    """Calls `client.validate_file(path)` in run() (a non-GUI thread), then emits one signal."""

    # Both signals carry the generation number first, so the window can ignore an outdated check
    # without asking Qt "who sent this?" (sender()).
    succeeded = Signal(int, object)  # generation, ValidationResult
    failed = Signal(int, object)  # generation, EngineError (or another Exception for a bug)

    def __init__(self, client: EngineClient, path: Path, generation: int = 0,
                 clock: Clock = DEFAULT_CLOCK) -> None:
        super().__init__()
        self._client = client
        self._path = path
        self.generation = generation  # lets the window ignore results of an older check
        self._clock = clock
        # ENGINE interval (see gui/timing.py): only the EngineClient call, measured in the worker thread.
        # Written before a signal is emitted, read by the GUI thread afterwards: no lock needed.
        self.engine_seconds: Optional[float] = None

    def run(self) -> None:  # runs in the worker thread
        watch = Stopwatch(self._clock)
        watch.start()
        try:
            result = self._client.validate_file(self._path)
            self.engine_seconds = watch.stop()
        except EngineError as exc:
            seconds = watch.stop()
            # A process that never started has no engine time: keep None so the window hides it.
            self.engine_seconds = None if engine_never_started(exc) else seconds
            log.warning("validation failed: %s: %s", type(exc).__name__, exc)
            self.failed.emit(self.generation, exc)
        except Exception as exc:  # a bug somewhere: never let it kill the thread silently
            self.engine_seconds = watch.stop()
            log.exception("unexpected error while validating")
            self.failed.emit(self.generation, exc)
        else:
            self.succeeded.emit(self.generation, result)


class ExportThread(QThread):
    """Writes the report file in run() (a non-GUI thread). Touches no Qt model or widget.

    It only receives immutable data (tuples of frozen ObjectResult objects and Paths), so the user can
    keep sorting and filtering in the window while it works.
    """

    succeeded = Signal(int, object)  # generation, exporter.SaveResult
    failed = Signal(int, object)  # generation, ExportError (or another Exception for a bug)

    def __init__(self, objects: Sequence[ObjectResult], all_objects: Sequence[ObjectResult], dest: Path,
                 protected: Sequence[Path], generation: int = 0) -> None:
        super().__init__()
        self._objects = objects
        self._all_objects = all_objects
        self._dest = dest
        self._protected = tuple(protected)
        self.generation = generation
        self._cancel = threading.Event()

    def request_cancel(self) -> None:
        """Ask the thread to stop at the next check; it deletes its temporary file before it ends."""
        self._cancel.set()

    def run(self) -> None:  # runs in the worker thread
        try:
            result = exporter.save_report(self._objects, self._dest, self._protected, self._all_objects,
                                          should_cancel=self._cancel.is_set)
        except exporter.ExportCancelled:
            log.info("report export cancelled")
            self.failed.emit(self.generation, exporter.ExportCancelled())
        except exporter.ExportError as exc:
            log.warning("report export failed: %s", exc)
            self.failed.emit(self.generation, exc)
        except Exception as exc:
            log.exception("unexpected error while saving the report")
            self.failed.emit(self.generation, exc)
        else:
            self.succeeded.emit(self.generation, result)
