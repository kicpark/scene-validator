# Scene Validator

**v0.6.0** · C++17 engine + PySide6 desktop app · Windows 10 64-bit (tested on 22H2 only)

![Scene Validator main window](docs/images/main-window.png)

## English summary

Scene Validator checks the settings of 3D objects listed in a CSV file (`name,scale`) and shows the problems to non-programmer 3D artists in a desktop app.

- **Rules**: names must match `SM_` + ASCII letters/digits/underscore; every object sharing a duplicate name is an error; scale must be a finite number greater than 0.
- **Architecture**: a C++17 command-line engine does all validation and prints JSON (`--json -`). A PySide6 GUI runs the engine as a subprocess, never re-implements the rules, and only displays the result (see [JSON contract](docs/json-contract.md), in Korean).
- **Packaging**: a PyInstaller one-folder build, shipped as `SceneValidator-v0.6.0-Windows-x64.zip` (about 23 MB). No Python or Visual Studio is needed to run it (verified by static dependency analysis and by running it from a clean folder; **not** yet verified on a clean Windows PC).
- **AI-assisted development**: built with Claude Code using role-specific subagents (developer, gui-developer, reviewer, tester), a project rules file, review skills and a file-type-aware verification hook. See [AI orchestration](docs/ai-orchestration.md).
- **Measured** (packaged app, Ryzen 7 3700X, 5 runs, noisy PC): 50,000 rows ≈ 0.91 s, 100,000 rows ≈ 1.74 s (median, total time). Details and conditions in [performance](docs/performance.md).
- **Status**: internal demo. No project license has been chosen yet. The executable is unsigned. Items that were not verified are listed in section 10 of the Korean body. The README body below is in Korean.

---

## 1. 프로젝트 소개

3D 오브젝트의 설정 오류(이름, 중복, scale)를 CSV에서 찾아 주는 도구입니다. 두 가지 목적이 있습니다.

1. 3D 아티스트가 프로그래밍 지식 없이 **더블클릭만으로** 오브젝트 설정 오류를 확인한다.
2. AI 코딩 에이전트를 활용한 소프트웨어 개발 방식을 학습한다.

개발자는 C++ 초보자이고, 문서와 설명은 한국어를 기본으로 합니다.

## 2. 해결하려는 문제

3D 작업 파일의 오브젝트 이름 규칙 위반, 같은 이름의 중복, 0 이하 또는 잘못된 scale 값은 사람이 눈으로 찾기 어렵고, 뒤 공정에서 문제를 일으킵니다. 이 도구는 목록을 한 번에 검사해 **어느 줄이 왜 틀렸는지, 어떻게 고치면 되는지**를 한국어로 보여 줍니다.

## 3. 화면과 시연

![결과 화면: 예제 02 검사 결과](docs/images/main-window.png)

위 화면은 배포본(`SceneValidator.exe`)에서 예제 `02_invalid_scene.csv`를 검사한 결과입니다(전체 30, 정상 13, 오류 17).

> **시연 영상**: 추후 추가 예정입니다 (제작 후 이 위치에 링크를 넣습니다).

## 4. 주요 기능

**검증 규칙** (엔진이 판정)
- **이름**: `SM_`으로 시작하고 뒤에 ASCII 영문자, 숫자, 밑줄이 1개 이상. 대소문자를 구분합니다.
- **중복**: 같은 이름을 가진 **모든** 오브젝트를 오류로 판정합니다.
- **scale**: 유한한 숫자이고 0보다 커야 합니다.

