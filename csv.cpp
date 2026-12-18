#include "csv.hpp"

#include <cstddef>
#include <exception>
#include <istream>

namespace {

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

}  // namespace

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
// 이 함수는 읽기만 하고 이름과 scale이 정상인지는 검사하지 않는다.
// 따옴표로 감싼 값은 지원하지 않으므로 따옴표(")가 있으면 형식 오류다.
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

    const std::string quoteError = "quotes (\") are not supported";

    if (line.find('"') != std::string::npos) {
        error = "line 1: " + quoteError;
        return false;
    }

    if (trim(line) != "name,scale") {
        error = "line 1: header must be 'name,scale'";
        return false;
    }

    int lineNumber = 1;

    while (std::getline(input, line)) {
        lineNumber++;

        if (line.find('"') != std::string::npos) {
            error = "line " + std::to_string(lineNumber) + ": " + quoteError;
            return false;
        }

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
