# Scene Validator

3D 오브젝트의 설정 오류(이름, 중복, scale)를 검사하는 C++17 콘솔 프로그램입니다. 현재 버전은 **v0.5**입니다. v0.5는 `main.cpp` 하나에 있던 코드를 역할별 파일로 나눈 리팩터링이며, 검증 정책과 종료 코드는 v0.4와 같습니다.

## 1. 프로젝트 소개 및 개발 목적

- 3D 오브젝트의 설정 오류를 자동으로 검사합니다.
- AI 코딩 에이전트를 활용한 소프트웨어 개발 방식을 학습합니다.

## 2. 주요 기능

- **이름 검사**: `SM_`으로 시작하고, 뒤에 ASCII 영문자, 숫자, 밑줄(`_`)이 1개 이상 있어야 합니다. 대소문자를 구분합니다.
- **중복 검사**: 같은 이름을 가진 **모든** 오브젝트를 오류로 판정합니다.
- **scale 검사**: 유한한 숫자이면서 0보다 커야 합니다. `NaN`과 무한대는 오류입니다.
- **오류 보고**: 오류 이유를 각각 출력하고, `Error` 개수는 오브젝트 기준으로 셉니다.
- **CSV 입력**: 파일을 읽어 검사합니다. 인자가 없으면 내장 데이터를 검사합니다.
- **Self-test**: `--self-test`로 내장 테스트를 실행합니다.

## 3. 기술 스택 및 프로젝트 구조

| 구분 | 내용 |
|---|---|
| 언어 | C++17 (표준 라이브러리만 사용) |
| 컴파일러 | MSVC (`cl.exe`), 검증 환경은 Visual Studio 2019 (14.29, x64) |
| 운영체제 | Windows |
| 도구 | VS Code, GitHub, Claude Code |

```text
scene-validator/
├── engine/                   # C++ 검증 엔진 소스
│   ├── main.cpp              # 명령줄 인자 처리, 내장 데이터, 실행 흐름
│   ├── scene.hpp             # 공통 데이터 구조 (SceneObject)
│   ├── csv.hpp / csv.cpp     # CSV 읽기 및 파싱
│   ├── validator.hpp / .cpp  # 검증 규칙과 결과 출력
│   ├── json_output.hpp / .cpp # JSON 출력 (--json -)
│   ├── tests.hpp / tests.cpp # Self-test
│   └── tests/test_json_cli.py # JSON 출력 실행 테스트 (Python 표준 라이브러리)
├── scene.csv                 # CSV 입력 예시
├── README.md
├── CLAUDE.MD                 # 프로젝트 개발 규칙
├── .gitattributes
├── .gitignore
├── scripts/
│   └── check-build.cmd       # 빌드 + self-test 스크립트
└── .claude/
    ├── settings.json         # Hook 설정
    ├── skills/
    │   └── cpp-review/SKILL.md
    └── agents/
        ├── developer.md
        ├── reviewer.md
        └── tester.md
```

`.hpp` 헤더 파일에는 다른 파일에서 사용할 선언을, `.cpp` 소스 파일에는 실제 구현을 둡니다. 화살표는 "왼쪽 파일이 오른쪽 헤더를 포함한다"는 뜻입니다.

```text
engine/main.cpp      -> scene.hpp, csv.hpp, validator.hpp, json_output.hpp, tests.hpp
engine/json_output.cpp -> json_output.hpp, csv.hpp, validator.hpp
engine/csv.cpp       -> csv.hpp
engine/validator.cpp -> validator.hpp
engine/tests.cpp     -> tests.hpp, scene.hpp, csv.hpp, validator.hpp
engine/csv.hpp       -> scene.hpp
engine/validator.hpp -> scene.hpp
```

## 4. 빌드 및 실행 방법

**x64 Native Tools Command Prompt for VS**를 열고 저장소 폴더에서 실행합니다.

```bat
if not exist build mkdir build
cl /std:c++17 /EHsc /W4 /utf-8 /nologo engine\main.cpp engine\csv.cpp engine\validator.cpp engine\json_output.cpp engine\tests.cpp /Fo:build\ /Fe:build\scene-validator.exe
```

소스 파일 5개를 모두 지정해야 합니다. 헤더(`.hpp`)는 `#include`로 포함되므로 명령에 적지 않습니다. `/utf-8`은 한글 주석이 있는 소스를 UTF-8로 읽게 합니다.

```bat
:: 내장 데이터 검사
build\scene-validator.exe

:: CSV 파일 검사
build\scene-validator.exe scene.csv

:: Self-test
build\scene-validator.exe --self-test
```

빌드와 self-test를 한 번에 실행하려면 다음 스크립트를 사용합니다. `cl.exe`를 찾을 수 있는 환경이어야 합니다.

