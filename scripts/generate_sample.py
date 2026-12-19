"""Generate a large sample CSV (name,scale) for performance tests of Scene Validator.

Only the Python standard library is used. With the same Python version, the same options always give the same file.

Usage examples (run from anywhere; --output is required and must be a NEW file):
    .venv\\Scripts\\python.exe -I scripts\\generate_sample.py --rows 50000 --error-rate 0.2 --seed 1 --output C:\\temp\\rows_50k.csv
    .venv\\Scripts\\python.exe -I scripts\\generate_sample.py --rows 100000 --output C:\\temp\\rows_100k.csv

Do not put the generated files into the repository: they are big and can be made again at any time.
An existing output file is never overwritten (there is deliberately no "force" option).

Expected counts
---------------
"Expected errors" is the number of OBJECTS that the engine should report as errors (summary.error).
Every member of a duplicated name counts, and an object with two problems counts once. The counts
come from how the file was built here, they are not a second validation: the tests compare them with
the real engine.

Exit codes: 0 = created, 1 = could not create the file (e.g. it exists), 2 = wrong arguments.
"""
from __future__ import annotations

import argparse
import os
import random
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Sequence

CATEGORIES = ("Building", "Car", "StreetLamp", "Tree", "Road", "Bench", "Sign", "TrafficLight",
              "Fence", "TrashCan", "BusStop", "Fountain", "Planter", "Hydrant")
# How an invalid name is spelled (the row number keeps every invalid name unique, so these never
# turn into accidental duplicates).
INVALID_NAME_FORMATS = ("{cat}_{n:07d}", "sm_{cat}_{n:07d}", "SM_{cat} {n:07d}", "SM-{cat}-{n:07d}",
                        "SM_{cat}_한글{n:07d}")
INVALID_SCALES = ("0", "0.0", "-1.0", "-0.5", "-2.25")
KIND_NAME, KIND_SCALE, KIND_BOTH, KIND_DUPLICATE = "name", "scale", "both", "duplicate"
KINDS = (KIND_NAME, KIND_SCALE, KIND_BOTH, KIND_DUPLICATE)
MAX_ROWS = 1_000_000


@dataclass(frozen=True)
class Plan:
    rows: int
    errors: int  # expected objects with at least one error

    @property
    def valid(self) -> int:
        return self.rows - self.errors


def make_plan(rows: int, error_rate: float) -> Plan:
    return Plan(rows, min(rows, round(rows * error_rate)))


def build_lines(rows: int, error_rate: float, seed: int) -> tuple[list[str], Plan]:
    """The CSV lines (header first, without line breaks) and the expected counts."""
    rng = random.Random(seed)
    plan = make_plan(rows, error_rate)
    names = ["SM_%s_%07d" % (CATEGORIES[(n - 1) % len(CATEGORIES)], n) for n in range(1, rows + 1)]
    scales = ["%.2f" % rng.uniform(0.1, 20.0) for _ in range(rows)]
    categories = [CATEGORIES[(n - 1) % len(CATEGORIES)] for n in range(1, rows + 1)]

    positions = rng.sample(range(rows), plan.errors)  # which rows get a problem
    cursor = 0
    while cursor < len(positions):
        left = len(positions) - cursor
        kind = rng.choice(KINDS)
        if kind == KIND_DUPLICATE and left < 2:
            kind = KIND_NAME  # a duplicate needs at least two rows
        if kind == KIND_DUPLICATE:
            size = min(rng.choice((2, 3)), left)
            group = positions[cursor:cursor + size]
            for index in group[1:]:
                names[index] = names[group[0]]  # same name as the first one: all of them are errors
            if rng.random() < 0.3:
                scales[group[-1]] = rng.choice(INVALID_SCALES)  # duplicate and invalid scale together
            cursor += size
            continue
        index = positions[cursor]
        if kind in (KIND_NAME, KIND_BOTH):
            names[index] = rng.choice(INVALID_NAME_FORMATS).format(cat=categories[index], n=index + 1)
        if kind in (KIND_SCALE, KIND_BOTH):
            scales[index] = rng.choice(INVALID_SCALES)
        cursor += 1

    lines = ["name,scale"] + ["%s,%s" % pair for pair in zip(names, scales)]
    return lines, plan