**데스크톱 앱**
- 파일 선택, 드래그 앤 드롭, 명령줄 인자로 CSV 열기, 내장 예제 4종
- 요약 카드(전체/정상/오류/정상 비율), 상태별 필터, 이름 검색, 열 정렬
- 오류마다 원인, 해결 방법, 수정 예시를 담은 한글 상세 안내
- 검사는 별도 스레드에서 실행되어 화면이 멈추지 않으며, "검사 중" 상태에서 창을 닫아도 정상 종료됨(10장 참고)
- 결과를 CSV로 저장(전체 / 오류 항목만 / 현재 필터링된 결과). 원본 CSV는 읽기 전용으로만 엽니다.
- 처리되지 않은 예외가 나면 한글 안내창(기록 파일 위치를 표시)과 로컬 오류 기록 파일. 기록 파일에는 예외 메시지, CSV 내용, 절대 경로를 넣지 않음

## 5. 기술 스택과 선택 이유

| 구분 | 선택 | 이유 |
|---|---|---|
| 검증 엔진 | C++17, MSVC | 학습 목적(C++), 표준 라이브러리만으로 충분하고 단일 exe로 배포 가능 |
| GUI | Python 3.14 + PySide6 6.12.1 | 데스크톱 UI를 빠르게 만들 수 있고 Qt 위젯이 Windows에 맞음. LGPL 옵션 사용 |
| 엔진 연동 | 자식 프로세스 + JSON(stdin/stdout) | 엔진과 GUI를 독립적으로 테스트. 판정 로직이 한 곳에만 존재 |
| 배포 | PyInstaller (onedir, windowed) | 사용자가 Python 없이 압축만 풀어 실행 |
| 테스트 | C++ self-test, Python `unittest` | 별도 테스트 라이브러리 없이 표준 도구만 사용 |
| 개발 도구 | VS Code, Claude Code, GitHub | |

외부 라이브러리는 승인된 PySide6, PyInstaller뿐입니다.

## 6. 시스템 구조

```text
scene-validator/
├── engine/        C++ 엔진: csv, validator, json_output, version.hpp, self-test, JSON CLI 테스트
├── gui/           PySide6 앱과 테스트 (gui/tests)
├── packaging/     배포 구성: 사용방법, 서드파티 고지, 라이선스 원문
├── samples/       예제 CSV 4종
├── scripts/       빌드, 실행, 패키징, Hook 스크립트
├── docs/          JSON 계약, 성능, 트러블슈팅, AI 오케스트레이션
├── .claude/       Subagent, Skill, Hook 설정
├── SceneValidator.spec   PyInstaller 구성
├── requirements.txt, requirements-dev.txt   Python 의존성(PySide6, PyInstaller)
├── .gitattributes, .gitignore
└── CLAUDE.md      프로젝트 개발 규칙
```

```mermaid
flowchart LR
    U["사용자"] --> W["MainWindow (PySide6)"]
    W -->|"QThread 작업"| E["EngineClient"]
    E -->|"stdin: CSV 바이트"| X["scene-validator.exe (C++)"]
    X -->|"stdout: JSON, 종료 코드 0/1/2"| E
    E -->|"검증된 모델"| T["결과 표 / 상세 안내"]
    W --> S["CSV 저장 (별도 스레드)"]
```

## 7. C++ ↔ Python 데이터 흐름

1. 사용자가 CSV를 고르면 GUI는 파일을 **읽기 전용 바이트**로 읽습니다.
2. `EngineClient`가 엔진을 `shell=False`와 인자 리스트로 실행하고 CSV를 stdin으로 전달합니다. 시간 제한이 있습니다.
3. 엔진이 UTF-8 JSON(`schema_version`, `status`, `summary`, `objects`)을 stdout으로 내보냅니다.
4. Python이 필드, 자료형, `schema_version`, `status`와 종료 코드의 일치를 검증한 뒤 모델 객체로 바꿉니다. **종료 코드 0, 1, 2는 모두 정상 응답**이며, 실행 실패·시간 초과·잘못된 JSON과 구분합니다.
5. 화면은 엔진이 준 오류 코드를 한글 안내 문구로 바꿔 표시만 합니다. 이름·중복·scale을 Python에서 다시 판정하지 않습니다.