```bat
scripts\check-build.cmd
```

이 스크립트는 디버깅 정보(`/Zi`)를 포함해 `build\scene-validator.exe`를 만들고 self-test를 실행합니다.

### VS Code에서 빌드 및 디버깅

`.vscode/` 폴더는 `.gitignore`에 있어 **git에 포함되지 않습니다**. 저장소를 새로 받았다면 아래 내용을 직접 설정해야 합니다.

- `tasks.json`: `build: scene-validator` 작업이 `cmd.exe /c scripts\check-build.cmd`를 실행합니다.
- `launch.json`: `preLaunchTask`로 위 작업을 실행한 뒤 `build/scene-validator.exe`를 디버깅합니다.

`cl.exe`를 찾을 수 있도록 **x64 Native Tools Command Prompt for VS**에서 `code .`로 VS Code를 실행합니다. `Ctrl+Shift+B`로 빌드합니다. 디버깅은 실행 및 디버그 화면에서 **`Debug scene-validator`** 구성을 선택한 뒤 `F5`를 누릅니다.

### JSON 출력 (`--json -`)

CSV를 표준 입력(stdin)으로 받아 표준 출력(stdout)에 UTF-8 JSON만 출력합니다. 다른 프로그램(GUI 등)이 결과를 읽기 위한 기능이며, `--json` 안내는 기존 usage 출력에 없습니다.

```bat
type scene.csv | build\scene-validator.exe --json -
```

```json
{
  "schema_version": 1,
  "engine_version": "0.6",
  "status": "validation_error",
  "summary": { "total": 1, "valid": 0, "error": 1 },
  "objects": [
    { "line": 3, "name": "SM_Tree", "scale": "0.0", "errors": ["INVALID_SCALE"] }
  ]
}
```

`scale`은 항상 원본 문자열이고, `line`은 CSV 파일의 실제 줄 번호입니다. 입력 형식 오류일 때는 `summary`, `objects` 대신 `"error": {"code": "...", "line": N}`을 출력합니다(줄이 없으면 `null`).

| status | 종료 코드 | 의미 |
|---|:---:|---|
| `ok` | 0 | 모든 오브젝트 정상 |
| `validation_error` | 1 | 검증 오류가 있음 |
| `input_error` | 2 | 입력 형식 오류 (잘못된 인자는 JSON 없이 stderr 안내와 종료 코드 2) |

| 구분 | 오류 코드 |
|---|---|
| 검증 오류 (`errors`) | `INVALID_NAME`, `DUPLICATE_NAME`, `INVALID_SCALE` |
| 입력 오류 (`error.code`) | `FILE_EMPTY`, `QUOTES_NOT_SUPPORTED`, `INVALID_HEADER`, `INVALID_COLUMN_COUNT`, `EMPTY_NAME`, `SCALE_NOT_A_NUMBER`, `READ_FAILED`, `INVALID_UTF8` |

Python 실행 테스트: `.venv\Scripts\python.exe -I engine\tests\test_json_cli.py`

## 5. CSV 입력 예시 및 실행 결과

### 예시 1: 저장소의 `scene.csv`

```csv
name,scale
SM_Car,1.0
SM_Tree,0.0
SM_Rock,-2.0
SM_House,2.5
SM_Lamp,0.5
```

```text
Scene Validator v0.5

Object: SM_Car (scale: 1)
PASS: Valid object

Object: SM_Tree (scale: 0)
ERROR: Invalid scale

Object: SM_Rock (scale: -2)
ERROR: Invalid scale

Object: SM_House (scale: 2.5)
PASS: Valid object

Object: SM_Lamp (scale: 0.5)
PASS: Valid object

Total: 5
Valid: 3
Error: 2
```

### 예시 2: 중복 이름과 여러 오류

```csv
name,scale
SM_Car,1.0
SM_Car,2.0
Tree,0
```

```text
Scene Validator v0.5

Object: SM_Car (scale: 1)
ERROR: Duplicate name

Object: SM_Car (scale: 2)
ERROR: Duplicate name

Object: Tree (scale: 0)
ERROR: Invalid name
ERROR: Invalid scale

Total: 3
Valid: 0
Error: 3
```

오류 이유는 4개지만 오류가 있는 오브젝트는 3개이므로 `Error: 3`입니다.

### 예시 3: 따옴표가 있는 입력

```csv
name,scale
"SM_Car",1.0
```

```text
CSV error: line 2: quotes (") are not supported
```

## 6. 종료 코드 규칙

| 코드 | 의미 |
|:---:|---|
| `0` | 모든 오브젝트 정상, 또는 self-test 전체 통과 |
| `1` | 검증 오류가 있음, 또는 self-test 실패 |
| `2` | 잘못된 인자, 파일 열기 실패, CSV 형식 오류 |

