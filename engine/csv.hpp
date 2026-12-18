#pragma once

#include <iosfwd>
#include <string>
#include <vector>

#include "scene.hpp"

// "name,scale" 형식의 한 줄을 SceneObject로 바꾼다.
// 실패하면 false를 반환하고 error에 이유를 담는다.
bool parseCsvLine(const std::string& line, SceneObject& object, std::string& error);

// CSV 전체를 읽어 objects에 담는다. 형식 오류가 하나라도 있으면 false를 반환한다.
// 이 함수는 읽기만 하고 이름과 scale이 정상인지는 검사하지 않는다.
// 따옴표로 감싼 값은 지원하지 않으므로 따옴표(")가 있으면 형식 오류다.
bool loadSceneCsv(std::istream& input, std::vector<SceneObject>& objects, std::string& error);
