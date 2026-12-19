"""Tests for gui.engine_client / gui.models (standard unittest only).

Run from the repository root:
    .venv\\Scripts\\python.exe -m unittest discover -s gui\\tests -t . -v
All input files live in temporary folders outside the repository.
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from gui.engine_client import ENGINE_ENV_VAR, EngineClient, find_engine_path
from gui.models import (
    EngineError,
    EngineExecutionError,
    EngineNotFoundError,
    EngineTimeoutError,
    InputFileError,
    InvalidJsonError,
    InvalidResponseError,
    ResponseInconsistentError,
    UnsupportedSchemaVersionError,
    ValidationResult,
    parse_engine_output,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
ENGINE = REPO_ROOT / "build" / "scene-validator.exe"
HEADER = "name,scale\n"


def make_doc(status="validation_error", **overrides):
    """A consistent engine JSON document (dict) for mock tests."""
    doc = {
        "schema_version": 1,
        "engine_version": "0.6",
        "status": status,
        "summary": {"total": 2, "valid": 1, "error": 1},
        "objects": [
            {"line": 2, "name": "SM_A", "scale": "1.0", "errors": []},
            {"line": 3, "name": "SM_Tree", "scale": "0.0", "errors": ["INVALID_SCALE"]},
        ],
    }
    doc.update(overrides)
    return doc


def encode(doc):
    return json.dumps(doc).encode("utf-8")


def code_for(status):
    return {"ok": 0, "validation_error": 1, "input_error": 2}[status]


class IntegrationTest(unittest.TestCase):
    """Calls the real build\\scene-validator.exe."""

    @classmethod
    def setUpClass(cls):
        if not ENGINE.is_file():
            raise RuntimeError(
                "engine not built: %s. Run scripts\\check-build.cmd first." % ENGINE
            )

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.client = EngineClient(ENGINE)

    def write(self, data, *parts):
        path = self.tmp.joinpath(*(parts or ("scene.csv",)))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data.encode("utf-8") if isinstance(data, str) else data)
        return path

    def test_ok(self):
        r = self.client.validate_file(self.write(HEADER + "SM_A,1.0\nSM_B,2.5\n"))
        self.assertIsInstance(r, ValidationResult)
        self.assertEqual((r.status, r.exit_code), ("ok", 0))
        self.assertEqual((r.summary.total, r.summary.valid, r.summary.error), (2, 2, 0))
        self.assertTrue(all(o.is_valid for o in r.objects))
        self.assertIsNone(r.input_error)

    def test_validation_errors_returned_as_codes(self):
        csv = HEADER + "SM_A,1.0\nbad name,1.0\nSM_A,2.0\nSM_Z,0.0\nsm dup,-1\nsm dup,1\n"
        r = self.client.validate_file(self.write(csv))
        self.assertEqual((r.status, r.exit_code), ("validation_error", 1))
        by_line = {o.line: o for o in r.objects}
        self.assertEqual(by_line[3].errors, ("INVALID_NAME",))
        self.assertEqual(by_line[2].errors, ("DUPLICATE_NAME",))
        self.assertEqual(by_line[4].errors, ("DUPLICATE_NAME",))
        self.assertEqual(by_line[5].errors, ("INVALID_SCALE",))
        # compound errors: the engine reports them in the order name, duplicate, scale
        self.assertEqual(by_line[6].errors, ("INVALID_NAME", "DUPLICATE_NAME", "INVALID_SCALE"))
        self.assertEqual(by_line[7].errors, ("INVALID_NAME", "DUPLICATE_NAME"))
        self.assertEqual(r.summary.total, len(r.objects))

    def test_input_errors_do_not_raise(self):
        cases = {
            "wrong header": ("x,y\nSM_A,1\n", "INVALID_HEADER"),
            "column count": (HEADER + "SM_A,1,2\n", "INVALID_COLUMN_COUNT"),
            "empty file": ("", "FILE_EMPTY"),
        }
        for label, (data, code) in cases.items():
            with self.subTest(label):
                r = self.client.validate_file(self.write(data))
                self.assertEqual((r.status, r.exit_code), ("input_error", 2))
                self.assertEqual(r.input_error.code, code)
                self.assertIsNone(r.summary)
                self.assertEqual(r.objects, ())

    def test_invalid_utf8_cp949(self):
        data = (HEADER + "SM_A,1\n").encode("ascii") + "한글".encode("cp949") + b",1\n"
        r = self.client.validate_file(self.write(data))
        self.assertEqual(r.status, "input_error")
        self.assertEqual(r.input_error.code, "INVALID_UTF8")
        self.assertEqual(r.input_error.line, 3)

    def test_korean_and_space_paths(self):
        for parts in (("장면 데이터", "씬 파일.csv"), ("with space", "my scene.csv")):
            with self.subTest(parts):
                path = self.write(HEADER + "SM_A,1.0\n", *parts)
                self.assertEqual(self.client.validate_file(path).status, "ok")
                self.assertEqual(self.client.validate_file(str(path)).status, "ok")

    def test_bom_crlf_and_korean_name(self):
        data = b"\xef\xbb\xbf" + (HEADER + "SM_A,1.0\nSM_B,2.0\n").replace("\n", "\r\n").encode()
        r = self.client.validate_file(self.write(data))
        self.assertEqual(r.status, "ok")
        self.assertEqual(r.summary.total, 2)
        # Korean name: whatever the engine decides, the name must round-trip intact.
        r = self.client.validate_file(self.write(HEADER + "나무,1.0\n"))
        self.assertEqual(r.objects[0].name, "나무")

    def test_large_file(self):
        rows = "".join("SM_%d,1.5\n" % i for i in range(10000))
        r = self.client.validate_file(self.write(HEADER + rows))
        self.assertEqual((r.status, r.summary.total), ("ok", 10000))
        self.assertEqual(r.objects[-1].line, 10001)

    def test_original_file_preserved(self):
        path = self.write(HEADER + "SM_A,1.0\nbad name,0\n")

        def snapshot():
            st = path.stat()
            return (
                hashlib.sha256(path.read_bytes()).hexdigest(),
                st.st_mtime_ns,
                st.st_size,
                sorted(p.name for p in path.parent.iterdir()),
            )

        before = snapshot()
        self.client.validate_file(path)
        self.assertEqual(before, snapshot())

    def test_file_and_bytes_give_same_result(self):
        data = (HEADER + "SM_A,1.0\nbad name,0\n").encode()
        self.assertEqual(
            self.client.validate_file(self.write(data)), self.client.validate_bytes(data)
        )

    def test_input_file_errors(self):
        with self.assertRaises(InputFileError) as cm:
            self.client.validate_file(self.tmp / "missing.csv")
        self.assertIsInstance(cm.exception.__cause__, OSError)
        with self.assertRaises(InputFileError):
            self.client.validate_file(self.tmp)  # a directory

    def test_validate_file_boundaries(self):
        with self.assertRaises(InputFileError) as cm:
            self.client.validate_file("")
        self.assertIn("empty path", str(cm.exception))
        with self.assertRaises(InputFileError) as cm:
            self.client.validate_file("bad\0name.csv")
        self.assertIsInstance(cm.exception.__cause__, ValueError)
        for bad in (None, 123):  # caller misuse stays a TypeError
            with self.subTest(bad):
                with self.assertRaises(TypeError):
                    self.client.validate_file(bad)

    def test_validate_bytes_rejects_str_quickly(self):
        start = time.monotonic()
        with self.assertRaises(TypeError) as cm:
            self.client.validate_bytes("abc")
        self.assertLess(time.monotonic() - start, 1)
        self.assertIn("str", str(cm.exception))
        # bytes-like objects are accepted
        for data in (bytearray(b"name,scale\nSM_A,1\n"), memoryview(b"name,scale\nSM_A,1\n")):
            with self.subTest(type(data).__name__):
                self.assertEqual(self.client.validate_bytes(data).status, "ok")

    def test_bad_exit_code_with_no_json(self):
        # direct engine misuse is not reachable via EngineClient; check the parse path instead
        with self.assertRaises(InvalidJsonError) as cm:
            parse_engine_output(b"", 2, "usage: ...")
        self.assertIn("usage", str(cm.exception))

    def test_real_timeout_with_fake_engine(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            fake = Path(d) / "slow engine.cmd"
            # A pure cmd busy loop: no grandchild process, so killing cmd.exe on timeout
            # leaves nothing behind (a child such as ping would keep the pipes open and
            # make subprocess.run block until that child exits).
            fake.write_text("@echo off\r\n:loop\r\ngoto loop\r\n", encoding="ascii")
            client = EngineClient(fake, timeout_seconds=0.5)
            start = time.monotonic()
            with self.assertRaises(EngineTimeoutError) as cm:
                client.validate_bytes(HEADER.encode())
            self.assertLess(time.monotonic() - start, 5)
            self.assertEqual(cm.exception.timeout_seconds, 0.5)


class EnginePathTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def touch(self, *parts):
        p = self.tmp.joinpath(*parts)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"")
        return p

    def test_explicit_wins_over_env(self):
        a, b = self.touch("a.exe"), self.touch("b.exe")
        with mock.patch.dict(os.environ, {ENGINE_ENV_VAR: str(b)}):
            self.assertEqual(find_engine_path(a), a)
            self.assertEqual(find_engine_path(), b)

    def test_explicit_missing_does_not_fall_back(self):
        env = self.touch("env.exe")
        with mock.patch.dict(os.environ, {ENGINE_ENV_VAR: str(env)}):
            with self.assertRaises(EngineNotFoundError) as cm:
                find_engine_path(self.tmp / "nope.exe")
        self.assertEqual(cm.exception.searched, (str(self.tmp / "nope.exe"),))

    def test_env_missing_does_not_fall_back(self):
        with mock.patch.dict(os.environ, {ENGINE_ENV_VAR: str(self.tmp / "nope.exe")}):
            with self.assertRaises(EngineNotFoundError):
                find_engine_path()

    def test_frozen_meipass(self):
        exe = self.touch("bundle", "engine", "scene-validator.exe")
        with mock.patch.dict(os.environ), mock.patch.object(sys, "frozen", True, create=True), \
                mock.patch.object(sys, "_MEIPASS", str(self.tmp / "bundle"), create=True):
            os.environ.pop(ENGINE_ENV_VAR, None)
            self.assertEqual(find_engine_path(), exe)

    def test_frozen_ignores_env_var(self):
        bundled = self.touch("bundle", "engine", "scene-validator.exe")
        other = self.touch("other.exe")
        with mock.patch.dict(os.environ, {ENGINE_ENV_VAR: str(other)}), \
                mock.patch.object(sys, "frozen", True, create=True), \
                mock.patch.object(sys, "_MEIPASS", str(self.tmp / "bundle"), create=True):
            self.assertEqual(find_engine_path(), bundled)

    def test_frozen_ignores_missing_env_path_too(self):
        bundled = self.touch("bundle", "engine", "scene-validator.exe")
        with mock.patch.dict(os.environ, {ENGINE_ENV_VAR: str(self.tmp / "nope.exe")}), \
                mock.patch.object(sys, "frozen", True, create=True), \
                mock.patch.object(sys, "_MEIPASS", str(self.tmp / "bundle"), create=True):
            self.assertEqual(find_engine_path(), bundled)

    def test_frozen_explicit_path_still_wins(self):
        explicit = self.touch("explicit.exe")
        with mock.patch.object(sys, "frozen", True, create=True):
            self.assertEqual(find_engine_path(explicit), explicit)

    def test_not_frozen_env_var_still_used(self):
        env = self.touch("env.exe")
        with mock.patch.dict(os.environ, {ENGINE_ENV_VAR: str(env)}):
            self.assertFalse(getattr(sys, "frozen", False))
            self.assertEqual(find_engine_path(), env)

    def test_frozen_next_to_executable(self):
        exe = self.touch("app", "engine", "scene-validator.exe")
        with mock.patch.dict(os.environ), mock.patch.object(sys, "frozen", True, create=True), \
                mock.patch.object(sys, "executable", str(self.tmp / "app" / "app.exe")):
            os.environ.pop(ENGINE_ENV_VAR, None)
            self.assertEqual(find_engine_path().resolve(), exe.resolve())

    def test_default_finds_repo_build_engine(self):
        if not ENGINE.is_file():
            self.fail("engine not built: %s. Run scripts\\check-build.cmd first." % ENGINE)
        with mock.patch.dict(os.environ):
            os.environ.pop(ENGINE_ENV_VAR, None)
            self.assertEqual(find_engine_path().resolve(), ENGINE.resolve())

    def test_empty_env_var_uses_default(self):
        if not ENGINE.is_file():
            self.fail("engine not built: %s. Run scripts\\check-build.cmd first." % ENGINE)
        with mock.patch.dict(os.environ, {ENGINE_ENV_VAR: ""}):
            self.assertEqual(find_engine_path().resolve(), ENGINE.resolve())

    def test_directory_is_not_an_engine(self):
        with self.assertRaises(EngineNotFoundError):
            find_engine_path(self.tmp)
        with self.assertRaises(EngineNotFoundError):
            EngineClient(self.tmp).validate_bytes(b"")
        with mock.patch.dict(os.environ, {ENGINE_ENV_VAR: str(self.tmp)}):
            with self.assertRaises(EngineNotFoundError):
                find_engine_path()

    def test_not_found_lists_candidates(self):
        with mock.patch.dict(os.environ), mock.patch.object(Path, "is_file", return_value=False):
            os.environ.pop(ENGINE_ENV_VAR, None)
            with self.assertRaises(EngineNotFoundError) as cm:
                find_engine_path()
        self.assertTrue(cm.exception.searched)
        self.assertIn(str(cm.exception.searched[0]), str(cm.exception))


class SubprocessMockTest(unittest.TestCase):
    """EngineClient with subprocess.run mocked."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.engine = Path(self.tmp.name) / "scene-validator.exe"
        self.engine.write_bytes(b"")
        self.client = EngineClient(self.engine, timeout_seconds=7.5)

    def completed(self, doc=None, code=1, stdout=None, stderr=b""):
        if stdout is None:
            stdout = encode(doc if doc is not None else make_doc())
        return subprocess.CompletedProcess([], code, stdout=stdout, stderr=stderr)

    def run_with(self, **kw):
        with mock.patch("gui.engine_client.subprocess.run", return_value=self.completed(**kw)) as m:
            result = self.client.validate_bytes(b"data")
        return result, m

    def test_call_arguments(self):
        csv = Path(self.tmp.name) / "in.csv"
        raw = b"\xef\xbb\xbfname,scale\r\nSM_A,1\r\n\xff"
        csv.write_bytes(raw)
        with mock.patch("gui.engine_client.subprocess.run", return_value=self.completed()) as m:
            self.client.validate_file(csv)
        args, kwargs = m.call_args
        self.assertEqual(args[0], [str(self.engine), "--json", "-"])
        self.assertIsInstance(args[0], list)
        self.assertIs(kwargs["shell"], False)
        self.assertEqual(kwargs["input"], raw)
        self.assertEqual(kwargs["timeout"], 7.5)
        self.assertTrue(kwargs["capture_output"])
        self.assertNotIn("text", kwargs)
        self.assertNotIn("check", kwargs)
        self.assertEqual(kwargs["creationflags"], getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if sys.platform == "win32":
            self.assertEqual(kwargs["creationflags"], 0x08000000)

    def test_exit_codes_1_and_2_are_not_exceptions(self):
        r, _ = self.run_with(code=1)
        self.assertEqual(r.status, "validation_error")
        err = {"schema_version": 1, "engine_version": "0.6", "status": "input_error",
               "error": {"code": "FILE_EMPTY", "line": None}}
        r, _ = self.run_with(doc=err, code=2)
        self.assertEqual((r.status, r.input_error.code, r.input_error.line), ("input_error", "FILE_EMPTY", None))

    def test_process_errors(self):
        cases = [
            (subprocess.TimeoutExpired("x", 7.5), EngineTimeoutError),
            (FileNotFoundError(2, "nf"), EngineNotFoundError),
            (PermissionError(13, "denied"), EngineExecutionError),
            (OSError(193, "not a valid Win32 application"), EngineExecutionError),
        ]
        for exc, expected in cases:
            with self.subTest(type(exc).__name__):
                with mock.patch("gui.engine_client.subprocess.run", side_effect=exc):
                    with self.assertRaises(expected) as cm:
                        self.client.validate_bytes(b"")
                self.assertIsInstance(cm.exception, EngineError)

    def test_permission_error_file_read_vs_engine_start(self):
        csv = Path(self.tmp.name) / "in.csv"
        csv.write_bytes(b"name,scale\n")
        # reading the CSV is denied -> InputFileError, and the engine is never started
        with mock.patch("gui.engine_client.open", side_effect=PermissionError(13, "denied"), create=True), \
                mock.patch("gui.engine_client.subprocess.run") as m:
            with self.assertRaises(InputFileError) as cm:
                self.client.validate_file(csv)
        self.assertIsInstance(cm.exception.__cause__, PermissionError)
        m.assert_not_called()
        # starting the engine is denied -> EngineExecutionError (not "not found", not InputFileError)
        with mock.patch("gui.engine_client.subprocess.run", side_effect=PermissionError(13, "denied")):
            with self.assertRaises(EngineExecutionError) as cm:
                self.client.validate_file(csv)
        self.assertNotIsInstance(cm.exception, (EngineNotFoundError, InputFileError))

    def test_timeout_seconds_validation(self):
        for bad in (0, -1, -0.5, float("nan"), float("inf"), None, "5", True):
            with self.subTest(bad):
                with self.assertRaises(ValueError):
                    EngineClient(self.engine, timeout_seconds=bad)
        for good in (0.5, 1, 30.0):
            with self.subTest(good):
                self.assertEqual(EngineClient(self.engine, timeout_seconds=good).timeout_seconds, good)

    def test_unexpected_exit_codes(self):
        for code in (3, 0xC0000005, -1):
            with self.subTest(code):
                with mock.patch(
                    "gui.engine_client.subprocess.run",
                    return_value=self.completed(code=code, stdout=b"", stderr="오류 \xff".encode("utf-8", "ignore") + b"\xff"),
                ):
                    with self.assertRaises(EngineExecutionError) as cm:
                        self.client.validate_bytes(b"")
                self.assertEqual(cm.exception.returncode, code)
                self.assertIsInstance(cm.exception.stderr, str)

    def test_exit_2_with_empty_stdout(self):
        with mock.patch(
            "gui.engine_client.subprocess.run",
            return_value=self.completed(code=2, stdout=b"", stderr=b"usage: scene-validator"),
        ):
            with self.assertRaises(InvalidJsonError) as cm:
                self.client.validate_bytes(b"")
        self.assertIn("usage: scene-validator", str(cm.exception))
        self.assertIn("2", str(cm.exception))

    def test_missing_engine_checked_at_call_time(self):
        client = EngineClient(Path(self.tmp.name) / "gone.exe")
        with mock.patch("gui.engine_client.subprocess.run") as m:
            with self.assertRaises(EngineNotFoundError):
                client.validate_bytes(b"")
        m.assert_not_called()


class ParseTest(unittest.TestCase):
    def parse(self, doc, code=None):
        if code is None:
            code = code_for(doc["status"])
        return parse_engine_output(doc if isinstance(doc, bytes) else encode(doc), code)

    def test_valid_document(self):
        r = self.parse(make_doc())
        self.assertEqual(r.objects[1].errors, ("INVALID_SCALE",))
        self.assertFalse(r.objects[1].is_valid)
        self.assertTrue(r.objects[0].is_valid)

    def test_ok_empty_objects(self):
        r = self.parse(make_doc("ok", summary={"total": 0, "valid": 0, "error": 0}, objects=[]))
        self.assertEqual(r.objects, ())

    def test_unknown_error_code_preserved_and_extra_keys_ignored(self):
        doc = make_doc(extra="x")
        doc["objects"][1]["errors"] = ["SOMETHING_NEW"]
        doc["objects"][1]["extra"] = 1
        r = self.parse(doc)
        self.assertEqual(r.objects[1].errors, ("SOMETHING_NEW",))

    def test_invalid_json(self):
        bad = [
            b"", b"   \n", b"{not json", b"\xff\xfe{}", b"[]x",
            b'{"schema_version": NaN}', b'{"schema_version": Infinity}', b'{"a": -Infinity}',
            b'{"a": 1, "a": 2}',
        ]
        for data in bad:
            with self.subTest(data):
                with self.assertRaises(InvalidJsonError):
                    self.parse(data, 1)

    def test_non_object_root_is_invalid_response(self):
        with self.assertRaises(InvalidResponseError) as cm:
            self.parse(b"[1]", 1)
        self.assertNotIsInstance(cm.exception, InvalidJsonError)

    def test_schema_version(self):
        for value in (2, 0):
            with self.subTest(value):
                with self.assertRaises(UnsupportedSchemaVersionError):
                    self.parse(make_doc(schema_version=value))
        for value in ("1", True, 1.0, None):  # wrong type -> base class only
            with self.subTest(value):
                with self.assertRaises(InvalidResponseError) as cm:
                    self.parse(make_doc(schema_version=value))
                self.assertNotIsInstance(cm.exception, UnsupportedSchemaVersionError)

    def test_status_exit_code_mismatch(self):
        for status, code in (("ok", 1), ("validation_error", 0), ("validation_error", 2), ("ok", 2)):
            with self.subTest((status, code)):
                with self.assertRaises(ResponseInconsistentError):
                    self.parse(make_doc(status), code)

    def test_unknown_status(self):
        with self.assertRaises(InvalidResponseError):
            self.parse(make_doc("weird"), 1)

    def test_summary_mismatch(self):
        cases = [
            {"total": 3, "valid": 1, "error": 1},
            {"total": 2, "valid": 2, "error": 1},
            {"total": 2, "valid": 1, "error": 0},
            {"total": 2, "valid": 0, "error": 2},
        ]
        for summary in cases:
            with self.subTest(summary):
                with self.assertRaises(ResponseInconsistentError):
                    self.parse(make_doc(summary=summary))

    def test_status_vs_summary_error_count(self):
        ok_doc = make_doc("ok")  # has 1 error object but says ok
        with self.assertRaises(ResponseInconsistentError):
            self.parse(ok_doc)
        clean = make_doc("validation_error", summary={"total": 1, "valid": 1, "error": 0},
                         objects=[{"line": 2, "name": "A", "scale": "1", "errors": []}])
        with self.assertRaises(ResponseInconsistentError):
            self.parse(clean)

    def test_missing_fields(self):
        for key in ("schema_version", "engine_version", "status", "summary", "objects"):
            with self.subTest(key):
                doc = make_doc()
                del doc[key]
                with self.assertRaises(InvalidResponseError):
                    self.parse(doc, 1)
        for key in ("line", "name", "scale", "errors"):
            with self.subTest("object." + key):
                doc = make_doc()
                del doc["objects"][0][key]
                with self.assertRaises(InvalidResponseError):
                    self.parse(doc)
        for key in ("total", "valid", "error"):
            with self.subTest("summary." + key):
                doc = make_doc()
                del doc["summary"][key]
                with self.assertRaises(InvalidResponseError):
                    self.parse(doc)

    def test_wrong_types(self):
        def with_object(**kw):
            doc = make_doc()
            doc["objects"][1].update(kw)
            return doc

        cases = {
            "line str": with_object(line="3"),
            "line bool": with_object(line=True),
            "line zero": with_object(line=0),
            "line float": with_object(line=3.0),
            "name num": with_object(name=5),
            "errors str": with_object(errors="INVALID_SCALE"),
            "errors mixed": with_object(errors=["A", 1]),
            "scale num": with_object(scale=0.0),
            "summary bool": make_doc(summary={"total": True, "valid": 1, "error": 1}),
            "summary negative": make_doc(summary={"total": 2, "valid": 3, "error": -1}),
            "summary float": make_doc(summary={"total": 2.0, "valid": 1, "error": 1}),
            "objects not list": make_doc(objects={}),
            "summary not dict": make_doc(summary=[]),
            "engine_version num": make_doc(engine_version=0.6),
        }
        for label, doc in cases.items():
            with self.subTest(label):
                with self.assertRaises(InvalidResponseError):
                    self.parse(doc)

    def test_input_error_shape(self):
        base = {"schema_version": 1, "engine_version": "0.6", "status": "input_error"}
        ok = dict(base, error={"code": "INVALID_UTF8", "line": 4})
        self.assertEqual(self.parse(ok).input_error.line, 4)
        for err in (None, {}, {"code": 1, "line": 1}, {"code": "X"}, {"code": "X", "line": "1"},
                    {"code": "X", "line": True}):
            with self.subTest(err):
                with self.assertRaises(InvalidResponseError):
                    self.parse(dict(base, error=err))
        with self.assertRaises(InvalidResponseError):
            self.parse(base)

    def test_input_error_field_limits(self):
        base = {"schema_version": 1, "engine_version": "0.6", "status": "input_error"}
        for err in ({"code": "", "line": 1}, {"code": "X", "line": 0}, {"code": "X", "line": -3},
                    {"code": "X", "line": 1.0}):
            with self.subTest(err):
                with self.assertRaises(InvalidResponseError):
                    self.parse(dict(base, error=err))
        self.assertEqual(self.parse(dict(base, error={"code": "X", "line": 1})).input_error.line, 1)

    def test_input_error_with_summary_or_objects_is_inconsistent(self):
        base = {"schema_version": 1, "engine_version": "0.6", "status": "input_error",
                "error": {"code": "X", "line": None}}
        extras = {"summary": {"total": 0, "valid": 0, "error": 0}, "objects": []}
        for key, value in extras.items():
            with self.subTest(key):
                with self.assertRaises(ResponseInconsistentError):
                    self.parse(dict(base, **{key: value}))

    def test_error_key_ignored_for_ok_and_validation_error(self):
        for status in ("ok", "validation_error"):
            with self.subTest(status):
                doc = make_doc(status, error={"code": "X", "line": 1})
                if status == "ok":
                    doc.update(summary={"total": 0, "valid": 0, "error": 0}, objects=[])
                r = self.parse(doc)
                self.assertEqual(r.status, status)
                self.assertIsNone(r.input_error)

    def test_deeply_nested_json(self):
        for data in (b"[" * 100000 + b"]" * 100000, b'{"a":' * 100000 + b"1" + b"}" * 100000):
            with self.subTest(data[:6]):
                with self.assertRaises(InvalidJsonError):
                    self.parse(data, 1)
        # deep (but parseable) value inside a field: must be a clean InvalidResponseError
        deep = "[" * 900 + "]" * 900
        raw = ('{"schema_version":1,"engine_version":"0.6","status":"validation_error",'
               '"summary":{"total":0,"valid":0,"error":0},"objects":[{"line":1,"name":%s,'
               '"scale":"1","errors":[]}]}' % deep).encode()
        with self.assertRaises(InvalidResponseError):
            self.parse(raw, 1)


if __name__ == "__main__":
    unittest.main()
