"""Tests for gui.messages_ko (Korean texts only; no validation logic exists there)."""
import re
import unittest

from gui.messages_ko import (
    INPUT_ERROR_MESSAGES, VALIDATION_MESSAGES, engine_error_message, input_error_message,
    validation_message,
)
from gui.models import (
    EngineError, EngineExecutionError, EngineNotFoundError, EngineTimeoutError, InputFileError,
    InvalidJsonError, InvalidResponseError, ResponseInconsistentError, UnsupportedSchemaVersionError,
)

VALIDATION_CODES = ["INVALID_NAME", "DUPLICATE_NAME", "INVALID_SCALE"]
INPUT_CODES = ["FILE_EMPTY", "INVALID_HEADER", "INVALID_COLUMN_COUNT", "QUOTES_NOT_SUPPORTED",
               "EMPTY_NAME", "SCALE_NOT_A_NUMBER", "READ_FAILED", "INVALID_UTF8"]
HANGUL = re.compile("[가-힣]")


def assert_korean(case, message):
    for text in (message.title, message.cause, message.fix):
        case.assertTrue(text.strip())
        case.assertRegex(text, HANGUL)


class MessagesTest(unittest.TestCase):
    def test_every_engine_code_has_korean_text(self):
        for code in VALIDATION_CODES:
            assert_korean(self, validation_message(code))
        for code in INPUT_CODES:
            assert_korean(self, input_error_message(code, None))
        self.assertEqual(set(VALIDATION_CODES), set(VALIDATION_MESSAGES))
        self.assertEqual(set(INPUT_CODES), set(INPUT_ERROR_MESSAGES))

    def test_unknown_codes_are_safe(self):
        for message in (validation_message("NEW_CODE"), input_error_message("NEW_CODE", 3)):
            assert_korean(self, message)
            self.assertIn("NEW_CODE", message.title)

    def test_line_number_is_inserted(self):
        self.assertIn("7번째 줄", input_error_message("EMPTY_NAME", 7).cause)
        self.assertNotIn("번째 줄", input_error_message("EMPTY_NAME", None).cause)

    def test_utf8_message_explains_how_to_save(self):
        message = input_error_message("INVALID_UTF8", None)
        text = message.cause + message.fix
        self.assertIn("UTF-8", text)
        self.assertIn("CSV UTF-8(쉼표로 분리)", text)
        self.assertIn("메모장", text)

    def test_every_exception_class_hides_english_message(self):
        classes = [EngineError, EngineNotFoundError, InputFileError, EngineExecutionError,
                   EngineTimeoutError, InvalidResponseError, InvalidJsonError,
                   UnsupportedSchemaVersionError, ResponseInconsistentError]
        for cls in classes:
            secret = "Traceback secret C:\\Users\\x\\engine.exe failed"
            message = engine_error_message(cls(secret))
            assert_korean(self, message)
            joined = message.title + message.cause + message.fix
            self.assertNotIn("secret", joined)
            self.assertNotIn("Traceback", joined)

    def test_missing_engine_text_is_for_end_users_not_developers(self):
        message = engine_error_message(EngineNotFoundError("engine not found. searched: C:\\x"))
        text = message.title + message.cause + message.fix
        # "SceneValidator.exe" (the app the user starts) is allowed; the engine file name is not.
        for developer_word in ("check-build", "scripts", "scene-validator", "빌드", "build"):
            self.assertNotIn(developer_word, text)
        self.assertIn("검사 프로그램 파일을 찾을 수 없습니다", message.cause)
        self.assertIn("ZIP 파일을 다시 압축 해제한 뒤 SceneValidator.exe를 실행해 주세요", message.fix)

    def test_non_engine_exception_is_safe(self):
        message = engine_error_message(KeyError("boom"))
        assert_korean(self, message)
        self.assertNotIn("boom", message.cause + message.fix + message.title)


if __name__ == "__main__":
    unittest.main()


