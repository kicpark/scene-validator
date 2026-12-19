# PostToolUse hook for Claude Code (Edit|Write).
# Reads the hook JSON from stdin, classifies the edited file and runs only the
# checks that matter for that file type.
#
# Exit codes: 0 = passed or skipped, 2 = verification FAILED (stderr goes to Claude),
#             1 = internal hook problem (does not block the work).
# Keep this file ASCII-only: Windows PowerShell 5.1 reads BOM-less files as ANSI.

$ErrorActionPreference = 'Stop'
$script:Root = Split-Path -Parent $PSScriptRoot
$script:Py = Join-Path $Root '.venv\Scripts\python.exe'
$script:LogFile = Join-Path $Root 'build\hook.log'
$script:Deadline = (Get-Date).AddSeconds(180)   # settings.json timeout is 200 s
$script:Note = ''                                # extra text for the PASS message (e.g. skipped tests)

function Write-HookLog([string]$msg) {
    try {
        $dir = Split-Path -Parent $script:LogFile
        if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Path $dir | Out-Null }
        if ((Test-Path $script:LogFile) -and ((Get-Item $script:LogFile).Length -gt 200KB)) {
            Move-Item -Force $script:LogFile ($script:LogFile + '.1')
        }
        Add-Content -Path $script:LogFile -Value ("{0} {1}" -f (Get-Date -Format 's'), $msg)
    } catch { }   # logging must never break the hook
}

function Exit-Pass([string]$msg) {
    $msg = $msg + $script:Note
    Write-HookLog "PASS $msg"
    Write-Output ('{"systemMessage":"[HOOK] ' + $msg + '"}')
    exit 0
}

function Exit-Fail([string]$msg, [string]$detail) {
    Write-HookLog "FAIL $msg"
    [Console]::Error.WriteLine("[HOOK] $msg")
    if ($detail) { [Console]::Error.WriteLine($detail) }
    exit 2
}

function Exit-Internal([string]$msg) {
    Write-HookLog "INTERNAL $msg"
    [Console]::Error.WriteLine("[HOOK] internal problem (work not blocked): $msg")
    exit 1
}

