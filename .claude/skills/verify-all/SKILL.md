---
name: verify-all
description: Scene Validator 전체 검증(C++ 빌드, self-test, JSON 테스트, GUI 테스트, Git 상태)을 실행하고 결과를 그대로 보고한다.
disable-model-invocation: true
---

# 프로젝트 전체 검증

## 규칙
- 아래 명령을 실제로 실행하고, 요약줄(`Passed`, `Failed`, `Ran N tests`, `OK`, `skipped`)을 **로그에 나온 그대로 인용**한다.
  테스트 수를 직접 더하거나 계산하지 않는다.
- 실행하지 않은 항목은 "미실행"으로 적는다.
- Commit과 Push를 하지 않는다. 실패하면 고치지 말고 출력을 보고한다.

## 절차 (프로젝트 루트에서)
1. C++ 빌드와 self-test: `scripts\check-build.cmd` (경고 수와 그룹별 `Passed/Failed` 확인)
2. JSON 인터페이스: `.venv\Scripts\python.exe -I engine\tests\test_json_cli.py`
3. GUI와 연동 테스트: `.venv\Scripts\python.exe -m unittest discover -s gui\tests -t .`
4. 보호 경로 확인: `git diff --stat` 로 변경 파일이 의도한 범위인지 확인한다.
5. `git status --short` 로 빌드 산출물(`build\`, `dist\`)이 추적 대상에 없는지 확인한다.

## 인자: `package` 를 받으면 추가 실행
6. `scripts\package.cmd` (릴리스 엔진 빌드, PyInstaller, ZIP 생성)
7. ZIP 이름, 크기, SHA256 (`.sha256` 파일과 일치), `testzip` 결과, `licenses\` 파일 목록
8. 저장소 밖에 압축을 풀어 실행하는 시험은 `tester` Subagent에게 맡긴다.

## 보고
- 단계별 명령, 종료 코드, 요약줄 원문
- 실패와 건너뜀(skip) 항목과 이유
- 실행하지 못한 항목
