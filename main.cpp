#include <cmath>
#include <iostream>
#include <limits>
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

// 사용법을 출력한다.
void printUsage() {
    std::cout << "Usage: scene-validator [--self-test]\n";
    std::cout << "  (no argument)  validate the scene objects\n";
    std::cout << "  --self-test    run the built-in tests\n";
}

int main(int argc, char* argv[]) {
    if (argc > 2 || (argc == 2 && std::string(argv[1]) != "--self-test")) {
        printUsage();
        return 2;
    }

    if (argc == 2) {
        return runTests();
    }

    std::vector<SceneObject> objects = {
        {"SM_Car", 1.0},
        {"SM_Tree", 0.0},
        {"SM_Rock", -2.0},
        {"SM_House", 2.5},
        {"SM_Lamp", 0.5}
    };

    int validCount = 0;
    int errorCount = 0;

    std::cout << "Scene Validator v0.2\n\n";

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

    return 0;
}