# Runs a program with a time limit; kills only the process tree it started.
function Invoke-Step([string]$exe, [string[]]$argList, [int]$timeoutSec) {
    $remaining = [int][Math]::Floor(($script:Deadline - (Get-Date)).TotalSeconds)
    if ($remaining -lt 5) { Exit-Internal 'time budget exceeded before the check could run (nothing was verified)' }
    if ($timeoutSec -gt $remaining) { $timeoutSec = $remaining }
    $out = [IO.Path]::GetTempFileName()
    $err = [IO.Path]::GetTempFileName()
    try {
        $quoted = ($argList | ForEach-Object { if ($_ -match '\s') { '"' + $_ + '"' } else { $_ } }) -join ' '
        $p = Start-Process -FilePath $exe -ArgumentList $quoted -WorkingDirectory $script:Root `
            -NoNewWindow -PassThru -RedirectStandardOutput $out -RedirectStandardError $err
        $null = $p.Handle   # keep the handle so ExitCode is not lost
        if (-not $p.WaitForExit($timeoutSec * 1000)) {
            & taskkill.exe /T /F /PID $p.Id | Out-Null
            return @{ Code = -1; Text = "timed out after $timeoutSec s: $exe $quoted" }
        }
        $p.WaitForExit()
        $text = ((Get-Content -Raw -ErrorAction SilentlyContinue $out) + (Get-Content -Raw -ErrorAction SilentlyContinue $err))
        if ($text.Length -gt 6000) { $text = '...' + $text.Substring($text.Length - 6000) }
        return @{ Code = $p.ExitCode; Text = $text }
    } finally {
        Remove-Item -Force -ErrorAction SilentlyContinue $out, $err
    }
}

function Test-PythonAvailable {
    if (-not (Test-Path $script:Py)) { Exit-Internal ".venv python not found: $script:Py" }
}

function Invoke-Unittest([string[]]$modules) {
    Test-PythonAvailable
    $r = Invoke-Step $script:Py (@('-m', 'unittest') + $modules) 100
    if ($r.Code -ne 0) { Exit-Fail ("Python tests failed: " + ($modules -join ', ')) $r.Text }
    if ($r.Text -match 'skipped=(\d+)') { $script:Note += " [WARNING: $($Matches[1]) test(s) skipped - not fully verified]" }
}

function Invoke-Compile([string]$full) {
    Test-PythonAvailable
    $code = "import sys;compile(open(sys.argv[1],'rb').read(),sys.argv[1],'exec')"
    $r = Invoke-Step $script:Py @('-c', $code, $full) 30
    if ($r.Code -ne 0) { Exit-Fail ("Python syntax check failed: " + $full) $r.Text }
}

function Invoke-CppChecks {
    $r = Invoke-Step 'cmd.exe' @('/c', (Join-Path $script:Root 'scripts\check-build.cmd')) 100
    if ($r.Code -ne 0) { Exit-Fail 'C++ build or self-test failed' $r.Text }
    Test-PythonAvailable
    $j = Invoke-Step $script:Py @('-I', 'engine\tests\test_json_cli.py') 60
    if ($j.Code -ne 0) { Exit-Fail 'JSON interface tests failed' $j.Text }
}

function Invoke-VersionCheck {
    if (-not (Test-Path (Join-Path $script:Root 'build\scene-validator.exe'))) { Invoke-CppChecks }
    Invoke-Unittest @('gui.tests.test_version_consistency')
}

try {
    # --- read the hook input (UTF-8 JSON on stdin) ---
    $reader = New-Object IO.StreamReader([Console]::OpenStandardInput(), [Text.Encoding]::UTF8)
    $raw = $reader.ReadToEnd()
    if ([string]::IsNullOrWhiteSpace($raw)) { Exit-Internal 'empty hook input' }
    try { $data = $raw | ConvertFrom-Json } catch { Exit-Internal 'hook input is not valid JSON' }
    $path = $data.tool_input.file_path
    if ([string]::IsNullOrWhiteSpace($path)) { Exit-Pass 'no file path in tool input: skipped' }

    # --- normalise to a path relative to the project ---
    $full = [IO.Path]::GetFullPath($path)
    $rootFull = [IO.Path]::GetFullPath($script:Root).TrimEnd('\') + '\'
    if (-not $full.StartsWith($rootFull, [StringComparison]::OrdinalIgnoreCase)) {
        Exit-Pass 'file is outside the project: skipped'
    }
    $rel = $full.Substring($rootFull.Length).Replace('\', '/')
    $lower = $rel.ToLowerInvariant()

    # --- serialise concurrent hook runs (parallel sub-agents) ---
    $mutex = New-Object Threading.Mutex($false, 'Local\SceneValidatorClaudeHook')
    $got = $false
    try { $got = $mutex.WaitOne(40000) } catch [Threading.AbandonedMutexException] { $got = $true }
    if (-not $got) { Exit-Internal 'another hook run is still busy (lock timeout)' }

    try {
        if ($lower -match '^engine/.*\.(cpp|hpp)$') {
            Invoke-CppChecks
            if ($lower -eq 'engine/version.hpp') { Invoke-Unittest @('gui.tests.test_version_consistency') }
            Exit-Pass "C++ build, self-test and JSON checks passed ($rel)"
        }
        elseif ($lower -match '^engine/tests/.*\.py$') {
            Test-PythonAvailable
            $j = Invoke-Step $script:Py @('-I', 'engine\tests\test_json_cli.py') 60
            if ($j.Code -ne 0) { Exit-Fail 'JSON interface tests failed' $j.Text }
            Exit-Pass "JSON interface tests passed ($rel)"
        }
        elseif ($lower -match '^gui/tests/(test_[^/]+)\.py$') {
            Invoke-Compile $full
            Invoke-Unittest @("gui.tests.$($Matches[1])")
            Exit-Pass "Python test module passed ($rel)"
        }
        elseif ($lower -match '^gui/tests/[^/]+\.py$') {
            Invoke-Compile $full
            Exit-Pass "test helper syntax passed ($rel) - run verify-all for the full suite"
        }
        elseif ($lower -match '^scripts/[^/]+\.ps1$') {
            $errs = $null
            [void][Management.Automation.Language.Parser]::ParseFile($full, [ref]$null, [ref]$errs)
            if ($errs -and $errs.Count -gt 0) { Exit-Fail "PowerShell syntax error in $rel" ($errs | ForEach-Object { $_.ToString() } | Out-String) }
            Exit-Pass "PowerShell syntax passed ($rel)"
        }
        elseif ($lower -match '^gui/([^/]+)\.py$') {
            Invoke-Compile $full
            $name = [IO.Path]::GetFileNameWithoutExtension($rel)
            $testFile = Join-Path $script:Root "gui\tests\test_$name.py"
            if ($name -eq '__init__') {
                Invoke-VersionCheck
                Exit-Pass "Python syntax and version consistency passed ($rel)"
            }
            if (Test-Path $testFile) {
                if (-not (Test-Path (Join-Path $script:Root 'build\scene-validator.exe'))) { Invoke-CppChecks }
                Invoke-Unittest @("gui.tests.test_$name")
                Exit-Pass "Python syntax and tests passed ($rel)"
            }
            Exit-Pass "Python syntax passed; no matching test module ($rel) - run verify-all for the full suite"
        }
        elseif ($lower -match '^samples/.*\.csv$') {
            Invoke-Unittest @('gui.tests.test_samples')
            Exit-Pass "sample tests passed ($rel)"
        }
        elseif ($lower -eq '.claude/settings.json') {
            try { Get-Content -Raw -Encoding UTF8 $full | ConvertFrom-Json | Out-Null }
            catch { Exit-Fail 'settings.json is not valid JSON' $_.Exception.Message }
            Exit-Pass 'settings.json is valid JSON'
        }
        elseif ($lower -match '^(scripts/.*\.py|packaging/.*\.py|scenevalidator\.spec)$') {
            Invoke-Compile $full
            Invoke-VersionCheck
            Exit-Pass "packaging script syntax and version checks passed ($rel)"
        }
        elseif ($lower -match '^scripts/.*\.cmd$') {
            $bytes = [IO.File]::ReadAllBytes($full)
            $bad = @($bytes | Where-Object { $_ -gt 127 }).Count
            $text = [Text.Encoding]::ASCII.GetString($bytes)
            $lf = ([regex]::Matches($text, "(?<!`r)`n")).Count
            if ($bad -gt 0 -or $lf -gt 0) {
                Exit-Fail "batch file must be ASCII with CRLF line endings ($rel): non-ASCII bytes=$bad, bare LF=$lf" ''
            }
            Invoke-VersionCheck
            Exit-Pass "batch file format and version checks passed ($rel)"
        }
        elseif ($lower -match '^packaging/') {
            Invoke-VersionCheck
            Exit-Pass "packaging config checks passed ($rel)"
        }
        else {
            Exit-Pass "no code verification needed ($rel): skipped"
        }
    } finally {
        try { $mutex.ReleaseMutex() } catch { }
    }
} catch {
    Exit-Internal $_.Exception.Message
}
