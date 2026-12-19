"""Check-duration helpers: pure functions and a small injectable stopwatch (no Qt).

Two different durations exist, and the window never mixes them up:

* ENGINE interval: measured in the worker thread around `EngineClient.validate_file()` only
  (read the CSV file + start the engine process + parse its JSON).
* TOTAL interval (the headline, "검사 완료 · 1.02초"): from the moment the user's request
  (open file / rescan) reaches `MainWindow._start_validation` to the moment the result screen has
  been filled in and switched on (before Qt paints it). It includes the engine interval plus thread
  start-up, signal delivery and filling the table model.

Both use `time.perf_counter()` (a monotonic clock that is not affected by clock changes). The clock
is injectable so tests can use a fake one.
"""
from __future__ import annotations

import time
from typing import Callable, Optional

Clock = Callable[[], float]
DEFAULT_CLOCK: Clock = time.perf_counter


class Stopwatch:
    """Measures one interval with an injectable clock. `elapsed` is None until stop() was called."""

    def __init__(self, clock: Clock = DEFAULT_CLOCK) -> None:
        self._clock = clock
        self._start: Optional[float] = None
        self._end: Optional[float] = None

    def start(self) -> None:
        self._start = self._clock()
        self._end = None

    def stop(self) -> Optional[float]:
        if self._start is not None and self._end is None:
            self._end = self._clock()
        return self.elapsed

    @property
    def elapsed(self) -> Optional[float]:
        if self._start is None or self._end is None:
            return None
        return elapsed_seconds(self._start, self._end)


def elapsed_seconds(start: float, end: float) -> float:
    """end - start, never negative (a broken clock must not show a negative time)."""
    return max(0.0, end - start)


def format_seconds(seconds: float) -> str:
    """'1.02초', '0.00초', '1분 5.3초'. Rounded to 2 decimals below one minute."""
    seconds = max(0.0, seconds)
    if seconds < 60:
        return "%.2f초" % seconds
    minutes, rest = divmod(seconds, 60)
    return "%d분 %.1f초" % (int(minutes), rest)


def status_text(finished: bool, total_seconds: Optional[float]) -> str:
    """Headline: '검사 완료 · 1.02초'. `finished` False (file could not be checked): '검사 중단 · ...'."""
    head = "검사 완료" if finished else "검사 중단"
    if total_seconds is None:
        return head
    return "%s · %s" % (head, format_seconds(total_seconds))


def engine_text(engine_seconds: Optional[float]) -> str:
    """Small secondary text next to the headline ('' when the engine interval is unknown)."""
    if engine_seconds is None:
        return ""
    return "엔진 %s" % format_seconds(engine_seconds)


def tooltip_text(total_seconds: Optional[float], engine_seconds: Optional[float]) -> str:
    lines = []
    if total_seconds is not None:
        lines.append("전체 %s: 검사 요청 시점부터 결과 화면 표시까지 걸린 시간입니다." % format_seconds(total_seconds))
    if engine_seconds is not None:
        lines.append("엔진 %s: 그중 파일 읽기, 검사 엔진 실행, 결과 해석에 걸린 시간입니다."
                     % format_seconds(engine_seconds))
    return "\n".join(lines)
