#include <cstdio>
#include <fstream>
#include <iostream>
#include <string>
#include <vector>

#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

#include "csv.hpp"
#include "json_output.hpp"
#include "scene.hpp"
#include "tests.hpp"
#include "validator.hpp"

// 사용법을 출력한다.
void printUsage() {
    std::cout << "Usage: scene-validator [--self-test | --json - | <file.csv>]\n";
    std::cout << "  (no argument)  validate the built-in scene objects\n";
    std::cout << "  <file.csv>     validate the objects in a CSV file\n";
    std::cout << "  --self-test    run the built-in tests\n";
    std::cout << "  --json -       read CSV from stdin and write the result as JSON to stdout\n";
}

int main(int argc, char* argv[]) {
    // JSON 모드: scene-validator --json -  (CSV는 stdin, 결과는 stdout)
    if (argc >= 2 && std::string(argv[1]) == "--json") {
        if (argc != 3 || std::string(argv[2]) != "-") {
            std::cerr << "Usage: scene-validator --json -\n";
            return 2;
        }

#ifdef _WIN32
        // 텍스트 모드는 \n <-> \r\n 변환을 하므로 바이트 그대로 주고받도록 바이너리 모드로 바꾼다.
        _setmode(_fileno(stdin), _O_BINARY);
        _setmode(_fileno(stdout), _O_BINARY);
#endif

        return runJsonMode(std::cin, std::cout);
    }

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
