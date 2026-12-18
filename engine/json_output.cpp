#include "json_output.hpp"

#include <cstddef>
#include <istream>
#include <ostream>
#include <sstream>
#include <vector>

#include "csv.hpp"
#include "scene.hpp"
#include "validator.hpp"

namespace {

const char* const kEngineVersion = "0.6";

// 모든 JSON 출력이 공통으로 시작하는 부분
void writeHeader(std::ostream& out, const char* status) {
    out << "{\n";
    out << "  \"schema_version\": 1,\n";
    out << "  \"engine_version\": \"" << kEngineVersion << "\",\n";
    out << "  \"status\": \"" << status << "\",\n";
}

// 입력 형식 오류를 출력한다. 항상 종료 코드 2를 반환한다.
int writeInputError(std::ostream& out, const CsvError& error) {
    writeHeader(out, "input_error");
    out << "  \"error\": {\n";
    out << "    \"code\": \"" << csvErrorCodeName(error.code) << "\",\n";

    if (error.line > 0) {
        out << "    \"line\": " << error.line << "\n";
    } else {
        out << "    \"line\": null\n";
    }

    out << "  }\n";
    out << "}\n";
    return 2;
}

}  // namespace

std::string escapeJsonString(const std::string& text) {
    const char* const hex = "0123456789abcdef";
    std::string result;

    for (const char c : text) {
        const unsigned char byte = static_cast<unsigned char>(c);

        switch (c) {
            case '"': result += "\\\""; break;
            case '\\': result += "\\\\"; break;
            case '\b': result += "\\b"; break;
            case '\f': result += "\\f"; break;
            case '\n': result += "\\n"; break;
            case '\r': result += "\\r"; break;
            case '\t': result += "\\t"; break;
            default:
                if (byte < 0x20) {
                    result += "\\u00";
                    result += hex[byte >> 4];
                    result += hex[byte & 0x0F];
                } else {
                    result += c;  // 유효한 UTF-8 바이트는 그대로 둔다.
                }
        }
    }

    return result;
}

int runJsonMode(std::istream& in, std::ostream& out) {
    // 입력 전체를 조각(버퍼)씩 읽는다. 끝에 도달하면 read가 eof/fail을 세우는 것은 정상이고,
    // 읽기 장애일 때만 bad()가 true가 된다.
    std::string text;
    char buffer[4096];

    while (in.read(buffer, sizeof(buffer)) || in.gcount() > 0) {
        text.append(buffer, static_cast<std::size_t>(in.gcount()));
    }

    CsvError error;

    if (in.bad()) {
        error.code = CsvErrorCode::ReadFailed;
        return writeInputError(out, error);
    }

    // CSV를 해석하기 전에 UTF-8부터 확인한다.
    const int badLine = findInvalidUtf8Line(text);

    if (badLine > 0) {
        error.code = CsvErrorCode::InvalidUtf8;
        error.line = badLine;
        return writeInputError(out, error);
    }

    std::istringstream csvInput(text);
    std::vector<SceneObject> objects;

    if (!loadSceneCsvDetailed(csvInput, objects, error)) {
        return writeInputError(out, error);
    }

    const std::vector<std::vector<ErrorCode>> allErrors = findErrorCodes(objects);
    int errorCount = 0;

    for (const std::vector<ErrorCode>& codes : allErrors) {
        if (!codes.empty()) {
            errorCount++;
        }
    }

    const int total = static_cast<int>(objects.size());
    const int exitCode = errorCount == 0 ? 0 : 1;

    writeHeader(out, exitCode == 0 ? "ok" : "validation_error");
    out << "  \"summary\": {\n";
    out << "    \"total\": " << total << ",\n";
    out << "    \"valid\": " << total - errorCount << ",\n";
    out << "    \"error\": " << errorCount << "\n";
    out << "  },\n";

    if (objects.empty()) {
        out << "  \"objects\": []\n";
    } else {
        out << "  \"objects\": [\n";

        for (std::size_t i = 0; i < objects.size(); i++) {
            out << "    {\n";
            out << "      \"line\": " << objects[i].line << ",\n";
            out << "      \"name\": \"" << escapeJsonString(objects[i].name) << "\",\n";
            out << "      \"scale\": \"" << escapeJsonString(objects[i].scaleText) << "\",\n";
            out << "      \"errors\": [";

            for (std::size_t k = 0; k < allErrors[i].size(); k++) {
                if (k > 0) {
                    out << ", ";
                }
                out << "\"" << errorCodeName(allErrors[i][k]) << "\"";
            }

            out << "]\n";
            out << "    }" << (i + 1 < objects.size() ? "," : "") << "\n";
        }

        out << "  ]\n";
    }

    out << "}\n";
    return exitCode;
}
