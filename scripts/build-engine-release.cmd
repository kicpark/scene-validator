@echo off
setlocal

REM Release build of the C++ engine (separate from the dev build in check-build.cmd).
REM Output: build\release\scene-validator.exe (obj files are in the same folder).
REM Messages are ASCII-only on purpose (cmd.exe code page issues).

cd /d "%~dp0.." || exit /b 2

REM Step 0: Make sure the MSVC x64 environment is ready
REM (skip vcvars64 if an x64 environment is already active)
where cl.exe >nul 2>&1
if errorlevel 1 goto :init_vc
if /i "%VSCMD_ARG_TGT_ARCH%"=="x64" goto :vc_ready

:init_vc
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
if not exist "%VSWHERE%" goto :no_vswhere
set "VSROOT="
for /f "usebackq delims=" %%i in (`"%VSWHERE%" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VSROOT=%%i"
if not defined VSROOT goto :no_vs
call "%VSROOT%\VC\Auxiliary\Build\vcvars64.bat" >nul
if errorlevel 1 goto :vcvars_failed

:vc_ready
where cl.exe >nul 2>&1
if errorlevel 1 goto :no_cl
goto :build_start

:no_vswhere
echo [RELEASE] MSVC not found and vswhere.exe is missing. 1>&2
exit /b 2
:no_vs
echo [RELEASE] Visual Studio with C++ x64 tools not found. 1>&2
exit /b 2
:vcvars_failed
echo [RELEASE] vcvars64.bat failed. 1>&2
exit /b 2
:no_cl
echo [RELEASE] MSVC compiler not found. 1>&2
exit /b 2

:build_start
if not exist build\release mkdir build\release
cd build\release || exit /b 2

REM Step 1: Build (same source list as the dev build, including tests.cpp)
REM /O2 optimize speed, /MT static CRT, /W4 warnings, /EHsc C++ exceptions,
REM /utf-8 source+exec charset, /std:c++17, /nologo no banner, /FC full paths
REM No /Zi, no /DNDEBUG. Output is x64 because the x64 toolchain is active.
cl /std:c++17 /O2 /MT /W4 /EHsc /utf-8 /nologo /FC ..\..\engine\main.cpp ..\..\engine\csv.cpp ..\..\engine\validator.cpp ..\..\engine\json_output.cpp ..\..\engine\tests.cpp /Fe:scene-validator.exe > release-build.log 2>&1
set "CL_RESULT=%errorlevel%"
type release-build.log 1>&2

if not "%CL_RESULT%"=="0" (
    echo [RELEASE] Build failed. 1>&2
    exit /b 2
)

REM Warning gate: same standard as the dev build (zero warnings)
findstr /c:"warning" release-build.log >nul 2>&1
if not errorlevel 1 (
    echo [RELEASE] Build produced warnings. Treated as failure. 1>&2
    exit /b 2
)

REM Step 2: Run the self-test with the release exe
.\scene-validator.exe --self-test 1>&2
if errorlevel 1 (
    echo [RELEASE] Self-test failed. 1>&2
    exit /b 2
)

echo [RELEASE] Build and self-test passed: %CD%\scene-validator.exe
exit /b 0
