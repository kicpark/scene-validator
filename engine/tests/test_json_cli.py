"""scene-validator.exe --json - 의 실제 실행 결과를 엄격하게 검증한다.

표준 라이브러리(unittest, subprocess, json)만 사용한다.
실행: .venv\\Scripts\\python.exe -I engine\\tests\\test_json_cli.py
"""
import json
import re
import subprocess
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
EXE = REPO_ROOT / "build" / "scene-validator.exe"
VERSION_HPP = REPO_ROOT / "engine" / "version.hpp"


def read_engine_version():
    """engine/version.hpp 의 kVersion 값을 읽는다 (버전의 단일 출처)."""
    text = VERSION_HPP.read_text(encoding="utf-8")
    match = re.search(r'kVersion\s*=\s*"(\d+\.\d+\.\d+)"', text)
    assert match, "kVersion not found in version.hpp"
    return match.group(1)

STATUS_EXIT = {"ok": 0, "validation_error": 1, "input_error": 2}
HEADER = "name,scale\n"
# --self-test의 그룹별 Passed 수: 점수 10, CSV 20, 검증 16, JSON 마지막 값
EXPECTED_PASSED = [10, 20, 16, 62]


def _reject_constant(name):
    raise ValueError("non-standard JSON constant: " + name)


def _reject_duplicate_keys(pairs):
    keys = [key for key, _ in pairs]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate keys: %r" % (keys,))
    return dict(pairs)


def strict_loads(text):
    return json.loads(
        text,
        parse_constant=_reject_constant,
        object_pairs_hook=_reject_duplicate_keys,
    )