내장 데이터와 `scene.csv`에는 의도적으로 잘못된 값이 있으므로 종료 코드가 `1`입니다.

## 7. AI 기반 개발 환경

### CLAUDE.md

[`CLAUDE.MD`](CLAUDE.MD)에 프로젝트 규칙을 정의합니다.

- 구현 전에 변경 계획을 설명하고, 승인받은 범위만 수정합니다.
- 외부 라이브러리는 승인 없이 추가하지 않습니다.
- 코드 수정 후 컴파일하고, 실행하지 않은 테스트는 성공으로 보고하지 않습니다.
- 승인 없이 Commit이나 Push를 하지 않습니다.

### Skills

| Skill | 역할 | 호출 |
|---|---|---|
| [`cpp-review`](.claude/skills/cpp-review/SKILL.md) | 정확성, 메모리 안전성, 코드 품질, 테스트 관점의 C++ 코드 검토 | 사용자가 `/cpp-review`로 직접 호출 |

### Hooks

[`.claude/settings.json`](.claude/settings.json)의 `PostToolUse` Hook은 Claude Code가 `Edit` 또는 `Write` 도구를 사용한 뒤 [`scripts/check-build.cmd`](scripts/check-build.cmd)를 실행하도록 설정되어 있습니다.

1. `cl.exe`를 확인합니다.
2. `build/`에 소스 파일 5개(`engine/main.cpp`, `engine/csv.cpp`, `engine/validator.cpp`, `engine/json_output.cpp`, `engine/tests.cpp`)를 컴파일합니다.
3. `--self-test`를 실행합니다.
4. 실패하면 종료 코드 `2`를, 성공하면 통과 메시지를 반환합니다.

### Subagents

| Subagent | 역할 | 도구 |
|---|---|---|
| [`developer`](.claude/agents/developer.md) | 승인된 범위의 C++17 구현 | Read, Grep, Glob, Edit, Write, Bash, PowerShell |
| [`reviewer`](.claude/agents/reviewer.md) | 읽기 전용 코드 검토 | Read, Grep, Glob |
| [`tester`](.claude/agents/tester.md) | 저장소 밖에서 컴파일 및 실행 검증 | Read, Grep, Glob, Bash, PowerShell |

세 Subagent 모두 `model: inherit` 설정을 사용합니다. `reviewer`는 도구 제한으로 파일을 수정할 수 없고, `tester`의 수정 금지는 지침으로 정해져 있습니다.

## 8. Agent Orchestration 개발 흐름

### v0.4

v0.4 개발에서 구성한 절차입니다. 점선은 조건을 만족할 때만 실행하는 경로입니다.

```mermaid
flowchart TD
    A["사용자: 요구사항 승인"] --> B["메인 에이전트: 요구사항 정리"]
    B -->|작업 위임| C["developer: 구현"]
    C --> D["메인 에이전트: Hook 결과 확인"]
    D -->|병렬 위임| E["reviewer: 코드 검토"]
    D -->|병렬 위임| F["tester: 컴파일 및 실행 검증"]
    E --> G["메인 에이전트: 결과 취합"]
    F --> G
    G --> H{"수정이 필요한가?"}
    H -->|아니오| I["최종 보고"]
    H -.->|"예 (최대 2회)"| J["developer: 수정"]
    J -.->|재검증| D
```

v0.4에서 실제로 수행한 내용은 다음과 같습니다.

- **작업 위임**: 메인 에이전트가 구현, 검토, 테스트를 각 Subagent에게 맡겼습니다.
- **순차 실행**: `developer`의 구현이 끝난 뒤 검증을 시작했습니다.
- **병렬 실행**: `reviewer`와 `tester`를 동시에 실행했습니다.
- **수정 반복**: 수정이 필요한 결함이 없어 **0회**였습니다. 점선 경로는 구성만 했고 실행하지 않았습니다.
- **Hook 확인**: 구현 당시 `developer`는 Hook 통과 메시지를 확인하지 못했습니다. 빌드와 self-test 결과는 `tester`가 별도로 확인했습니다.

### v0.5

v0.5에서 실제로 진행한 흐름입니다. 작업 위임과 결과 취합은 모두 메인 에이전트가 담당했습니다.

```mermaid
flowchart TD
    A["사용자: 리팩터링 계획 승인"] --> B["메인 에이전트: 작업 위임"]
    B --> C["developer: 구현"]
    C --> D["메인 에이전트: 확인"]
    D -->|병렬 위임| E["reviewer: 코드 검토"]
    D -->|병렬 위임| F["tester: 컴파일 및 실행 검증"]
    E --> G["메인 에이전트: 결과 취합"]
    F --> G
    G -->|"1회차 위임"| H["developer: 후속 수정"]
    H --> I["메인 에이전트: 재확인 위임"]
    I --> J["reviewer: README 재확인"]
    J --> K["메인 에이전트: 재확인 결과 취합"]
    K -->|"2회차 위임"| L["developer: 흐름도 수정"]
```