형식 상세: [docs/json-contract.md](docs/json-contract.md)

## 8. AI 에이전트 오케스트레이션

메인 에이전트가 계획을 세우고 사용자 승인을 받은 뒤, 구현은 `developer`(C++)와 `gui-developer`(Python)에게, 검토와 실행 검증은 `reviewer`(읽기 전용)와 `tester`에게 **병렬로** 맡겼습니다. 수정 반복은 최대 2회입니다. 에이전트의 보고는 사용자 승인이 아니며, 테스트 수나 해시 같은 주요 수치는 메인 에이전트가 직접 다시 실행해 확인했습니다. 독립 검증이 에이전트 보고의 오류(엔진 해시 불일치)를 실제로 잡았습니다. 테스트 합계 계산 오류는 메인 에이전트 자신의 실수를 사용자가 지적했고, 그 뒤 요약줄 인용 규칙을 만들었습니다.

자세한 흐름과 버전별 기록: [docs/ai-orchestration.md](docs/ai-orchestration.md)

## 9. Hook과 Skill

| 구성 | 내용 |
|---|---|
| `CLAUDE.md` | 개발·검증·학습·Git 규칙과 프로젝트 구조 |
| Hook | 편집 직후 `scripts/claude-hook.ps1`이 파일 종류별로 필요한 검증만 실행 |
| Skill `/cpp-review`, `/gui-review` | C++, Python 코드 검토 기준 |
| Skill `/verify-all` | 빌드, self-test, JSON 테스트, GUI 테스트, Git 상태를 한 번에 실행하고 요약줄을 원문 인용 |

**Hook의 분류** (판단 기록은 `build/hook.log`)

| 편집한 파일 | 실행하는 검증 |
|---|---|
| `engine/*.cpp, *.hpp` | 빌드 + self-test + JSON 인터페이스 테스트 |
| `gui/*.py` | 구문 검사 + 대응하는 테스트 모듈(대응 테스트가 없으면 구문 검사만) |
| `gui/tests/*.py` | 해당 테스트 모듈(또는 헬퍼는 구문 검사) |
| `samples/*.csv` | 예제 테스트 |
| 패키징 스크립트·`packaging/*` | 구문, 줄바꿈 형식, 버전 일치 테스트 (실제 패키징은 하지 않음) |
| `gui/__init__.py`, `engine/version.hpp` | 버전 일치 테스트 포함 |
| `.claude/settings.json` | JSON 문법 검사 |
| `*.md`, 문서 | 생략 |

종료 코드: 0 통과 또는 생략, 2 검증 실패(Claude에게 전달), 1 Hook 내부 문제(작업을 막지 않음). 단계별 제한 시간 합계가 Hook 전체 제한을 넘지 않도록 예산(180초)을 둡니다.

## 10. 테스트와 검증 결과

**실제로 실행한 결과** (2026-12-19, 이 PC, 로그 요약줄 기준)

| 검증 | 결과 |
|---|---|
| C++ 빌드 (`scripts\check-build.cmd`, `/W4`) | 컴파일 경고 0, self-test 108개 통과(10+20+16+62), 실패 0 |
| JSON 인터페이스 (`engine/tests/test_json_cli.py`) | `Ran 32 tests`, `OK` |
| GUI와 연동 (`gui/tests`) | `Ran 288 tests`, `OK (skipped=1)` (건너뛴 1개는 심볼릭 링크 권한 필요 테스트) |
| **합계** | 108 + 32 + 288 = **428개 실행, 427개 통과, 실패 0, skip 1** (로그 요약줄 기준) |
| 릴리스 엔진 (`/O2 /MT`) | self-test 4개 그룹 `Passed: 10 / 20 / 16 / 62`, `Failed: 0`, 의존 DLL은 `KERNEL32`뿐 (단계 8 시점) |
| 배포 ZIP | 52개 항목, `testzip` 이상 없음, SHA256 `5f9bcfdd…2a89`, 라이선스 6개 파일 |
| 배포본 독립 실행(저장소 밖, 한글+공백 경로) | 예제 4종 결과 일치(20/20/0, 30/13/17, 30/30/0, 입력 오류 5행), 엔진 누락 안내, 개발 경로·`.venv` 미사용 확인 |
| ZIP 내 개인 정보 검색 | 개발 경로·사용자명·이메일 0건 (Qt DLL에 Qt 빌드 서버 경로 문자열이 있음) |
| 배포본 정적 의존성 | 번들에 없는 의존 DLL은 모두 Windows 구성 요소(VC 런타임은 번들 포함) |
| 창 닫기 | 10만 행 "검사 중" 표시 상태에서 닫기 3회 중 2회, 이미 끝났을 수 있는 1회 포함 모두 3초 안 종료, 잔존 프로세스 0. 엔진이 실행되는 순간이었다는 증거는 없음(아래 미검증 표) |

