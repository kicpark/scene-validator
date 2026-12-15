#include <cmath>
#include <iostream>
#include <string>
#include <vector>

// 검사할 3D 오브젝트 하나의 정보
struct SceneObject {
    std::string name;
    double scale;
};

// scale이 유한한 값(무한대, NaN 제외)이고 0보다 크면 true(정상), 아니면 false(오류)를 반환한다.
bool isValidScale(double scale) {
    return std::isfinite(scale) && scale > 0;
}

int main() {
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