class ConcreteGuideTest(unittest.TestCase):
    """describe_errors only picks wording for what the engine reported; it never judges validity."""

    @staticmethod
    def one(name, scale, *codes, line=3, duplicates=None):
        from gui.messages_ko import describe_errors
        from gui.models import ObjectResult
        return describe_errors(ObjectResult(line, name, scale, tuple(codes)), duplicates)

    def test_object_without_engine_errors_gets_no_guide(self):
        self.assertEqual(self.one("SM_A", "0"), ())  # even a "bad looking" value: the engine said nothing
        self.assertEqual(self.one("bad name", "-1"), ())

    def test_scale_cases_are_told_apart(self):
        expectations = [
            ("0.0", "0으로"), ("0", "0으로"), ("-0.0", "0으로"), ("0e5", "0으로"),
            ("-2.0", "음수(-2.0)"), ("-1e-3", "음수"),
            ("nan", "NaN"), ("NaN", "NaN"), ("-nan", "NaN"),
            ("inf", "무한대(inf)"), ("Infinity", "무한대"), ("+inf", "무한대"),
            ("-inf", "음의 무한대(-inf)"),
        ]
        for text, expected in expectations:
            guide, = self.one("SM_A", text, "INVALID_SCALE", line=3)
            self.assertTrue(guide.specific, text)
            self.assertIn(expected, guide.cause, text)
            self.assertIn("3번째 줄", guide.fix, text)
            self.assertEqual(guide.example, "1.0")
            self.assertEqual(guide.current_value, text)
            assert_korean(self, type(validation_message("INVALID_SCALE"))(guide.title, guide.cause, guide.fix))

    def test_cases_do_not_mix_up(self):
        zero, = self.one("SM_A", "0.0", "INVALID_SCALE")
        self.assertNotIn("음수", zero.cause)
        negative, = self.one("SM_A", "-2.0", "INVALID_SCALE")
        self.assertNotIn("0으로", negative.cause)
        nan, = self.one("SM_A", "nan", "INVALID_SCALE")
        self.assertNotIn("무한대", nan.cause)
        inf, = self.one("SM_A", "inf", "INVALID_SCALE")
        self.assertNotIn("음의", inf.cause)

    def test_unexpected_scale_text_gets_the_general_guide(self):
        for text in ("1.5", "weird", "0x0", "nan(1)", "", "1_0", "١٢"):
            guide, = self.one("SM_A", text, "INVALID_SCALE")
            self.assertFalse(guide.specific, text)
            self.assertEqual(guide.cause, validation_message("INVALID_SCALE").cause)
            self.assertIn(validation_message("INVALID_SCALE").fix, guide.fix)
            self.assertIsNone(guide.example)

    def test_name_cases(self):
        guide, = self.one("bad name", "1", "INVALID_NAME")
        self.assertIn('"SM_"로 시작하지 않습니다', guide.cause)
        self.assertIn("4번째 글자 공백", guide.cause)
        self.assertEqual(guide.example, "SM_bad_name")
        guide, = self.one("sm_tree", "1", "INVALID_NAME")
        self.assertIn("대문자", guide.cause)
        self.assertEqual(guide.example, "SM_tree")
        guide, = self.one("SM_a-b", "1", "INVALID_NAME")
        self.assertIn("5번째 글자 하이픈(-)", guide.cause)
        self.assertEqual(guide.example, "SM_a_b")
        guide, = self.one("SM_", "1", "INVALID_NAME")
        self.assertIn("뒤에", guide.cause)
        self.assertEqual(guide.example, "SM_Tree")
        guide, = self.one("SM_나무", "1", "INVALID_NAME")
        self.assertIn("한글(나)", guide.cause)
        guide, = self.one("Tree", "1", "INVALID_NAME")
        self.assertEqual(guide.example, "SM_Tree")
        guide, = self.one("나무", "1", "INVALID_NAME")
        self.assertEqual(guide.example, "SM_Tree")  # no certain fix for Korean text: general example
        for name in ("SM_나무", "SM_😀", "sm_나무", "😀", "SM_a나"):  # no meaningless "SM___" examples
            guide, = self.one(name, "1", "INVALID_NAME")
            self.assertEqual(guide.example, "SM_Tree", name)
            self.assertNotRegex(guide.example, r"_{2,}")

    def test_name_that_looks_valid_gets_the_general_guide(self):
        guide, = self.one("SM_Tree", "1", "INVALID_NAME")  # the engine said invalid: do not invent a reason
        self.assertFalse(guide.specific)
        self.assertEqual(guide.cause, validation_message("INVALID_NAME").cause)

    def test_duplicate_names_the_other_lines(self):
        duplicates = {"SM_Tree": (3, 7, 9)}
        guide, = self.one("SM_Tree", "1", "DUPLICATE_NAME", line=3, duplicates=duplicates)
        self.assertTrue(guide.specific)
        self.assertIn("다른 줄 번호: 7, 9.", guide.cause)
        self.assertNotIn("3, ", guide.cause)
        self.assertNotIn("번째 줄.", guide.cause)
        self.assertEqual(guide.example, "SM_Tree_01, SM_Tree_02 처럼 줄마다 서로 다른 이름")
        self.assertIn("겹치지 않게", guide.fix)  # a numbered name may collide with another name
        general, = self.one("SM_Tree", "1", "DUPLICATE_NAME", line=3)  # no partner info available
        self.assertFalse(general.specific)
        many, = self.one("SM_Tree", "1", "DUPLICATE_NAME", line=1,
                         duplicates={"SM_Tree": tuple(range(1, 12))})
        self.assertIn("외 5곳", many.cause)
        self.assertNotIn("개번째", many.cause)

    def test_duplicate_example_always_follows_the_naming_rule(self):
        # base name: valid SM_ name as is; invalid name -> the name guide's corrected name; else SM_Tree
        rule = re.compile(r"SM_[A-Za-z0-9_]+")
        cases = [  # (name, errors, expected base)
            ("SM_Tree", ("DUPLICATE_NAME",), "SM_Tree"),
            ("Car_Taxi", ("INVALID_NAME", "DUPLICATE_NAME"), "SM_Car_Taxi"),
            ("sm_Bench_01", ("INVALID_NAME", "DUPLICATE_NAME"), "SM_Bench_01"),
            ("SM_Bench Wood", ("INVALID_NAME", "DUPLICATE_NAME"), "SM_Bench_Wood"),
            ("SM-Trash-Bin", ("INVALID_NAME", "DUPLICATE_NAME"), None),  # name guide itself proposes "SM_SM_Trash_Bin"
            ("SM_쓰레기통", ("INVALID_NAME", "DUPLICATE_NAME"), "SM_Tree"),
            ("한글 이름", ("INVALID_NAME", "DUPLICATE_NAME"), "SM_Tree"),
            ("SM_", ("INVALID_NAME", "DUPLICATE_NAME"), "SM_Tree"),
        ]
        for name, errors, base in cases:
            guides = self.one(name, "1", *errors, line=5, duplicates={name: (5, 30)})
            guide = guides[-1]
            self.assertEqual(guide.code, "DUPLICATE_NAME", name)
            if base is not None:
                self.assertEqual(guide.example, "%s_01, %s_02 처럼 줄마다 서로 다른 이름" % (base, base), name)
            names = re.findall(r"(\S+_0[12])", guide.example)
            self.assertEqual(len(names), 2, name)
            for example in names:
                self.assertTrue(rule.fullmatch(example), name)  # fullmatch: the whole example follows the rule

    def test_duplicate_index_comes_only_from_engine_flags(self):
        from gui.messages_ko import duplicate_line_index
        from gui.models import ObjectResult as O
        index = duplicate_line_index([O(2, "A", "1", ("DUPLICATE_NAME",)), O(3, "A", "1", ("DUPLICATE_NAME",)),
                                      O(4, "A", "1", ()), O(5, "B", "1", ("INVALID_NAME",))])
        self.assertEqual(index, {"A": (2, 3)})

    def test_several_errors_give_one_guide_each_in_engine_order(self):
        guides = self.one("bad name", "-2.0", "INVALID_NAME", "INVALID_SCALE")
        self.assertEqual([g.code for g in guides], ["INVALID_NAME", "INVALID_SCALE"])

    def test_unknown_code_is_safe(self):
        guide, = self.one("SM_A", "1", "NEW_CODE")
        self.assertFalse(guide.specific)
        self.assertIn("NEW_CODE", guide.title)
