#include <cmath>
#include <fstream>
#include <iostream>
#include <limits>
#include <sstream>
#include <string>
#include <vector>

// 검사할 3D 오브젝트 하나의 정보
struct SceneObject {
    std::string name;
    double scale;
};

// scale이 유한한 숫자(NaN, 무한대 아님)이면서 0보다 큰지 검사한다.
bool isValidScale(double scale) {
    return std::isfinite(scale) && scale > 0;
}

// 문자열 앞뒤의 공백, 탭, CR(\r)을 제거한다.
std::string trim(const std::string& text) {
    const std::string spaces = " \t\r";
    const std::size_t first = text.find_first_not_of(spaces);

    if (first == std::string::npos) {
        return "";
    }

    const std::size_t last = text.find_last_not_of(spaces);
    return text.substr(first, last - first + 1);
}

// "name,scale" 형식의 한 줄을 SceneObject로 바꾼다.
// 실패하면 false를 반환하고 error에 이유를 담는다.
bool parseCsvLine(const std::string& line, SceneObject& object, std::string& error) {
    const std::size_t comma = line.find(',');

    if (comma == std::string::npos || line.find(',', comma + 1) != std::string::npos) {
        error = "expected exactly 2 columns (name,scale)";
        return false;
    }

    const std::string name = trim(line.substr(0, comma));
    const std::string scaleText = trim(line.substr(comma + 1));

    if (name.empty()) {
        error = "name is empty";
        return false;
    }

    try {
        std::size_t usedCount = 0;
        const double scale = std::stod(scaleText, &usedCount);

        // "1.0abc"처럼 일부만 숫자인 경우를 거른다.
        if (usedCount != scaleText.size()) {
            error = "scale is not a number: '" + scaleText + "'";
            return false;
        }

        object.name = name;
        object.scale = scale;
    } catch (const std::exception&) {
        // 숫자가 아니거나 double 범위를 벗어난 경우
        error = "scale is not a number or out of range: '" + scaleText + "'";
        return false;
    }

    return true;
}

// CSV 전체를 읽어 objects에 담는다. 형식 오류가 하나라도 있으면 false를 반환한다.
// 이 함수는 읽기만 하고 scale이 정상인지는 검사하지 않는다.
bool loadSceneCsv(std::istream& input, std::vector<SceneObject>& objects, std::string& error) {
    std::string line;

    if (!std::getline(input, line)) {
        error = "file is empty";
        return false;
    }

    // Excel 등이 파일 맨 앞에 붙이는 UTF-8 BOM을 제거한다.
    const std::string bom = "\xEF\xBB\xBF";
    if (line.compare(0, bom.size(), bom) == 0) {
        line.erase(0, bom.size());
    }

    if (trim(line) != "name,scale") {
        error = "line 1: header must be 'name,scale'";
        return false;
    }

    int lineNumber = 1;

    while (std::getline(input, line)) {
        lineNumber++;

        if (trim(line).empty()) {
            continue;
        }

        SceneObject object;

        if (!parseCsvLine(line, object, error)) {
            error = "line " + std::to_string(lineNumber) + ": " + error;
            return false;
        }

        objects.push_back(object);
    }

    // 파일 끝이 아니라 읽기 장애로 멈춘 경우
    if (input.bad()) {
        error = "failed while reading the file";
        return false;
    }

    return true;
}

// 오브젝트를 검사해 결과를 출력한다. 모두 정상이면 0, 오류가 있으면 1을 반환한다.
int validateScene(const std::vector<SceneObject>& objects) {
    int validCount = 0;
    int errorCount = 0;

    std::cout << "Scene Validator v0.3\n\n";

    for (const SceneObject& object : objects) {
        std::cout << "Object: " << object.name << " (scale: " << object.scale << ")\n";

        if (isValidScale(object.scale)) {
            std::cout << "PASS: Valid scale\n\n";
            validCount++;
        } else {
            std::cout << "ERROR: Invalid scale\n\n";
            errorCount++;
        }
    }

    std::cout << "Total: " << objects.size() << "\n";
    std::cout << "Valid: " << validCount << "\n";
    std::cout << "Error: " << errorCount << "\n";

    return errorCount == 0 ? 0 : 1;
}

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

// 사용법을 출력한다.
void printUsage() {
    std::cout << "Usage: scene-validator [--self-test | <file.csv>]\n";
    std::cout << "  (no argument)  validate the built-in scene objects\n";
    std::cout << "  <file.csv>     validate the objects in a CSV file\n";
    std::cout << "  --self-test    run the built-in tests\n";
}

int main(int argc, char* argv[]) {
    if (argc > 2) {
        printUsage();
        return 2;
    }

    if (argc == 2) {
        const std::string argument = argv[1];

        if (argument == "--self-test") {
            const int scaleResult = runTests();
            const int csvResult = runCsvTests();
            return (scaleResult == 0 && csvResult == 0) ? 0 : 1;
        }

        // "--"로 시작하면 파일 경로가 아니라 알 수 없는 옵션으로 본다.
        if (argument.rfind("--", 0) == 0) {
            printUsage();
            return 2;
        }

        std::ifstream file(argument);

        if (!file) {
            std::cerr << "Cannot open file: " << argument << "\n";
            return 2;
        }

        std::vector<SceneObject> objects;
        std::string error;

        if (!loadSceneCsv(file, objects, error)) {
            std::cerr << "CSV error: " << error << "\n";
            return 2;
        }

        return validateScene(objects);
    }

    const std::vector<SceneObject> objects = {
        {"SM_Car", 1.0},
        {"SM_Tree", 0.0},
        {"SM_Rock", -2.0},
        {"SM_House", 2.5},
        {"SM_Lamp", 0.5}
    };

    return validateScene(objects);
}
