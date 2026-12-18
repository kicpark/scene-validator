#pragma once

#include <iosfwd>
#include <string>

// JSON 문자열 안에 넣을 수 있도록 특수문자를 이스케이프한다. 바깥 따옴표는 붙이지 않는다.
std::string escapeJsonString(const std::string& text);

// in 전체를 CSV로 읽어 검증하고, 결과를 UTF-8 JSON으로 out에 출력한다.
// out에는 JSON 외에 아무것도 쓰지 않는다.
// 반환값(종료 코드): 0 = ok, 1 = validation_error, 2 = input_error
int runJsonMode(std::istream& in, std::ostream& out);
