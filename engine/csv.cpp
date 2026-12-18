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

// 오류 정보를 한 번에 채운다.
void setError(CsvError& error, CsvErrorCode code, int line, const std::string& message) {
    error.code = code;
    error.line = line;
    error.message = message;
}

// "name,scale" 한 줄을 읽는 실제 구현. line 필드는 채우지 않는다(호출한 쪽이 안다).
bool parseLine(const std::string& line, SceneObject& object, CsvError& error) {
    const std::size_t comma = line.find(',');

    if (comma == std::string::npos || line.find(',', comma + 1) != std::string::npos) {
        setError(error, CsvErrorCode::InvalidColumnCount, 0,
                 "expected exactly 2 columns (name,scale)");
        return false;
    }

    const std::string name = trim(line.substr(0, comma));
    const std::string scaleText = trim(line.substr(comma + 1));

    if (name.empty()) {
        setError(error, CsvErrorCode::EmptyName, 0, "name is empty");
        return false;
    }

    try {
        std::size_t usedCount = 0;
        const double scale = std::stod(scaleText, &usedCount);

        // "1.0abc"처럼 일부만 숫자인 경우를 거른다.
        if (usedCount != scaleText.size()) {
            setError(error, CsvErrorCode::ScaleNotANumber, 0,
                     "scale is not a number: '" + scaleText + "'");
            return false;
        }

        object.name = name;
        object.scale = scale;
        object.scaleText = scaleText;
    } catch (const std::exception&) {
        // 숫자가 아니거나 double 범위를 벗어난 경우
        setError(error, CsvErrorCode::ScaleNotANumber, 0,
                 "scale is not a number or out of range: '" + scaleText + "'");
        return false;
    }

    return true;
}

}  // namespace

const char* csvErrorCodeName(CsvErrorCode code) {
    switch (code) {
        case CsvErrorCode::FileEmpty: return "FILE_EMPTY";
        case CsvErrorCode::QuotesNotSupported: return "QUOTES_NOT_SUPPORTED";
        case CsvErrorCode::InvalidHeader: return "INVALID_HEADER";
        case CsvErrorCode::InvalidColumnCount: return "INVALID_COLUMN_COUNT";
        case CsvErrorCode::EmptyName: return "EMPTY_NAME";
        case CsvErrorCode::ScaleNotANumber: return "SCALE_NOT_A_NUMBER";
        case CsvErrorCode::ReadFailed: return "READ_FAILED";
        case CsvErrorCode::InvalidUtf8: return "INVALID_UTF8";
    }
    return "";
}

// "name,scale" 형식의 한 줄을 SceneObject로 바꾼다.
// 실패하면 false를 반환하고 error에 이유를 담는다.
bool parseCsvLine(const std::string& line, SceneObject& object, std::string& error) {
    CsvError detail;

    if (!parseLine(line, object, detail)) {
        error = detail.message;
        return false;
    }

    return true;
}

// CSV 전체를 읽어 objects에 담는다. 오류는 코드, 줄 번호, 문구로 나누어 돌려준다.
bool loadSceneCsvDetailed(std::istream& input, std::vector<SceneObject>& objects, CsvError& error) {
    const std::string quoteMessage = "quotes (\") are not supported";
    std::string line;

    if (!std::getline(input, line)) {
        setError(error, CsvErrorCode::FileEmpty, 0, "file is empty");
        return false;
    }

    // Excel 등이 파일 맨 앞에 붙이는 UTF-8 BOM을 제거한다.
    const std::string bom = "\xEF\xBB\xBF";
    if (line.compare(0, bom.size(), bom) == 0) {
        line.erase(0, bom.size());
    }

    if (line.find('"') != std::string::npos) {
        setError(error, CsvErrorCode::QuotesNotSupported, 1, quoteMessage);
        return false;
    }

    if (trim(line) != "name,scale") {
        setError(error, CsvErrorCode::InvalidHeader, 1, "header must be 'name,scale'");
        return false;
    }

    int lineNumber = 1;

    while (std::getline(input, line)) {
        lineNumber++;

        if (line.find('"') != std::string::npos) {
            setError(error, CsvErrorCode::QuotesNotSupported, lineNumber, quoteMessage);
            return false;
        }

        if (trim(line).empty()) {
            continue;
        }

        SceneObject object;

        if (!parseLine(line, object, error)) {
            error.line = lineNumber;
            return false;
        }

        object.line = lineNumber;
        objects.push_back(object);
    }

    // 파일 끝이 아니라 읽기 장애로 멈춘 경우
    if (input.bad()) {
        setError(error, CsvErrorCode::ReadFailed, 0, "failed while reading the file");
        return false;
    }

    return true;
}

// CSV 전체를 읽어 objects에 담는다. 형식 오류가 하나라도 있으면 false를 반환한다.
// 이 함수는 읽기만 하고 이름과 scale이 정상인지는 검사하지 않는다.
// 따옴표로 감싼 값은 지원하지 않으므로 따옴표(")가 있으면 형식 오류다.
bool loadSceneCsv(std::istream& input, std::vector<SceneObject>& objects, std::string& error) {
    CsvError detail;

    if (loadSceneCsvDetailed(input, objects, detail)) {
        return true;
    }

    // 줄 번호가 있는 오류에만 "line N: " 접두사를 붙인다.
    if (detail.line > 0) {
        error = "line " + std::to_string(detail.line) + ": " + detail.message;
    } else {
        error = detail.message;
    }

    return false;
}

// UTF-8 바이트 규칙: 첫 바이트가 뒤따르는 바이트 수를 정하고,
// 두 번째 바이트의 허용 범위가 인코딩 종류에 따라 달라진다.
int findInvalidUtf8Line(const std::string& text) {
    int line = 1;
    std::size_t i = 0;

    while (i < text.size()) {
        const unsigned char lead = static_cast<unsigned char>(text[i]);
        std::size_t extra = 0;         // 뒤따라야 하는 연속 바이트 수
        unsigned char secondLow = 0x80;   // 두 번째 바이트 허용 범위
        unsigned char secondHigh = 0xBF;

        if (lead < 0x80) {
            if (lead == '\n') {
                line++;
            }
            i++;
            continue;
        } else if (lead >= 0xC2 && lead <= 0xDF) {
            extra = 1;
        } else if (lead >= 0xE0 && lead <= 0xEF) {
            extra = 2;
            if (lead == 0xE0) {
                secondLow = 0xA0;   // 0x80~0x9F면 overlong
            } else if (lead == 0xED) {
                secondHigh = 0x9F;  // 0xA0 이상이면 서러게이트(U+D800~DFFF)
            }
        } else if (lead >= 0xF0 && lead <= 0xF4) {
            extra = 3;
            if (lead == 0xF0) {
                secondLow = 0x90;   // 0x80~0x8F면 overlong
            } else if (lead == 0xF4) {
                secondHigh = 0x8F;  // 0x90 이상이면 U+10FFFF 초과
            }
        } else {
            // 0x80~0xC1(잘못된 연속 바이트, overlong 2바이트)과 0xF5 이상
            return line;
        }

        for (std::size_t k = 1; k <= extra; k++) {
            if (i + k >= text.size()) {
                return line;  // 시퀀스가 중간에 끊김
            }

            const unsigned char next = static_cast<unsigned char>(text[i + k]);
            const unsigned char low = (k == 1) ? secondLow : 0x80;
            const unsigned char high = (k == 1) ? secondHigh : 0xBF;

            if (next < low || next > high) {
                return line;
            }
        }

        i += extra + 1;
    }

    return 0;
}
