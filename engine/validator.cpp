#include "validator.hpp"

#include <cmath>
#include <cstddef>
#include <map>
#include <ostream>

#include "version.hpp"

namespace {

// 이름이 "SM_"으로 시작하고, 그 뒤에 ASCII 영문자, 숫자, 밑줄이
// 하나 이상 있는지 검사한다. 대소문자를 구분한다.
bool isValidName(const std::string& name) {
    const std::string prefix = "SM_";

    if (name.size() <= prefix.size() || name.compare(0, prefix.size(), prefix) != 0) {
        return false;
    }

    for (std::size_t i = prefix.size(); i < name.size(); i++) {
        const char c = name[i];
        const bool isLetter = (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z');
        const bool isDigit = c >= '0' && c <= '9';

        if (!isLetter && !isDigit && c != '_') {
            return false;
        }
    }

    return true;
}

}  // namespace

// scale이 유한한 숫자(NaN, 무한대 아님)이면서 0보다 큰지 검사한다.
bool isValidScale(double scale) {
    return std::isfinite(scale) && scale > 0;
}

const char* errorMessage(ErrorCode code) {
    switch (code) {
        case ErrorCode::InvalidName: return "Invalid name";
        case ErrorCode::DuplicateName: return "Duplicate name";
        case ErrorCode::InvalidScale: return "Invalid scale";
    }
    return "";
}

const char* errorCodeName(ErrorCode code) {
    switch (code) {
        case ErrorCode::InvalidName: return "INVALID_NAME";
        case ErrorCode::DuplicateName: return "DUPLICATE_NAME";
        case ErrorCode::InvalidScale: return "INVALID_SCALE";
    }
    return "";
}

// 오브젝트마다 오류 코드 목록을 만든다.
// 결과의 i번째 목록은 objects[i]의 오류이며, 목록이 비어 있으면 정상이다.
std::vector<std::vector<ErrorCode>> findErrorCodes(const std::vector<SceneObject>& objects) {
    // 중복을 알 수 있도록 이름별 개수를 먼저 센다.
    std::map<std::string, int> nameCounts;

    for (const SceneObject& object : objects) {
        nameCounts[object.name]++;
    }

    std::vector<std::vector<ErrorCode>> allErrors;

    for (const SceneObject& object : objects) {
        std::vector<ErrorCode> errors;

        if (!isValidName(object.name)) {
            errors.push_back(ErrorCode::InvalidName);
        }

        if (nameCounts[object.name] > 1) {
            errors.push_back(ErrorCode::DuplicateName);
        }

        if (!isValidScale(object.scale)) {
            errors.push_back(ErrorCode::InvalidScale);
        }

        allErrors.push_back(errors);
    }

    return allErrors;
}

// 오브젝트마다 오류 이유 목록을 만든다.
// 결과의 i번째 목록은 objects[i]의 오류이며, 목록이 비어 있으면 정상이다.
std::vector<std::vector<std::string>> findErrors(const std::vector<SceneObject>& objects) {
    std::vector<std::vector<std::string>> allMessages;

    for (const std::vector<ErrorCode>& codes : findErrorCodes(objects)) {
        std::vector<std::string> messages;

        for (const ErrorCode code : codes) {
            messages.push_back(errorMessage(code));
        }

        allMessages.push_back(messages);
    }

    return allMessages;
}

// 오브젝트를 검사해 결과를 out에 출력한다. 모두 정상이면 0, 오류가 있으면 1을 반환한다.
// Error 개수는 오류 이유의 수가 아니라 오류가 있는 오브젝트의 수다.
int validateScene(const std::vector<SceneObject>& objects, std::ostream& out) {
    const std::vector<std::vector<std::string>> allErrors = findErrors(objects);
    int validCount = 0;
    int errorCount = 0;

    out << "Scene Validator v" << kVersion << "\n\n";

    for (std::size_t i = 0; i < objects.size(); i++) {
        out << "Object: " << objects[i].name << " (scale: " << objects[i].scale << ")\n";

        if (allErrors[i].empty()) {
            out << "PASS: Valid object\n";
            validCount++;
        } else {
            for (const std::string& reason : allErrors[i]) {
                out << "ERROR: " << reason << "\n";
            }
            errorCount++;
        }

        out << "\n";
    }

    out << "Total: " << objects.size() << "\n";
    out << "Valid: " << validCount << "\n";
    out << "Error: " << errorCount << "\n";

    return errorCount == 0 ? 0 : 1;
}
