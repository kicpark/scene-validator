#include "tests.hpp"

#include <cstddef>
#include <iostream>
#include <limits>
#include <set>
#include <sstream>
#include <string>
#include <vector>

#include "csv.hpp"
#include "json_output.hpp"
#include "scene.hpp"
#include "validator.hpp"
#include "version.hpp"

namespace {

// 테스트 케이스 하나의 정보
struct TestCase {
    std::string name;
    double scale;
    bool expected;
};

// isValidScale의 결과를 기대 결과와 비교한다.
// 모두 성공하면 0, 하나라도 실패하면 1을 반환한다.
int runTests() {
    const double inf = std::numeric_limits<double>::infinity();
    const double nan = std::numeric_limits<double>::quiet_NaN();
    const double smallest = std::numeric_limits<double>::min();  // 0보다 큰 가장 작은 정상 값
    const double largest = std::numeric_limits<double>::max();   // 가장 큰 유한한 값

    // 기대값은 현재 구현이 아니라 요구사항(유한하고 0보다 크면 정상)을 기준으로 한다.
    std::vector<TestCase> tests = {
        {"positive (1.0)", 1.0, true},
        {"zero (0.0)", 0.0, false},
        {"negative zero (-0.0)", -0.0, false},
        {"negative (-2.0)", -2.0, false},
        {"boundary: smallest positive", smallest, true},
        {"boundary: negative smallest", -smallest, false},
        {"boundary: max finite", largest, true},
        {"positive infinity", inf, false},
        {"negative infinity", -inf, false},
        {"NaN", nan, false}
    };

    int passCount = 0;
    int failCount = 0;

    std::cout << "Running self-test...\n";

    for (const TestCase& test : tests) {
        bool actual = isValidScale(test.scale);

        if (actual == test.expected) {
            std::cout << "[PASS] " << test.name << "\n";
            passCount++;
        } else {
            std::cout << "[FAIL] " << test.name
                      << " (expected: " << (test.expected ? "valid" : "invalid")
                      << ", actual: " << (actual ? "valid" : "invalid") << ")\n";
            failCount++;
        }
    }

    std::cout << "\nPassed: " << passCount << "\n";
    std::cout << "Failed: " << failCount << "\n";

    return failCount == 0 ? 0 : 1;
}

// CSV 테스트 케이스 하나의 정보
struct CsvTestCase {
    std::string name;
    std::string content;  // CSV 파일 내용
    bool expectedLoad;    // 읽기에 성공해야 하는가
    int expectedCount;    // 읽은 오브젝트 수
    int expectedValid;    // 그중 scale이 정상인 수
};

// CSV 읽기를 실제 파일 없이 문자열로 테스트한다.
// 모두 성공하면 0, 하나라도 실패하면 1을 반환한다.
int runCsvTests() {
    std::vector<CsvTestCase> tests = {
        // 정상 입력
        {"two rows", "name,scale\nA,1.0\nB,2.5\n", true, 2, 2},
        {"spaces around values", "name,scale\n  A  ,  1.0  \n", true, 1, 1},
        {"CRLF line endings", "name,scale\r\nA,1.0\r\n", true, 1, 1},
        {"UTF-8 BOM", "\xEF\xBB\xBFname,scale\nA,1.0\n", true, 1, 1},
        {"blank lines", "name,scale\n\nA,1.0\n\n", true, 1, 1},
        {"no final newline", "name,scale\nA,1.0", true, 1, 1},
        {"header only", "name,scale\n", true, 0, 0},
        {"invalid scale values load", "name,scale\nA,0\nB,-2\nC,nan\nD,inf\n", true, 4, 0},
        // 비정상 입력
        {"empty file", "", false, 0, 0},
        {"wrong header", "name,size\nA,1.0\n", false, 0, 0},
        {"missing header", "A,1.0\n", false, 0, 0},
        {"one column", "name,scale\nA\n", false, 0, 0},
        {"three columns", "name,scale\nA,1.0,2.0\n", false, 0, 0},
        {"empty name", "name,scale\n,1.0\n", false, 0, 0},
        {"empty scale", "name,scale\nA,\n", false, 0, 0},
        {"text scale", "name,scale\nA,abc\n", false, 0, 0},
        {"trailing text", "name,scale\nA,1.0abc\n", false, 0, 0},
        {"out of range", "name,scale\nA,1e999\n", false, 0, 0},
        {"error after valid row", "name,scale\nA,1.0\nB,abc\n", false, 0, 0}
    };

    int passCount = 0;
    int failCount = 0;

    std::cout << "\nRunning CSV self-test...\n";

    for (const CsvTestCase& test : tests) {
        std::istringstream input(test.content);
        std::vector<SceneObject> objects;
        std::string error;

        const bool loaded = loadSceneCsv(input, objects, error);
        bool passed = loaded == test.expectedLoad;

        // 읽기에 성공해야 하는 경우에는 개수도 비교한다.
        if (passed && loaded) {
            int validCount = 0;

            for (const SceneObject& object : objects) {
                if (isValidScale(object.scale)) {
                    validCount++;
                }
            }

            passed = static_cast<int>(objects.size()) == test.expectedCount
                     && validCount == test.expectedValid;
        }

        if (passed) {
            std::cout << "[PASS] " << test.name << "\n";
            passCount++;
        } else {
            std::cout << "[FAIL] " << test.name << " " << error << "\n";
            failCount++;
        }
    }

    // 이름과 숫자가 정확히 읽히는지 확인한다.
    SceneObject object;
    std::string error;

    if (parseCsvLine(" SM_Car , 2.5 ", object, error)
        && object.name == "SM_Car" && object.scale == 2.5) {
        std::cout << "[PASS] parsed name and scale\n";
        passCount++;
    } else {
        std::cout << "[FAIL] parsed name and scale\n";
        failCount++;
    }

    std::cout << "\nPassed: " << passCount << "\n";
    std::cout << "Failed: " << failCount << "\n";

    return failCount == 0 ? 0 : 1;
}

// 검증 규칙 테스트 케이스 하나의 정보
struct ValidationTestCase {
    std::string name;
    std::string content;                                   // CSV 파일 내용
    std::vector<std::vector<std::string>> expectedErrors;  // 오브젝트별 오류 이유
    int expectedErrorCount;                                // 오류가 있는 오브젝트 수
};

// 따옴표 테스트 케이스 하나의 정보
struct QuoteTestCase {
    std::string name;
    std::string content;        // CSV 파일 내용
    std::string expectedError;  // 형식 오류 메시지
};

// 이름 규칙, 중복 이름, 따옴표 처리를 테스트한다.
// 모두 성공하면 0, 하나라도 실패하면 1을 반환한다.
int runValidationTests() {
    const std::string badName = "Invalid name";
    const std::string duplicate = "Duplicate name";
    const std::string badScale = "Invalid scale";

    // {} 는 오류가 없는 오브젝트를 뜻한다.
    std::vector<ValidationTestCase> tests = {
        {"name: letters, digits, underscore",
         "name,scale\nSM_A,1\nSM_z,1\nSM_0,1\nSM__,1\nSM_Car_01,1\n",
         {{}, {}, {}, {}, {}}, 0},
        {"name: prefix only", "name,scale\nSM_,1\n", {{badName}}, 1},
        {"name: missing prefix", "name,scale\nCar,1\n", {{badName}}, 1},
        {"name: lowercase prefix", "name,scale\nsm_Car,1\n", {{badName}}, 1},
        {"name: hyphen", "name,scale\nSM_Car-01,1\n", {{badName}}, 1},
        {"name: inner space", "name,scale\nSM_Big Car,1\n", {{badName}}, 1},
        {"name: non-ASCII letter", "name,scale\nSM_\xC3\xA9,1\n", {{badName}}, 1},
        {"duplicate: every copy is an error",
         "name,scale\nSM_A,1\nSM_B,1\nSM_A,2\nSM_A,3\n",
         {{duplicate}, {}, {duplicate}, {duplicate}}, 3},
        {"duplicate: same name after trim",
         "name,scale\nSM_A,1\n  SM_A  ,1\n",
         {{duplicate}, {duplicate}}, 2},
        {"duplicate: case is different",
         "name,scale\nSM_Car,1\nSM_car,1\n",
         {{}, {}}, 0},
        {"multiple errors count as one object",
         "name,scale\nCar,0\nSM_Ok,1\n",
         {{badName, badScale}, {}}, 1},
        {"all three errors",
         "name,scale\nCar,-1\nCar,1\n",
         {{badName, duplicate, badScale}, {badName, duplicate}}, 2}
    };

    std::vector<QuoteTestCase> quoteTests = {
        {"quote: header", "\"name\",\"scale\"\nSM_A,1\n",
         "line 1: quotes (\") are not supported"},
        {"quote: name", "name,scale\n\"SM_A\",1\n",
         "line 2: quotes (\") are not supported"},
        {"quote: scale", "name,scale\nSM_A,\"1\"\n",
         "line 2: quotes (\") are not supported"},
        {"quote: after valid row", "name,scale\nSM_A,1\nSM_\"B,1\n",
         "line 3: quotes (\") are not supported"}
    };

    int passCount = 0;
    int failCount = 0;

    std::cout << "\nRunning validation self-test...\n";

    for (const ValidationTestCase& test : tests) {
        std::istringstream input(test.content);
        std::vector<SceneObject> objects;
        std::string error;
        bool passed = loadSceneCsv(input, objects, error)
                      && findErrors(objects) == test.expectedErrors;

        if (passed) {
            // 화면 대신 문자열에 출력해 Error 개수, 오류 이유, 반환값을 확인한다.
            std::ostringstream output;
            const int result = validateScene(objects, output);
            const std::string text = output.str();
            const std::string summary = "Error: " + std::to_string(test.expectedErrorCount) + "\n";

            passed = result == (test.expectedErrorCount == 0 ? 0 : 1)
                     && text.find(summary) != std::string::npos;

            for (const std::vector<std::string>& reasons : test.expectedErrors) {
                for (const std::string& reason : reasons) {
                    if (text.find("ERROR: " + reason + "\n") == std::string::npos) {
                        passed = false;
                    }
                }
            }
        }

        if (passed) {
            std::cout << "[PASS] " << test.name << "\n";
            passCount++;
        } else {
            std::cout << "[FAIL] " << test.name << " " << error << "\n";
            failCount++;
        }
    }

    for (const QuoteTestCase& test : quoteTests) {
        std::istringstream input(test.content);
        std::vector<SceneObject> objects;
        std::string error;

        if (!loadSceneCsv(input, objects, error) && error == test.expectedError) {
            std::cout << "[PASS] " << test.name << "\n";
            passCount++;
        } else {
            std::cout << "[FAIL] " << test.name << " " << error << "\n";
            failCount++;
        }
    }

    std::cout << "\nPassed: " << passCount << "\n";
    std::cout << "Failed: " << failCount << "\n";

    return failCount == 0 ? 0 : 1;
}

// JSON 테스트 결과를 센다.
struct JsonTestCounter {
    int passCount = 0;
    int failCount = 0;