- **1회차 수정**: README에 검증 결과를 반영했습니다. 로컬 `launch.json`에 자동 추가된 구성(`C/C++ Runner: Debug Session`)은 제거를 시도했지만 저장 후 **다시 생겨** 남아 있습니다. 디버깅할 때는 `Debug scene-validator` 구성을 선택합니다.
- **2회차 수정**: `reviewer`의 README 재확인에서 나온 흐름도 오류(심각도 낮음)를 수정했습니다. 이 수정 뒤에는 별도의 재검토를 하지 않았습니다.
- **소스 코드**: 결함이 없어 소스 코드는 후속 수정하지 않았습니다.
- **수정 반복**: **2회**입니다(최대 2회).

## 9. 테스트 및 검증 결과

### v0.5

`reviewer`와 `tester`가 확인한 결과입니다. 컴파일 환경은 MSVC 14.29 x64이며, `/std:c++17 /EHsc /W4 /utf-8`로 `.cpp` 파일 4개를 컴파일했습니다.

| 항목 | 결과 |
|---|---|
| 컴파일 오류 / 경고 | 0 / 0 |
| Self-test | **46개 통과** (10 + 20 + 16) |
| Self-test의 v0.4 원본 대비 | 출력 동일, 테스트 데이터 동일 |
| v0.4 대비 실행 시나리오 34개 | 버전 줄 외 stdout, stderr, 종료 코드 동일 |
| 헤더 4개를 각각 단독으로 include | 컴파일 성공 |
| `check-build.cmd` (저장소 사본) | 정상 `0`, 컴파일 오류 / 테스트 실패 / `cl` 없음은 각각 `2` |
| `tasks.json`의 명령 (사본에서 실행) | 성공 |
| README의 `cl` 빌드 명령 | 성공 |

다음 항목은 **실행하지 않았습니다**.

- VS Code GUI의 `Ctrl+Shift+B`
- `F5` 디버깅
- 문제 패널 표시
- 파일을 읽는 도중의 I/O 장애

### v0.4

아래는 파일을 분리하기 전인 **v0.4의 기록**입니다. v0.4를 `/std:c++17 /EHsc /W4`로 컴파일하고 검증한 결과입니다.

| 항목 | 결과 |
|---|---|
| 컴파일 오류 | 0 |
| 컴파일 경고 | 0 |
| Self-test | **46개 통과**, 실패 0 |

| Self-test 구분 | 개수 |
|---|---:|
| scale 검사 | 10 |
| CSV 읽기 | 20 |
| 이름 규칙 및 중복 검사 | 12 |
| 따옴표 처리 | 4 |
| **합계** | **46** |

`tester`는 self-test 외에도 실행 시나리오를 확인했습니다.

- 정상 CSV의 종료 코드 `0`
- 잘못된 이름, 중복 이름, 잘못된 scale의 종료 코드 `1`
- 없는 파일, 잘못된 CSV 형식, 따옴표, 잘못된 인자의 종료 코드 `2`
- 내장 데이터와 `scene.csv`의 출력 일치

파일을 읽는 도중의 I/O 장애 상황은 테스트하지 않았습니다.

## 10. 지원하는 CSV 형식과 현재 기능 범위

### 지원하는 형식

- 첫 줄은 `name,scale` 헤더여야 합니다.
- 데이터는 한 줄에 `name,scale` 2개 열입니다.
- 데이터 값 앞뒤의 공백과 탭은 제거합니다.
- UTF-8 BOM, CRLF 줄바꿈, 빈 줄을 허용합니다.
- 헤더만 있는 파일은 `Total: 0`, 종료 코드 `0`입니다.

### 형식 오류로 처리하는 입력

- 빈 파일, 잘못된 헤더 (`name, scale`처럼 쉼표 뒤에 공백이 있는 헤더 포함)
- 열이 2개가 아닌 줄 (끝에 붙은 쉼표 포함)
- 빈 이름
- 숫자가 아니거나 `double` 범위를 벗어난 scale
- 따옴표(`"`)가 있는 줄

형식 오류가 하나라도 있으면 검증 결과를 출력하지 않고 종료합니다.

### 현재 기능 범위와 제한

- 검사 항목은 이름, 이름 중복, scale입니다.
- 따옴표로 감싼 값과 값 안의 쉼표는 지원하지 않습니다.
- scale은 `std::stod`로 변환하므로 `0x10` 같은 16진수 표기도 숫자(16)로 받아들입니다.
- 한 번에 CSV 파일 하나를 검사합니다.