def write_new_file(output: Path, lines: Sequence[str]) -> None:
    """Write to a temporary file next to `output`, then rename it. Never overwrites `output`.

    os.rename (unlike os.replace) fails with FileExistsError on Windows when the target exists, so a
    file that appeared meanwhile is kept. A failure in between leaves no temporary file behind.
    """
    fd, tmp_name = tempfile.mkstemp(prefix=".generate_", suffix=".tmp", dir=output.parent)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:  # UTF-8 without BOM, LF
            handle.write("\n".join(lines))
            handle.write("\n")
        os.rename(tmp, output)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def _rows(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError("행 수는 정수여야 합니다: %s" % text) from None
    if not 1 <= value <= MAX_ROWS:
        raise argparse.ArgumentTypeError("행 수는 1 이상 %s 이하여야 합니다: %d" % (format(MAX_ROWS, ","), value))
    return value


def _rate(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError("오류 비율은 0~1 사이의 숫자여야 합니다: %s" % text) from None
    if not 0.0 <= value <= 1.0:  # also False for nan
        raise argparse.ArgumentTypeError("오류 비율은 0 이상 1 이하여야 합니다 (예: 0.2 = 20%%): %s" % text)
    return value


def _seed(text: str) -> int:
    try:
        return int(text)
    except ValueError:
        raise argparse.ArgumentTypeError("랜덤 시드는 정수여야 합니다: %s" % text) from None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scene Validator 성능 테스트용 CSV(name,scale)를 만듭니다. 기존 파일은 덮어쓰지 않습니다.")
    parser.add_argument("--rows", type=_rows, default=50000, help="만들 오브젝트 행 수 (기본 50000)")
    parser.add_argument("--error-rate", type=_rate, default=0.2, help="오류 오브젝트 비율 0~1 (기본 0.2)")
    parser.add_argument("--seed", type=_seed, default=1, help="랜덤 시드 (같으면 같은 파일, 기본 1)")
    parser.add_argument("--output", type=Path, required=True, help="만들 CSV 파일 경로 (새 파일이어야 합니다)")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass
    args = build_parser().parse_args(argv)  # wrong arguments: Korean message, exit code 2
    output: Path = args.output
    if output.is_dir():
        print("저장 위치가 폴더입니다. 파일 이름까지 입력해 주세요: %s" % output, file=sys.stderr)
        return 2
    if not output.parent.is_dir():
        print("저장할 폴더를 찾을 수 없습니다. 폴더를 먼저 만들어 주세요: %s" % output.parent, file=sys.stderr)
        return 2
    if output.exists():
        print("이미 같은 이름의 파일이 있어 만들지 않았습니다. 다른 이름을 지정해 주세요: %s" % output,
              file=sys.stderr)
        return 1
    lines, plan = build_lines(args.rows, args.error_rate, args.seed)
    try:
        write_new_file(output, lines)
    except FileExistsError:
        print("이미 같은 이름의 파일이 있어 만들지 않았습니다. 다른 이름을 지정해 주세요: %s" % output,
              file=sys.stderr)
        return 1
    except OSError as exc:
        print("파일을 만들지 못했습니다 (%s). 저장 위치와 권한을 확인해 주세요: %s" % (exc.strerror or "입출력 오류", output),
              file=sys.stderr)
        return 1
    print("만들었습니다: %s" % output)
    print("행 수: %d" % plan.rows)
    print("예상 정상 오브젝트: %d" % plan.valid)
    print("예상 오류 오브젝트: %d" % plan.errors)
    print("랜덤 시드: %d / 오류 비율: %s" % (args.seed, args.error_rate))
    return 0


if __name__ == "__main__":
    sys.exit(main())