class JsonCliTest(unittest.TestCase):
    def run_exe(self, args, stdin=b""):
        self.assertTrue(
            EXE.is_file(),
            "executable not found: %s (run scripts\\check-build.cmd first)" % EXE,
        )
        return subprocess.run(
            [str(EXE)] + args, input=stdin, capture_output=True, timeout=30
        )

    def run_json(self, csv, expected_status):
        """csv(str 또는 bytes)를 stdin으로 보내고 검증된 JSON(dict)을 반환한다."""
        data = csv.encode("utf-8") if isinstance(csv, str) else csv
        result = self.run_exe(["--json", "-"], data)

        self.assertEqual(result.stderr, b"", "stderr must be empty")
        text = result.stdout.decode("utf-8")  # strict
        self.assertTrue(text.endswith("}\n"))
        doc = strict_loads(text)

        self.assertEqual(doc["schema_version"], 1)
        self.assertEqual(doc["engine_version"], read_engine_version())
        self.assertEqual(doc["status"], expected_status)
        self.assertEqual(result.returncode, STATUS_EXIT[expected_status])
        self.check_schema(doc)
        return doc

    def check_schema(self, doc):
        if doc["status"] == "input_error":
            self.assertEqual(set(doc), {"schema_version", "engine_version", "status", "error"})
            error = doc["error"]
            self.assertEqual(set(error), {"code", "line"})
            self.assertIsInstance(error["code"], str)
            self.assertTrue(error["line"] is None or type(error["line"]) is int)
            return

        self.assertEqual(
            set(doc), {"schema_version", "engine_version", "status", "summary", "objects"}
        )
        summary = doc["summary"]
        self.assertEqual(set(summary), {"total", "valid", "error"})
        for value in summary.values():
            self.assertIs(type(value), int)
        objects = doc["objects"]
        self.assertEqual(summary["total"], len(objects))
        self.assertEqual(summary["valid"] + summary["error"], summary["total"])
        self.assertEqual(
            summary["error"], sum(1 for obj in objects if obj["errors"])
        )
        for obj in objects:
            self.assertEqual(set(obj), {"line", "name", "scale", "errors"})
            self.assertIs(type(obj["line"]), int)
            self.assertIsInstance(obj["name"], str)
            self.assertIsInstance(obj["scale"], str)
            self.assertIsInstance(obj["errors"], list)
            for code in obj["errors"]:
                self.assertIsInstance(code, str)

    def assert_input_error(self, doc, code, line):
        self.assertEqual(doc["error"], {"code": code, "line": line})

    # --- 검증 결과 ---

    def test_ok(self):
        doc = self.run_json(HEADER + "SM_Car,1.0\nSM_Lamp,0.5\n", "ok")
        self.assertEqual(doc["summary"], {"total": 2, "valid": 2, "error": 0})
        self.assertEqual(doc["objects"][0],
                         {"line": 2, "name": "SM_Car", "scale": "1.0", "errors": []})

    def test_header_only(self):
        doc = self.run_json(HEADER, "ok")
        self.assertEqual(doc["summary"], {"total": 0, "valid": 0, "error": 0})
        self.assertEqual(doc["objects"], [])

    def test_invalid_name(self):
        doc = self.run_json(HEADER + "Car,1\n", "validation_error")
        self.assertEqual(doc["objects"][0]["errors"], ["INVALID_NAME"])

    def test_duplicate_name(self):
        doc = self.run_json(HEADER + "SM_A,1\nSM_B,1\nSM_A,2\n", "validation_error")
        self.assertEqual([o["errors"] for o in doc["objects"]],
                         [["DUPLICATE_NAME"], [], ["DUPLICATE_NAME"]])
        self.assertEqual(doc["summary"], {"total": 3, "valid": 1, "error": 2})

    def test_invalid_scale(self):
        doc = self.run_json(HEADER + "SM_A,0\nSM_B,-2\n", "validation_error")
        self.assertEqual([o["errors"] for o in doc["objects"]],
                         [["INVALID_SCALE"], ["INVALID_SCALE"]])

    def test_multiple_errors_counted_per_object(self):
        doc = self.run_json(HEADER + "Car,-1\nCar,1\nSM_Ok,1\n", "validation_error")
        self.assertEqual(doc["objects"][0]["errors"],
                         ["INVALID_NAME", "DUPLICATE_NAME", "INVALID_SCALE"])
        self.assertEqual(doc["objects"][1]["errors"], ["INVALID_NAME", "DUPLICATE_NAME"])
        self.assertEqual(doc["summary"], {"total": 3, "valid": 1, "error": 2})

    def test_blank_lines_keep_real_line_numbers(self):
        doc = self.run_json(HEADER + "\n\nSM_A,1\n\nSM_B,0\n", "validation_error")
        self.assertEqual([o["line"] for o in doc["objects"]], [4, 6])

    def test_crlf(self):
        doc = self.run_json("name,scale\r\nSM_A,1.5\r\nSM_B,2\r\n", "ok")
        self.assertEqual([o["scale"] for o in doc["objects"]], ["1.5", "2"])

    def test_bom(self):
        doc = self.run_json(b"\xef\xbb\xbf" + (HEADER + "SM_A,1\n").encode(), "ok")
        self.assertEqual(doc["summary"]["total"], 1)

    def test_korean_name(self):
        doc = self.run_json(HEADER + "SM_한글,1\n", "validation_error")
        self.assertEqual(doc["objects"][0]["name"], "SM_한글")
        self.assertEqual(doc["objects"][0]["errors"], ["INVALID_NAME"])

    def test_nan_and_infinity_are_strings(self):
        doc = self.run_json(HEADER + "SM_A,nan\nSM_B,inf\nSM_C,-inf\nSM_D,Infinity\n",
                            "validation_error")
        self.assertEqual([o["scale"] for o in doc["objects"]],
                         ["nan", "inf", "-inf", "Infinity"])
        for obj in doc["objects"]:
            self.assertEqual(obj["errors"], ["INVALID_SCALE"])

    def test_high_precision_scale_preserved(self):
        doc = self.run_json(HEADER + "SM_A,0.1234567890123456789\n", "ok")
        self.assertEqual(doc["objects"][0]["scale"], "0.1234567890123456789")

    def test_escape(self):
        doc = self.run_json(HEADER + "SM_a\\b\tc,1\n", "validation_error")
        self.assertEqual(doc["objects"][0]["name"], "SM_a\\b\tc")

    # --- 입력 오류 ---

    def test_empty_input(self):
        doc = self.run_json(b"", "input_error")
        self.assert_input_error(doc, "FILE_EMPTY", None)

    def test_wrong_header(self):
        doc = self.run_json("name,size\nA,1\n", "input_error")
        self.assert_input_error(doc, "INVALID_HEADER", 1)

    def test_column_count(self):
        doc = self.run_json(HEADER + "SM_A,1\n\nSM_B\n", "input_error")
        self.assert_input_error(doc, "INVALID_COLUMN_COUNT", 4)

    def test_quotes(self):
        doc = self.run_json(HEADER + "\"SM_A\",1\n", "input_error")
        self.assert_input_error(doc, "QUOTES_NOT_SUPPORTED", 2)

    def test_empty_name(self):
        doc = self.run_json(HEADER + ",1\n", "input_error")
        self.assert_input_error(doc, "EMPTY_NAME", 2)

    def test_scale_not_a_number(self):
        doc = self.run_json(HEADER + "SM_A,abc\n", "input_error")
        self.assert_input_error(doc, "SCALE_NOT_A_NUMBER", 2)

    def test_invalid_utf8_cp949(self):
        data = (HEADER + "SM_A,1\n").encode() + "SM_한글,1\n".encode("cp949")
        doc = self.run_json(data, "input_error")
        self.assert_input_error(doc, "INVALID_UTF8", 3)

    def test_invalid_utf8_surrogate_and_overlong(self):
        for bad in (b"\xed\xa0\x80", b"\xc0\x80", b"\xf4\x90\x80\x80", b"\xe2\x82"):
            doc = self.run_json(HEADER.encode() + b"SM_" + bad + b",1\n", "input_error")
            self.assert_input_error(doc, "INVALID_UTF8", 2)

    def test_utf8_boundary_table(self):
        # (바이트, 올바른 UTF-8인가). 무효한 경우 이름 줄(2번째 줄)이 오류 줄이다.
        valid = [b"\xf0\x9f\x98\x80", b"\xe0\xa0\x80", b"\xed\x9f\xbf",
                 b"\xf4\x8f\xbf\xbf", b"\xc2\x80", b"\xdf\xbf"]
        invalid = [b"\xc1\xbf", b"\xc0\xaf", b"\xf0\x80\x80\x80", b"\xe0\x9f\xbf",
                   b"\xf5\x80\x80\x80", b"\xff", b"\x80", b"\xe2\n\x82"]
        for seq in valid:
            doc = self.run_json(HEADER.encode() + b"SM_" + seq + b",1\n", "validation_error")
            self.assertEqual(doc["objects"][0]["name"], "SM_" + seq.decode("utf-8"), seq)
        for seq in invalid:
            doc = self.run_json(HEADER.encode() + b"SM_" + seq + b",1\n", "input_error")
            self.assert_input_error(doc, "INVALID_UTF8", 2)
        # 시퀀스가 줄바꿈 때문에 끊기면 그 줄 번호를 보고한다.
        doc = self.run_json(HEADER.encode() + b"SM_A,1\nSM_\xe2\x82\n,1\n", "input_error")
        self.assert_input_error(doc, "INVALID_UTF8", 3)

    def test_read_buffer_boundary_sizes(self):
        # 총 길이 4095/4096/4097 바이트 (엔진의 읽기 버퍼는 4096바이트)
        for size in (4095, 4096, 4097):
            name = "SM_" + "A" * (size - 17)
            csv = HEADER + name + ",1\n"
            self.assertEqual(len(csv), size)
            doc = self.run_json(csv, "ok")
            self.assertEqual(doc["objects"], [{"line": 2, "name": name, "scale": "1", "errors": []}])

    def test_korean_char_across_read_buffer_boundary(self):
        for start in (4093, 4094, 4095, 4096):
            name = "SM_" + "A" * (start - 14) + "한"
            doc = self.run_json(HEADER + name + ",1\n", "validation_error")
            self.assertEqual(doc["objects"][0]["name"], name)
            self.assertEqual(doc["objects"][0]["errors"], ["INVALID_NAME"])

    def test_many_rows(self):
        rows = "".join("SM_%d,%s\n" % (i, "0" if i % 5 == 0 else "1") for i in range(10000))
        doc = self.run_json(HEADER + rows, "validation_error")
        self.assertEqual(doc["summary"], {"total": 10000, "valid": 8000, "error": 2000})
        self.assertEqual(doc["objects"][-1]["line"], 10001)

    def test_control_characters_in_name(self):
        # 큰따옴표(")는 CSV 단계에서 QUOTES_NOT_SUPPORTED로 거절되어 이름에 넣을 수 없다.
        # 0x1A(Ctrl+Z)는 텍스트 모드 stdin이면 입력이 거기서 끝나므로 바이너리 모드 확인용이다.
        names = ["SM_A\x00B", "SM_\x01", "SM_\x1f", "SM_\x7f", "SM_\x1a"]
        csv = (HEADER + "".join(n + ",1\n" for n in names) + "SM_After,1\n").encode("utf-8")
        result = self.run_exe(["--json", "-"], csv)
        self.assertEqual(result.stderr, b"")
        self.assertEqual(result.returncode, 1)
        for escaped in (b"SM_A\\u0000B", b"SM_\\u0001", b"SM_\\u001f", b"SM_\\u001a"):
            self.assertIn(escaped, result.stdout)
        self.assertIn(b"SM_\x7f\"", result.stdout)  # 0x7F는 이스케이프 없이 그대로
        doc = strict_loads(result.stdout.decode("utf-8"))
        self.check_schema(doc)
        self.assertEqual([o["name"] for o in doc["objects"]], names + ["SM_After"])
        self.assertEqual(doc["objects"][-1]["errors"], [])  # 0x1A 뒤의 행도 처리됨

    def test_duplicate_name_variants(self):
        doc = self.run_json(HEADER + "SM_A,1\nSM_B,1\nSM_A,1\nSM_A,1\nSM_a,1\n  SM_B \t,1\n",
                            "validation_error")
        self.assertEqual([(o["line"], o["name"], o["errors"]) for o in doc["objects"]], [
            (2, "SM_A", ["DUPLICATE_NAME"]),
            (3, "SM_B", ["DUPLICATE_NAME"]),
            (4, "SM_A", ["DUPLICATE_NAME"]),
            (5, "SM_A", ["DUPLICATE_NAME"]),
            (6, "SM_a", []),
            (7, "SM_B", ["DUPLICATE_NAME"]),
        ])
        self.assertEqual(doc["summary"], {"total": 6, "valid": 1, "error": 5})

    # --- 인자와 기존 CLI ---

    def test_bad_arguments(self):
        for args in (["--json"], ["--json", "file.csv"], ["--json", "-", "extra"]):
            result = self.run_exe(args, b"")
            self.assertEqual(result.returncode, 2, args)
            self.assertEqual(result.stdout, b"", args)
            # stderr는 텍스트 모드라 줄 끝이 \r\n일 수 있으므로 strip으로 비교한다.
            self.assertEqual(result.stderr.strip(), b"Usage: scene-validator --json -", args)

    def test_legacy_no_argument(self):
        result = self.run_exe([])
        self.assertEqual(result.returncode, 1)
        self.assertIn(b"Scene Validator v" + read_engine_version().encode(), result.stdout)

    def test_legacy_self_test(self):
        result = self.run_exe(["--self-test"])
        self.assertEqual(result.returncode, 0)
        # 모든 그룹의 Failed가 0이고, Passed 수가 그룹 순서대로 맞아야 한다.
        # JSON 그룹(마지막) 테스트 수가 바뀌면 EXPECTED_PASSED의 마지막 값을 갱신한다.
        self.assertEqual([int(n) for n in re.findall(rb"^Failed: (\d+)\r?$", result.stdout, re.M)],
                         [0, 0, 0, 0])
        self.assertEqual([int(n) for n in re.findall(rb"^Passed: (\d+)\r?$", result.stdout, re.M)],
                         EXPECTED_PASSED)

    def test_legacy_usage_unchanged(self):
        result = self.run_exe(["--unknown"])
        self.assertEqual(result.returncode, 2)
        # 사용법에 --json - 안내가 포함되고, 이 경로의 stderr는 비어 있다.
        self.assertIn(b"Usage: scene-validator [--self-test | --json - | <file.csv>]", result.stdout)
        self.assertIn(b"  --json -       read CSV from stdin and write the result as JSON to stdout",
                      result.stdout)
        self.assertEqual(result.stderr, b"")

    def test_engine_version_matches_version_hpp(self):
        doc = self.run_json(HEADER + "SM_Car,1.0\n", "ok")
        self.assertEqual(doc["engine_version"], read_engine_version())
        self.assertEqual(doc["schema_version"], 1)


if __name__ == "__main__":
    unittest.main()
