#pragma once

#include <iosfwd>
#include <string>
#include <vector>

#include "scene.hpp"

// 검증 오류의 종류. 영어 문구가 바뀌어도 변하지 않는 고정 코드다.
enum class ErrorCode { InvalidName, DuplicateName, InvalidScale };

// 오류 코드의 영어 설명 ("Invalid name" 등). 텍스트 출력에 사용한다.
const char* errorMessage(ErrorCode code);

// 오류 코드의 고정 이름 ("INVALID_NAME" 등). JSON 출력에 사용한다.
const char* errorCodeName(ErrorCode code);

// scale이 유한한 숫자(NaN, 무한대 아님)이면서 0보다 큰지 검사한다.
bool isValidScale(double scale);

// 오브젝트마다 오류 코드 목록을 만든다. 검증 규칙의 유일한 구현이다.
// 결과의 i번째 목록은 objects[i]의 오류(이름, 중복, scale 순서)이며, 비어 있으면 정상이다.
std::vector<std::vector<ErrorCode>> findErrorCodes(const std::vector<SceneObject>& objects);

// findErrorCodes의 결과를 영어 오류 이유 문자열로 바꾼 목록을 만든다.
// 결과의 i번째 목록은 objects[i]의 오류이며, 목록이 비어 있으면 정상이다.
std::vector<std::vector<std::string>> findErrors(const std::vector<SceneObject>& objects);

// 오브젝트를 검사해 결과를 out에 출력한다. 모두 정상이면 0, 오류가 있으면 1을 반환한다.
// Error 개수는 오류 이유의 수가 아니라 오류가 있는 오브젝트의 수다.
int validateScene(const std::vector<SceneObject>& objects, std::ostream& out);