**미검증** (실행하지 않았거나 수단이 없었습니다)

| 항목 | 이유 |
|---|---|
| 깨끗한 Windows PC(Python·Visual Studio·VC 런타임 없음)에서 실행 | 해당 PC를 쓰지 않음. 정적 분석과 실행 환경 분리 확인까지만 함 |
| 배포본의 예외 안내창과 로컬 오류 기록 | 배포본에서 예외를 일으킬 수단이 없음. 소스 환경 단위 테스트로만 확인 |
| 배포본의 파일 열기 대화상자, 드래그 앤 드롭, 단축키, 결과 저장 대화상자 | 합성 입력을 금지했고 자동화 수단이 부족함 |
| 최종 ZIP에서 "예제 파일로 체험하기" 메뉴 항목 선택 | UI Automation에서 메뉴 팝업이 보이지 않아 합성 입력 없이는 선택할 수 없었음. 같은 예제 CSV를 명령줄 인자로 열어 4종 결과는 확인(검사·표시 경로는 같고 메뉴 선택 코드만 다름) |
| 실제 Windows 125%/150% 배율 | 배율 변수로 모의 시험만 함 |
| 읽기 전용 설치 폴더, SmartScreen/Defender 동작, 코드 서명 | 시험하지 않음(EXE는 서명되지 않음) |
| Excel에서 내보낸 CSV 열기 | 시험하지 않음(BOM, CRLF, 7열 형식 자체는 확인) |
| 엔진이 실행되는 도중에 닫는 경우 | 닫는 순간 엔진 프로세스를 잡지 못함 |
| Hook의 전체 예산 초과·skip 경고 경로 | 코드 수정 후 직접 재현하지 않음 |
| Windows 10 1903 이전, Windows 11 | 이 PC(Windows 10 22H2, 빌드 19045)에서만 시험 |

## 11. 대용량 성능

배포본, Ryzen 7 3700X, 한글+공백 경로, 각 5회, 중앙값(최소~최대). 다른 프로그램이 동시에 실행되던 PC라 잡음이 있습니다.

| 항목 | 값 |
|---|---:|
| 기동 | 1.58 s (1.41~1.75) |
| 5만 행 검사, 총 시간 / 엔진 구간 | 0.91 s / 0.60 s |
| 10만 행 검사, 총 시간 / 엔진 구간 | 1.74 s / 1.15 s |

이전 패키징 시점(단계 8)의 측정은 5만 행 0.80 s, 10만 행 1.52 s였습니다(**당시 코드와 환경에서 측정한 과거 값이며 이번에 재측정하지 않았습니다**). 이번 값이 10~15% 높지만 원인은 확인하지 않았습니다. 소스 환경·개발용 엔진 측정과 조건 차이는 [docs/performance.md](docs/performance.md)에 있습니다. 서로 직접 비교할 수 없습니다.

## 12. 실제 트러블슈팅 사례

