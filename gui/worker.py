"""Background thread that runs the engine so the window never freezes."""
from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from .engine_client import EngineClient
from .models import EngineError

log = logging.getLogger(__name__)


class ValidationThread(QThread):
    """Calls `client.validate_file(path)` in run() (a non-GUI thread), then emits one signal."""

    # Both signals carry the generation number first, so the window can ignore an outdated check
    # without asking Qt "who sent this?" (sender()).
    succeeded = Signal(int, object)  # generation, ValidationResult
    failed = Signal(int, object)  # generation, EngineError (or another Exception for a bug)

    def __init__(self, client: EngineClient, path: Path, generation: int = 0) -> None:
        super().__init__()
        self._client = client
        self._path = path
        self.generation = generation  # lets the window ignore results of an older check

    def run(self) -> None:  # runs in the worker thread
        try:
            result = self._client.validate_file(self._path)
        except EngineError as exc:
            log.warning("validation failed: %s: %s", type(exc).__name__, exc)
            self.failed.emit(self.generation, exc)
        except Exception as exc:  # a bug somewhere: never let it kill the thread silently
            log.exception("unexpected error while validating")
            self.failed.emit(self.generation, exc)
        else:
            self.succeeded.emit(self.generation, result)
