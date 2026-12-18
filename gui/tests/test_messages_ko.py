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
        for developer_word in ("check-build", "scripts", ".exe", "빌드", "build"):
            self.assertNotIn(developer_word, text)
        self.assertIn("검사 프로그램 파일을 찾을 수 없습니다", message.cause)
        self.assertIn("다시 내려받아 압축을 푼 뒤 실행해 주세요", message.fix)

    def test_non_engine_exception_is_safe(self):
        message = engine_error_message(KeyError("boom"))
        assert_korean(self, message)
        self.assertNotIn("boom", message.cause + message.fix + message.title)


if __name__ == "__main__":
    unittest.main()