    void check(const std::string& name, bool passed, const std::string& detail = "") {
        if (passed) {
            std::cout << "[PASS] " << name << "\n";
            passCount++;
        } else {
            std::cout << "[FAIL] " << name << " " << detail << "\n";
            failCount++;
        }
    }
};

bool contains(const std::string& text, const std::string& part) {
    return text.find(part) != std::string::npos;
}

// runJsonMode를 문자열로 실행한다. 종료 코드를 반환하고 출력은 output에 담는다.
int runJson(const std::string& content, std::string& output) {
    std::istringstream input(content);
    std::ostringstream out;
    const int code = runJsonMode(input, out);
    output = out.str();
    return code;
}

// 종료 코드와 출력에 들어 있어야 하는 조각들을 확인한다.
void checkJson(JsonTestCounter& counter, const std::string& name, const std::string& content,
               int expectedCode, const std::vector<std::string>& parts) {
    std::string output;
    const int code = runJson(content, output);
    bool passed = code == expectedCode;

    for (const std::string& part : parts) {
        if (!contains(output, part)) {
            passed = false;
        }
    }

    counter.check(name, passed, "(exit " + std::to_string(code) + ")\n" + output);
}

// 출력 전체가 기대 문자열과 같은지 확인한다.
void checkJsonExact(JsonTestCounter& counter, const std::string& name, const std::string& content,
                    int expectedCode, const std::string& expected) {
    std::string output;
    const int code = runJson(content, output);
    counter.check(name, code == expectedCode && output == expected,
                  "(exit " + std::to_string(code) + ")\n" + output);
}

// 기대하는 JSON 출력 조각을 만드는 도우미들 (checkJsonExact 용)
std::string expectedObject(int line, const std::string& name, const std::string& scale,
                           const std::vector<std::string>& errors) {
    std::string list;

    for (std::size_t i = 0; i < errors.size(); i++) {
        list += (i > 0 ? ", \"" : "\"") + errors[i] + "\"";
    }

    return "    {\n      \"line\": " + std::to_string(line) + ",\n      \"name\": \"" + name
           + "\",\n      \"scale\": \"" + scale + "\",\n      \"errors\": [" + list + "]\n    }";
}

std::string expectedDocument(const std::string& status, int total, int valid, int error,
                             const std::vector<std::string>& objects) {
    std::string text = std::string("{\n  \"schema_version\": 1,\n  \"engine_version\": \"") + kVersion
                       + "\",\n  \"status\": \"" + status + "\",\n  \"summary\": {\n    \"total\": " + std::to_string(total)
                       + ",\n    \"valid\": " + std::to_string(valid) + ",\n    \"error\": "
                       + std::to_string(error) + "\n  },\n  \"objects\": [";

    for (std::size_t i = 0; i < objects.size(); i++) {
        text += (i > 0 ? ",\n" : "\n") + objects[i];
    }

    return text + (objects.empty() ? "]\n}\n" : "\n  ]\n}\n");
}

// 총 길이가 정확히 totalSize 바이트인 CSV를 만든다 (유효한 긴 이름 한 줄).
// 헤더 11바이트 + "SM_" + 'A' 반복 + ",1\n" 6바이트이므로 이름의 'A'는 totalSize - 17개다.
std::string csvWithTotalSize(std::size_t totalSize, std::string& name) {
    name = "SM_" + std::string(totalSize - 17, 'A');
    return "name,scale\n" + name + ",1\n";
}

struct Utf8Case {
    std::string name;
    std::string bytes;
    int expectedLine;  // 0이면 올바른 UTF-8
};

// JSON 출력 기능을 테스트한다.
// 모두 성공하면 0, 하나라도 실패하면 1을 반환한다.
int runJsonTests() {
    JsonTestCounter c;
    const std::string header = "name,scale\n";
    const std::string head = std::string("{\n  \"schema_version\": 1,\n  \"engine_version\": \"")
                             + kVersion + "\",\n  \"status\": \"";

    std::cout << "\nRunning JSON self-test...\n";

    // 출력 전체 비교
    checkJsonExact(c, "json exact: ok", header + "SM_Car,1.0\n", 0,
                   head + "ok\",\n  \"summary\": {\n    \"total\": 1,\n    \"valid\": 1,\n"
                   "    \"error\": 0\n  },\n  \"objects\": [\n    {\n      \"line\": 2,\n"
                   "      \"name\": \"SM_Car\",\n      \"scale\": \"1.0\",\n"
                   "      \"errors\": []\n    }\n  ]\n}\n");
    checkJsonExact(c, "json exact: validation_error with blank line", header + "\nSM_Tree,0.0\n", 1,
                   head + "validation_error\",\n  \"summary\": {\n    \"total\": 1,\n"
                   "    \"valid\": 0,\n    \"error\": 1\n  },\n  \"objects\": [\n    {\n"
                   "      \"line\": 3,\n      \"name\": \"SM_Tree\",\n      \"scale\": \"0.0\",\n"
                   "      \"errors\": [\"INVALID_SCALE\"]\n    }\n  ]\n}\n");
    checkJsonExact(c, "json exact: input_error with line", header + "SM_A,1\n\nSM_B\n", 2,
                   head + "input_error\",\n  \"error\": {\n"
                   "    \"code\": \"INVALID_COLUMN_COUNT\",\n    \"line\": 4\n  }\n}\n");
    checkJsonExact(c, "json exact: header only", header, 0,
                   head + "ok\",\n  \"summary\": {\n    \"total\": 0,\n    \"valid\": 0,\n"
                   "    \"error\": 0\n  },\n  \"objects\": []\n}\n");

    // 검증 결과
    checkJson(c, "json: invalid name", header + "Car,1\n", 1,
              {"\"status\": \"validation_error\"", "\"errors\": [\"INVALID_NAME\"]"});
    checkJsonExact(c, "json exact: duplicate name shows both", header + "SM_A,1\nSM_A,2\n", 1,
                   expectedDocument("validation_error", 2, 0, 2,
                                    {expectedObject(2, "SM_A", "1", {"DUPLICATE_NAME"}),
                                     expectedObject(3, "SM_A", "2", {"DUPLICATE_NAME"})}));
    checkJsonExact(c, "json exact: three copies and one unique name",
                   header + "SM_A,1\nSM_B,1\nSM_A,1\nSM_A,1\n", 1,
                   expectedDocument("validation_error", 4, 1, 3,
                                    {expectedObject(2, "SM_A", "1", {"DUPLICATE_NAME"}),
                                     expectedObject(3, "SM_B", "1", {}),
                                     expectedObject(4, "SM_A", "1", {"DUPLICATE_NAME"}),
                                     expectedObject(5, "SM_A", "1", {"DUPLICATE_NAME"})}));
    checkJsonExact(c, "json exact: names differing only by case are not duplicates",
                   header + "SM_A,1\nSM_a,1\n", 0,
                   expectedDocument("ok", 2, 2, 0,
                                    {expectedObject(2, "SM_A", "1", {}),
                                     expectedObject(3, "SM_a", "1", {})}));
    checkJsonExact(c, "json exact: same name after trim is a duplicate",
                   header + "SM_A,1\n  SM_A \t,1\n", 1,
                   expectedDocument("validation_error", 2, 0, 2,
                                    {expectedObject(2, "SM_A", "1", {"DUPLICATE_NAME"}),
                                     expectedObject(3, "SM_A", "1", {"DUPLICATE_NAME"})}));
    checkJson(c, "json: invalid scale", header + "SM_A,-1\n", 1, {"\"errors\": [\"INVALID_SCALE\"]"});
    checkJson(c, "json: multiple errors, per-object count", header + "Car,0\nSM_Ok,1\n", 1,
              {"\"errors\": [\"INVALID_NAME\", \"INVALID_SCALE\"]", "\"total\": 2",
               "\"valid\": 1", "\"error\": 1"});
    checkJson(c, "json: all three errors in order", header + "Car,-1\nCar,1\n", 1,
              {"[\"INVALID_NAME\", \"DUPLICATE_NAME\", \"INVALID_SCALE\"]", "\"error\": 2"});

    // 입력 형식 오류
    checkJsonExact(c, "json: empty file", "", 2,
                   head + "input_error\",\n  \"error\": {\n    \"code\": \"FILE_EMPTY\",\n"
                   "    \"line\": null\n  }\n}\n");
    checkJson(c, "json: wrong header", "name,size\nA,1\n", 2,
              {"\"INVALID_HEADER\"", "\"line\": 1"});
    checkJson(c, "json: column count", header + "SM_A,1,2\n", 2,
              {"\"INVALID_COLUMN_COUNT\"", "\"line\": 2"});
    checkJson(c, "json: quotes", header + "SM_A,1\n\"SM_B\",1\n", 2,
              {"\"QUOTES_NOT_SUPPORTED\"", "\"line\": 3"});
    checkJson(c, "json: empty name", header + ",1\n", 2, {"\"EMPTY_NAME\"", "\"line\": 2"});
    checkJson(c, "json: scale not a number", header + "SM_A,abc\n", 2,
              {"\"SCALE_NOT_A_NUMBER\"", "\"line\": 2"});
    checkJson(c, "json: blank lines keep real line numbers", header + "\n\nSM_A,1\n\nSM_B,0\n", 1,
              {"\"line\": 4", "\"line\": 6"});
    checkJson(c, "json: CRLF", "name,scale\r\nSM_A,1\r\n", 0, {"\"line\": 2", "\"scale\": \"1\""});

    // 인코딩
    checkJson(c, "json: UTF-8 BOM", "\xEF\xBB\xBF" + header + "SM_A,1\n", 0, {"\"total\": 1"});
    checkJson(c, "json: Korean name kept as UTF-8", header + "SM_\xED\x95\x9C\xEA\xB8\x80,1\n", 1,
              {"\"name\": \"SM_\xED\x95\x9C\xEA\xB8\x80\"", "\"INVALID_NAME\""});
    checkJson(c, "json: invalid UTF-8 with line", header + "SM_A,1\nSM_\xC7\xD1,1\n", 2,
              {"\"INVALID_UTF8\"", "\"line\": 3"});

    // scale 원문 보존
    checkJson(c, "json: NaN, inf, -inf as strings", header + "A,nan\nB,inf\nC,-inf\n", 1,
              {"\"scale\": \"nan\"", "\"scale\": \"inf\"", "\"scale\": \"-inf\""});
    checkJson(c, "json: high precision scale text kept",
              header + "SM_A,0.1234567890123456789\n", 0,
              {"\"scale\": \"0.1234567890123456789\""});

    // 이스케이프
    checkJson(c, "json: escape backslash and tab in name", header + "SM_a\\b\tc,1\n", 1,
              {"\"name\": \"SM_a\\\\b\\tc\"", "\"INVALID_NAME\""});
    c.check("escapeJsonString: quote and control chars",
            escapeJsonString("a\"b\x01\n\\") == "a\\\"b\\u0001\\n\\\\");

    // UTF-8 검사 경계 사례
    c.check("utf8: valid text and BOM", findInvalidUtf8Line("a\xEF\xBB\xBF\xED\x95\x9C") == 0);
    c.check("utf8: overlong C0 80", findInvalidUtf8Line("\xC0\x80") == 1);
    c.check("utf8: surrogate ED A0 80", findInvalidUtf8Line("a\n\xED\xA0\x80") == 2);
    c.check("utf8: above U+10FFFF F4 90 80 80", findInvalidUtf8Line("\xF4\x90\x80\x80") == 1);
    c.check("utf8: truncated E2 82", findInvalidUtf8Line("ab\xE2\x82") == 1);
    c.check("utf8: stray continuation byte", findInvalidUtf8Line("\n\n\x80") == 3);

    // UTF-8 경계 표: 유효한 가장 작은/큰 값과 바로 바깥의 무효한 값
    const std::vector<Utf8Case> utf8Cases = {
        {"F0 9F 98 80 (U+1F600)", "\xF0\x9F\x98\x80", 0},
        {"E0 A0 80 (U+0800, lowest 3-byte)", "\xE0\xA0\x80", 0},
        {"ED 9F BF (U+D7FF, just below surrogates)", "\xED\x9F\xBF", 0},
        {"F4 8F BF BF (U+10FFFF)", "\xF4\x8F\xBF\xBF", 0},
        {"C2 80 (U+0080, lowest 2-byte)", "\xC2\x80", 0},
        {"DF BF (U+07FF)", "\xDF\xBF", 0},
        {"C1 BF (overlong)", "\xC1\xBF", 1},
        {"C0 AF (overlong slash)", "\xC0\xAF", 1},
        {"F0 80 80 80 (overlong 4-byte)", "\xF0\x80\x80\x80", 1},
        {"E0 9F BF (overlong 3-byte)", "\xE0\x9F\xBF", 1},
        {"F5 80 80 80 (lead above F4)", "\xF5\x80\x80\x80", 1},
        {"FF", "\xFF", 1},
        {"80 alone", "\x80", 1},
        {"newline inside sequence E2 0A 82", "\xE2\n\x82", 1},
        {"newline ends sequence on line 2", "a\n\xE2\x82\nb", 2},
        {"newline inside 4-byte on line 3", "\n\n\xF0\x9F\n", 3}
    };

    for (const Utf8Case& test : utf8Cases) {
        c.check("utf8 table: " + test.name, findInvalidUtf8Line(test.bytes) == test.expectedLine);
    }

    // 4096바이트 읽기 경계: 총 길이 4095/4096/4097, 큰 입력
    for (const std::size_t size : {std::size_t{4095}, std::size_t{4096}, std::size_t{4097}}) {
        std::string name;
        const std::string csv = csvWithTotalSize(size, name);
        checkJsonExact(c, "json exact: input size " + std::to_string(csv.size()), csv, 0,
                       expectedDocument("ok", 1, 1, 0, {expectedObject(2, name, "1", {})}));
    }

    // 한글(3바이트)이 4096 경계에 걸치는 위치 4093~4096 (0부터 센 시작 위치)
    for (const std::size_t start : {std::size_t{4093}, std::size_t{4094}, std::size_t{4095},
                                    std::size_t{4096}}) {
        // 헤더 11바이트 + "SM_" 3바이트 뒤에 'A'를 채워 한글의 시작 위치를 맞춘다.
        const std::string name = "SM_" + std::string(start - 14, 'A') + "\xED\x95\x9C";
        checkJsonExact(c, "json exact: Korean char starts at byte " + std::to_string(start),
                       header + name + ",1\n", 1,
                       expectedDocument("validation_error", 1, 0, 1,
                                        {expectedObject(2, name, "1", {"INVALID_NAME"})}));
    }

    {
        // 약 1만 행. 5번째마다 scale이 0이라 오류다.
        std::string csv = header;

        for (int i = 0; i < 10000; i++) {
            csv += "SM_" + std::to_string(i) + (i % 5 == 0 ? ",0\n" : ",1\n");
        }

        std::string output;
        const int code = runJson(csv, output);
        c.check("json: 10000 rows summary",
                code == 1 && contains(output, "\"total\": 10000,\n    \"valid\": 8000,\n    \"error\": 2000\n")
                    && contains(output, "\"line\": 10001,"),
                "(exit " + std::to_string(code) + ")");
    }

    // 제어 문자. 큰따옴표(")는 CSV 단계에서 QUOTES_NOT_SUPPORTED로 거절되어
    // CLI 입력으로는 이름에 들어갈 수 없으므로 여기서는 만들 수 없다(escapeJsonString 직접 테스트가 담당).
    checkJsonExact(c, "json exact: embedded NUL in name", header + std::string("SM_A\0B,1\n", 9), 1,
                   expectedDocument("validation_error", 1, 0, 1,
                                    {expectedObject(2, "SM_A\\u0000B", "1", {"INVALID_NAME"})}));
    checkJsonExact(c, "json exact: control chars 0x01 0x1F 0x1A and raw 0x7F, row after 0x1A kept",
                   header + "SM_\x01,1\nSM_\x1F,1\nSM_\x7F,1\nSM_\x1A,1\nSM_B,1\n", 1,
                   expectedDocument("validation_error", 5, 1, 4,
                                    {expectedObject(2, "SM_\\u0001", "1", {"INVALID_NAME"}),
                                     expectedObject(3, "SM_\\u001f", "1", {"INVALID_NAME"}),
                                     expectedObject(4, "SM_\x7F", "1", {"INVALID_NAME"}),
                                     expectedObject(5, "SM_\\u001a", "1", {"INVALID_NAME"}),
                                     expectedObject(6, "SM_B", "1", {})}));

    // 오류 코드 이름: 모든 enum 값이 비어 있지 않고 서로 달라야 한다.
    {
        std::set<std::string> names;
        bool nonEmpty = true;

        for (const ErrorCode code :
             {ErrorCode::InvalidName, ErrorCode::DuplicateName, ErrorCode::InvalidScale}) {
            nonEmpty = nonEmpty && std::string(errorCodeName(code)) != "";
            names.insert(errorCodeName(code));
        }

        c.check("errorCodeName: non-empty and distinct", nonEmpty && names.size() == 3);
    }

    {
        std::set<std::string> names;
        bool nonEmpty = true;

        for (const CsvErrorCode code :
             {CsvErrorCode::FileEmpty, CsvErrorCode::QuotesNotSupported, CsvErrorCode::InvalidHeader,
              CsvErrorCode::InvalidColumnCount, CsvErrorCode::EmptyName,
              CsvErrorCode::ScaleNotANumber, CsvErrorCode::ReadFailed,
              CsvErrorCode::InvalidUtf8}) {
            nonEmpty = nonEmpty && std::string(csvErrorCodeName(code)) != "";
            names.insert(csvErrorCodeName(code));
        }

        c.check("csvErrorCodeName: non-empty and distinct", nonEmpty && names.size() == 8);
    }

    {
        // 버전 문자열이 "숫자.숫자.숫자" 형식인지 확인한다 (값 자체는 고정하지 않는다).
        const std::string version = kVersion;
        int dots = 0;
        bool digitBefore = false;  // 현재 구간에 숫자가 하나 이상 있는가
        bool valid = !version.empty();

        for (const char ch : version) {
            if (ch >= '0' && ch <= '9') {
                digitBefore = true;
            } else if (ch == '.' && digitBefore) {
                dots++;
                digitBefore = false;
            } else {
                valid = false;
            }
        }

        c.check("version: kVersion is digits.digits.digits", valid && dots == 2 && digitBefore);
    }

    std::cout << "\nPassed: " << c.passCount << "\n";
    std::cout << "Failed: " << c.failCount << "\n";

    return c.failCount == 0 ? 0 : 1;
}

}  // namespace

int runSelfTests() {
    const int scaleResult = runTests();
    const int csvResult = runCsvTests();
    const int validationResult = runValidationTests();
    const int jsonResult = runJsonTests();
    return (scaleResult == 0 && csvResult == 0 && validationResult == 0 && jsonResult == 0) ? 0 : 1;
}
