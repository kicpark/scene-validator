@echo off
setlocal

REM Builds the distributable Windows app: dist\SceneValidator\ and the ZIP next to it.
REM Steps: 1) release engine  2) icon  3) PyInstaller  4) documents, licenses and ZIP.
REM Messages are ASCII-only on purpose (cmd.exe code page issues).
REM Single-line ifs and goto labels only: a ")" in the folder name would break "if (...)" blocks.

cd /d "%~dp0.." || exit /b 2
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" goto :no_venv

echo [PACKAGE] Step 1/4: release engine
call scripts\build-engine-release.cmd
if errorlevel 1 goto :engine_failed

echo [PACKAGE] Step 2/4: icon
"%PY%" -I scripts\make_icon.py
if errorlevel 1 goto :icon_failed

echo [PACKAGE] Step 3/4: PyInstaller (this takes about a minute)
if exist dist\SceneValidator rmdir /s /q dist\SceneValidator
if exist dist\SceneValidator-v0.6.0-Windows-x64.zip del /q dist\SceneValidator-v0.6.0-Windows-x64.zip
if exist dist\SceneValidator-v0.6.0-Windows-x64.zip.sha256 del /q dist\SceneValidator-v0.6.0-Windows-x64.zip.sha256
"%PY%" -I -m PyInstaller --noconfirm --clean --workpath build\pyinstaller --distpath dist SceneValidator.spec
if errorlevel 1 goto :pyinstaller_failed

echo [PACKAGE] Step 4/4: documents, licenses, ZIP
"%PY%" -I scripts\package_finish.py
if errorlevel 1 goto :finish_failed

echo [PACKAGE] Done: %CD%\dist\SceneValidator\SceneValidator.exe
exit /b 0

:no_venv
echo [PACKAGE] .venv\Scripts\python.exe not found. 1>&2
exit /b 2
:engine_failed
echo [PACKAGE] Release engine build failed. 1>&2
exit /b 2
:icon_failed
echo [PACKAGE] Icon creation failed. 1>&2
exit /b 2
:pyinstaller_failed
echo [PACKAGE] PyInstaller failed. 1>&2
exit /b 2
:finish_failed
echo [PACKAGE] Packaging the documents or ZIP failed. 1>&2
exit /b 2
