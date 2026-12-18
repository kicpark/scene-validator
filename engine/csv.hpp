#pragma once

#include <iosfwd>
#include <string>
#include <vector>

#include "scene.hpp"

// CSV 형식 오류의 종류. 영어 문구와 무관한 고정 코드다.
enum class CsvErrorCode {
    FileEmpty,
    QuotesNotSupported,
    InvalidHeader,
    InvalidColumnCount,
    EmptyName,
    ScaleNotANumber,
    ReadFailed,
    InvalidUtf8
};

// CSV 형식 오류 하나의 정보
struct CsvError {
    CsvErrorCode code = CsvErrorCode::FileEmpty;
    int line = 0;         // 오류가 있는 줄 번호 (1부터). 0이면 특정 줄이 없음
    std::string message;  // 줄 번호 접두사가 없는 영어 문구
};

// 오류 코드의 고정 이름 ("FILE_EMPTY" 등)
const char* csvErrorCodeName(CsvErrorCode code);

// "name,scale" 형식의 한 줄을 SceneObject로 바꾼다.
// 실패하면 false를 반환하고 error에 이유를 담는다.
bool parseCsvLine(const std::string& line, SceneObject& object, std::string& error);

// CSV 전체를 읽어 objects에 담는다. 형식 오류가 하나라도 있으면 false를 반환한다.
// 이 함수는 읽기만 하고 이름과 scale이 정상인지는 검사하지 않는다.
// 따옴표로 감싼 값은 지원하지 않으므로 따옴표(")가 있으면 형식 오류다.
bool loadSceneCsv(std::istream& input, std::vector<SceneObject>& objects, std::string& error);

// loadSceneCsv와 같지만 오류를 코드, 줄 번호, 문구로 나누어 돌려준다.
// 읽은 오브젝트에는 실제 파일 줄 번호(line)와 원본 scale 문자열(scaleText)이 담긴다.
bool loadSceneCsvDetailed(std::istream& input, std::vector<SceneObject>& objects, CsvError& error);

// text가 올바른 UTF-8이면 0을 반환한다.
// 아니면 첫 번째 잘못된 바이트가 있는 줄 번호(1부터, '\n' 기준)를 반환한다.
int findInvalidUtf8Line(const std::string& text);