- 5만 행에서 화면이 6.26초 멈춤 → 캐시 기반 모델로 0.19초 (단계 6 기록, 이번에 재현하지 않음)
- 창 닫기 중 엔진 프로세스가 남지 않도록 `terminate()` 미사용
- 배포 폴더(압축 전) 약 125MB → Qt 모듈 걸러내기로 약 56MB, ZIP은 약 23MB
- Hook이 성공한 테스트를 실패로 판정(PowerShell `ExitCode` 유실)
- 엔진 해시 불일치를 독립 검증으로 발견, 테스트 합계 계산 오류(메인 에이전트의 실수)는 사용자가 지적해 규칙화
- 테스트 에이전트의 합성 키 입력이 다른 창으로 들어간 사고 → 금지 규칙

원인, 해결, 확인 방법: [docs/troubleshooting.md](docs/troubleshooting.md)

## 13. 실행 방법과 개발 환경

**배포본 사용** (개발 환경 불필요)
1. ZIP을 원하는 폴더에 완전히 압축 해제합니다. (ZIP 안에서 바로 실행하지 마세요.)
2. `SceneValidator.exe`를 실행하고 CSV를 선택합니다. 처음이면 "예제 파일로 체험하기"를 사용합니다.

자세한 안내는 ZIP 안의 `사용방법.txt`(원본 `packaging/usage_ko.txt`)에 있습니다.

**개발 환경** (Windows, Visual Studio의 MSVC, Python 3.14)
```bat
:: 1) 가상환경 (시스템 전역 설치 금지)
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt

:: 2) C++ 빌드와 self-test (x64 Native Tools Command Prompt에서)
scripts\check-build.cmd

:: 3) 테스트
.venv\Scripts\python.exe -I engine\tests\test_json_cli.py
.venv\Scripts\python.exe -m unittest discover -s gui\tests -t .

:: 4) 앱 실행
scripts\run-gui.cmd

:: 5) 배포 ZIP 만들기 (dist\ 에 생성, 커밋하지 않음)
scripts\package.cmd
```

엔진 단독 사용: `build\scene-validator.exe scene.csv`, `--self-test`, `type scene.csv | build\scene-validator.exe --json -`. 종료 코드는 0(정상), 1(검증 오류), 2(입력·인자 오류)입니다.

## 14. 한계와 향후 과제

**현재 한계**
- 프로젝트 LICENSE가 아직 정해지지 않았습니다(내부 시연용). 서드파티 고지는 [`packaging/THIRD_PARTY_NOTICES.txt`](packaging/THIRD_PARTY_NOTICES.txt)와 [`packaging/licenses/`](packaging/licenses/)에 있고, 법률 검토를 받은 것은 아닙니다.
- 실행 파일은 서명되지 않아 Windows가 경고할 수 있습니다.
- CSV는 `name,scale` 두 열만, 따옴표로 감싼 값은 지원하지 않습니다.
- 10만 행에서 필터를 "전체"로 되돌릴 때 약 1.2초 화면이 멈춥니다(소스 환경·개발용 엔진에서 측정, 배포본은 미측정. 원인 의심 지점만 파악, 미수정).
- 10장 "미검증" 표의 모든 항목.

**향후 과제 (구현하지 않음)**
- 깨끗한 Windows 환경에서의 실행 검증, 코드 서명
- PySide6-Essentials로의 전환(개발 환경 약 456MB 감소 예상, 배포본 크기는 거의 같을 것으로 예상, 보류 중)
- 프로젝트 라이선스 결정, 시연 영상 추가
- 필터 전환 성능 개선

## 문서

- [JSON 계약과 CSV 규칙](docs/json-contract.md) · [성능 기록](docs/performance.md) · [트러블슈팅](docs/troubleshooting.md) · [AI 오케스트레이션](docs/ai-orchestration.md)
- 개발 규칙: [`CLAUDE.md`](CLAUDE.md)
