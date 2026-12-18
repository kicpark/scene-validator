#pragma once

#include <string>

// 검사할 3D 오브젝트 하나의 정보
struct SceneObject {
    std::string name;
    double scale = 0.0;
    int line = 0;           // CSV 파일의 실제 줄 번호 (1부터). 내장 데이터는 0
    std::string scaleText;  // 앞뒤 공백을 제거한 원본 scale 문자열
};
