#include "tests.hpp"

#include <iostream>
#include <limits>
#include <sstream>
#include <string>
#include <vector>

#include "csv.hpp"
#include "scene.hpp"
#include "validator.hpp"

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

}  // namespace

int runSelfTests() {
    const int scaleResult = runTests();
    const int csvResult = runCsvTests();
    const int validationResult = runValidationTests();
    return (scaleResult == 0 && csvResult == 0 && validationResult == 0) ? 0 : 1;
}
