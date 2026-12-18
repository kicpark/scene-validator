@echo off
rem Launches the GUI without a console window. Usage: scripts\run-gui.cmd [file.csv]
rem The Korean messages below are kept in "::MSG_" comment lines and printed through PowerShell:
rem a UTF-8 .cmd file with Korean text breaks cmd's own parser (chcp 65001 misreads the file).
rem No "if (...)" blocks are used on purpose: a ")" in the folder name (C:\Program Files (x86)\...)
rem would end such a block early. Everything below uses single-line ifs and goto labels.
::MSG_NO_VENV Python 가상환경(.venv)을 찾을 수 없습니다. README의 설치 방법을 먼저 진행하세요.
::MSG_NO_ENGINE 검사 엔진(build\scene-validator.exe)이 없습니다. 먼저 scripts\check-build.cmd 로 엔진을 빌드하세요.
::MSG_PRESS_KEY 아무 키나 누르면 이 창이 닫힙니다.
setlocal
set "SELF=%~f0"
set "ROOT=%~dp0.."
set "CSV_ARG="
rem Make the CSV path absolute BEFORE changing the folder below.
if not "%~1"=="" set "CSV_ARG=%~f1"
cd /d "%ROOT%" || exit /b 1

if not exist ".venv\Scripts\pythonw.exe" goto no_venv
if not exist "build\scene-validator.exe" goto no_engine
if defined CSV_ARG goto start_with_file
start "" ".venv\Scripts\pythonw.exe" -m gui.app
exit /b 0

:start_with_file
start "" ".venv\Scripts\pythonw.exe" -m gui.app "%CSV_ARG%"
exit /b 0

:no_venv
set "MSG_KEY=::MSG_NO_VENV "
goto show_message

:no_engine
set "MSG_KEY=::MSG_NO_ENGINE "

:show_message
rem The script path goes to PowerShell through an environment variable (SELF), so quotes, parentheses
rem and apostrophes in the path need no escaping. PowerShell then prints the matching ::MSG_ lines.
powershell -NoProfile -Command "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-Content -Encoding UTF8 -LiteralPath $env:SELF | Where-Object { $_.StartsWith($env:MSG_KEY) -or $_.StartsWith('::MSG_PRESS_KEY ') } | ForEach-Object { $_ -replace '^::MSG_\w+ ','' }"
pause >nul
exit /b 1
