# Scene Validator

## 프로젝트 목적
- 3D 오브젝트의 설정 오류를 검사하는 C++ 프로그램
- AI 기반 소프트웨어 개발 방식 학습

## 개발 환경
- Windows
- C++17
- MSVC (cl.exe)
- VS Code
- GitHub

## 개발 규칙
- 구현 전에 변경 계획을 설명한다.
- 승인받은 범위만 수정한다.
- 불필요한 복잡성을 추가하지 않는다.
- 가독성과 유지보수성을 중요하게 생각한다.
- 외부 라이브러리는 승인 없이 추가하지 않는다.

## 검증 규칙
- 코드 수정 후 컴파일한다.
- 정상 입력과 비정상 입력을 검사한다.
- 실행하지 않은 테스트를 성공했다고 보고하지 않는다.
- 발견된 오류와 수정 이유를 설명한다.

## 학습 규칙
- 사용자는 C++ 초보자이다.
- 모든 설명은 한국어로 작성한다.
- 새로운 문법의 의미와 사용 이유를 설명한다.
- 변경된 코드의 실행 흐름을 설명한다.

## Git 규칙
- 관련 없는 파일은 수정하지 않는다.
- 빌드 산출물을 커밋하지 않는다.
- 승인 없이 Commit 또는 Push하지 않는다.

## 프로젝트 구조
- `engine/`: C++17 검증 엔진 (CLI, `--json -` 모드, self-test). 제품 버전의 C++ 단일 출처는 `engine/version.hpp`
- `gui/`: PySide6 데스크톱 앱과 Python 테스트(`gui/tests/`). 앱 버전의 단일 출처는 `gui/__init__.py`
- `packaging/`, `SceneValidator.spec`, `scripts/package*`: Windows 배포(PyInstaller onedir, ZIP) 구성
- `samples/`: 시연용 CSV, `scripts/`: 빌드, 실행, 패키징 스크립트, `docs/`: 상세 문서

## Python 개발 규칙
- 항상 프로젝트의 `.venv\Scripts\python.exe`를 쓴다. 시스템 전역 `pip install`을 하지 않는다.
- 승인된 외부 라이브러리는 PySide6, PyInstaller뿐이다. 추가는 승인을 받는다.
- 검증 판정(이름, 중복, scale)은 C++ 엔진만 한다. Python은 엔진의 JSON 결과를 표시만 한다.
- 사용자가 고른 원본 CSV는 읽기 전용으로만 연다.

## 검증 명령
- C++ 빌드와 self-test: `scripts\check-build.cmd`
- JSON 인터페이스: `.venv\Scripts\python.exe -I engine\tests\test_json_cli.py`
- GUI 테스트: `.venv\Scripts\python.exe -m unittest discover -s gui\tests -t .`
- 전체 검증은 `/verify-all`, 코드 검토는 `/cpp-review`(C++), `/gui-review`(Python)
- 테스트 수는 로그의 요약줄을 그대로 인용하고 직접 계산하지 않는다.

## 자동화와 Subagent
- Hook(`.claude/settings.json`)은 편집한 파일 종류에 따라 `scripts/claude-hook.ps1`이 필요한 검증만 실행한다.
  C++은 빌드와 JSON 검사, Python은 구문과 대응 테스트, 문서는 생략한다. 판단 기록은 `build/hook.log`에 남는다.
- 구현은 `developer`(C++), `gui-developer`(Python)에게 맡기고, `reviewer`(읽기 전용)와 `tester`(실행 검증)를 병렬로 사용한다.
  수정 반복은 최대 2회로 하고, Subagent의 보고는 승인이 아니며 주요 수치는 직접 다시 확인한다.
- Subagent는 본인이 시작한 프로세스만 종료하고 합성 키 입력을 보내지 않는다.

## 배포와 공개
- 프로젝트 LICENSE는 사용자가 정하기 전까지 임의로 선정하거나 만들지 않는다.
- `dist/`, `build/`, EXE, ZIP, `.venv`, 로그는 커밋하지 않는다.
- Push, GitHub Release, 외부 공개는 사용자의 명시적 승인 후에만 한다.
