#pragma once

#include <iosfwd>
#include <string>
#include <vector>

#include "scene.hpp"

// scale이 유한한 숫자(NaN, 무한대 아님)이면서 0보다 큰지 검사한다.
bool isValidScale(double scale);

// 오브젝트마다 오류 이유 목록을 만든다.
// 결과의 i번째 목록은 objects[i]의 오류이며, 목록이 비어 있으면 정상이다.
std::vector<std::vector<std::string>> findErrors(const std::vector<SceneObject>& objects);

// 오브젝트를 검사해 결과를 out에 출력한다. 모두 정상이면 0, 오류가 있으면 1을 반환한다.
// Error 개수는 오류 이유의 수가 아니라 오류가 있는 오브젝트의 수다.
int validateScene(const std::vector<SceneObject>& objects, std::ostream& out);
