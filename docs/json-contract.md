# 엔진 JSON 계약 (`--json -`)

GUI(Python)와 C++ 엔진은 이 문서의 형식으로만 데이터를 주고받습니다. 판정(이름, 중복, scale)은 **엔진만** 하고, GUI는 결과를 표시합니다.

## 호출 방법

CSV를 표준 입력(stdin)으로 받아 표준 출력(stdout)에 UTF-8 JSON만 출력합니다.

```bat
type scene.csv | build\scene-validator.exe --json -
```

`--json -`는 stdin 전용입니다. 파일 경로를 함께 주면 사용법 안내와 종료 코드 `2`가 나옵니다.

## 응답 예시

```json
{
  "schema_version": 1,
  "engine_version": "0.6.0",
  "status": "validation_error",
  "summary": { "total": 1, "valid": 0, "error": 1 },
  "objects": [
    { "line": 3, "name": "SM_Tree", "scale": "0.0", "errors": ["INVALID_SCALE"] }
  ]
}
```

- `schema_version`: **JSON 형식의 버전**입니다. 형식이 호환되지 않게 바뀔 때만 올립니다. 현재 `1`입니다.
- `engine_version`: **제품 버전**입니다. 단일 출처는 `engine/version.hpp`이고, GUI의 `gui/__init__.py`와 일치하는지 `gui/tests/test_version_consistency.py`가 검사합니다.
- `scale`은 항상 원본 문자열이고, `line`은 CSV 파일의 실제 줄 번호입니다.
- 입력 형식 오류일 때는 `summary`, `objects` 대신 `"error": {"code": "...", "line": N}`을 출력합니다(줄이 없으면 `null`).

## status와 종료 코드

| status | 종료 코드 | 의미 |
|---|:---:|---|
| `ok` | 0 | 모든 오브젝트 정상 |
| `validation_error` | 1 | 검증 오류가 있음 |
| `input_error` | 2 | 입력 형식 오류 (잘못된 인자는 JSON 없이 stderr 안내와 종료 코드 2) |

종료 코드 0, 1, 2는 모두 **정상 응답**입니다. GUI는 이를 "엔진 실행 실패"나 "시간 초과"와 구분합니다.

## 오류 코드

| 구분 | 오류 코드 |
|---|---|
| 검증 오류 (`errors`) | `INVALID_NAME`, `DUPLICATE_NAME`, `INVALID_SCALE` |
| 입력 오류 (`error.code`) | `FILE_EMPTY`, `QUOTES_NOT_SUPPORTED`, `INVALID_HEADER`, `INVALID_COLUMN_COUNT`, `EMPTY_NAME`, `SCALE_NOT_A_NUMBER`, `READ_FAILED`, `INVALID_UTF8` |

## 검증 규칙

- **이름**: `SM_`으로 시작하고 뒤에 ASCII 영문자, 숫자, 밑줄이 1개 이상. 대소문자 구분.
- **중복**: 같은 이름을 가진 **모든** 오브젝트가 오류입니다.
- **scale**: 유한한 숫자이고 0보다 커야 합니다. `NaN`과 무한대는 오류입니다. (`std::stod`로 변환하므로 `0x10` 같은 16진수도 숫자로 받아들입니다.)
- 오류 이유가 여러 개여도 `error` 개수는 오브젝트 기준입니다.

## 지원하는 CSV 형식

- 첫 줄은 `name,scale` 헤더, 데이터는 한 줄에 2개 열입니다.
- 값 앞뒤의 공백과 탭은 제거합니다. UTF-8 BOM, CRLF 줄바꿈, 빈 줄을 허용합니다.
- 헤더만 있는 파일은 `total: 0`, 종료 코드 `0`입니다.
- **입력 오류로 처리**: 빈 파일, 잘못된 헤더(`name, scale`처럼 쉼표 뒤 공백 포함), 열이 2개가 아닌 줄, 빈 이름, 숫자가 아니거나 범위를 벗어난 scale, 따옴표(`"`)가 있는 줄, 잘못된 UTF-8. 하나라도 있으면 검증 결과 없이 종료합니다.
- **지원하지 않음**: 따옴표로 감싼 값, 값 안의 쉼표.

## 테스트

- 엔진 내장 테스트: `build\scene-validator.exe --self-test`
- JSON 실행 테스트: `.venv\Scripts\python.exe -I engine\tests\test_json_cli.py`
