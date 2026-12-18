@echo off
setlocal

where cl.exe >nul 2>&1
if errorlevel 1 (
    echo [HOOK] MSVC compiler not found. 1>&2
    exit /b 2
)

cd /d "%~dp0.." || exit /b 2

if not exist build mkdir build
cd build || exit /b 2

REM Step 1: Build
cl /std:c++17 /EHsc /W4 /utf-8 /nologo /Zi /FC ..\engine\main.cpp ..\engine\csv.cpp ..\engine\validator.cpp ..\engine\json_output.cpp ..\engine\tests.cpp /Fe:scene-validator.exe 1>&2

if errorlevel 1 (
    echo [HOOK] Build failed. 1>&2
    exit /b 2
)

REM Step 2: Run tests
.\scene-validator.exe --self-test 1>&2

if errorlevel 1 (
    echo [HOOK] Self-test failed. 1>&2
    exit /b 2
)

echo {"systemMessage":"[HOOK] Build and self-test passed."}
exit /b 0