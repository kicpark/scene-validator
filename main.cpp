#include <fstream>
#include <iostream>
#include <string>
#include <vector>

#include "csv.hpp"
#include "scene.hpp"
#include "tests.hpp"
#include "validator.hpp"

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
            return runSelfTests();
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

        return validateScene(objects, std::cout);
    }

    const std::vector<SceneObject> objects = {
        {"SM_Car", 1.0},
        {"SM_Tree", 0.0},
        {"SM_Rock", -2.0},
        {"SM_House", 2.5},
        {"SM_Lamp", 0.5}
    };

    return validateScene(objects, std::cout);
}
