@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "VS_ROOT=%~dp0"
set "VS_OLD="
set "VS_PS=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
if not defined VOICE_HOME call :pick_home
if not defined VOICE_HOME exit /b 1
for %%D in ("%VOICE_HOME%") do set "VOICE_HOME=%%~fD"
set "VS_CLI=%VOICE_HOME%\tools\cli\Scripts\python.exe"
set "VS_MODE=%~1"
set "VS_PROBE_DIR="
if not defined VS_MODE set "VS_MODE=welcome"
if exist "%VS_CLI%" goto run
if /i "%VS_MODE%"=="help" goto help
if /i "%VS_MODE%"=="--help" goto help
set "VS_YES="
set "VS_PROFILE="
set "VS_SMOKE="
set "VS_ASR="
set "VS_JSON="
if /i "%VS_MODE%"=="welcome" goto first
if /i "%VS_MODE%"=="plan" goto flags
if /i "%VS_MODE%"=="doctor" goto flags
if /i "%VS_MODE%"=="check" goto flags
if /i "%VS_MODE%"=="install" goto flags
echo {"error":"Run voice.cmd to set up HachiMic first."}
exit /b 1

:flags
shift
if "%~1"=="" goto dispatch
if /i "%~1"=="--profile" goto profile
if /i "%~1"=="--source" goto source
if /i "%~1"=="--yes" set "VS_YES=1"
if /i "%~1"=="--install-runtime" set "VS_SMOKE=1"
if /i "%~1"=="--with-asr" set "VS_ASR=1"
if /i "%~1"=="--json" set "VS_JSON=1"
for %%F in (--yes --install-runtime --with-asr --json) do if /i "%~1"=="%%F" goto flags
goto invalid

:profile
shift
set "VS_PROFILE="
for %%P in (cpu-06 cuda-17 cuda-06) do if "%~1"=="%%P" set "VS_PROFILE=%%P"
if not defined VS_PROFILE goto invalid
goto flags

:source
shift
if /i not "%VS_MODE%"=="install" goto invalid
if /i "%~1"=="modelscope" goto flags
if /i "%~1"=="huggingface" goto flags
goto invalid

:dispatch
if defined VS_SMOKE goto smoke
if /i "%VS_MODE%"=="install" goto install
if defined VS_YES goto invalid
call "%VS_ROOT%windows\preflight.cmd"
exit /b %errorlevel%

:smoke
if /i not "%VS_MODE%"=="check" goto invalid
if not defined VS_YES goto invalid
if not defined VS_PROFILE goto invalid
if not defined TEMP goto invalid
set "VS_PROBE_DIR=VS-Probe-%RANDOM%-%RANDOM%-%RANDOM%"
set "VOICE_HOME=%TEMP%\%VS_PROBE_DIR%"
mkdir "%VOICE_HOME%" 2>nul
if errorlevel 1 goto invalid
> "%VOICE_HOME%\.probe-owner" echo %VS_PROBE_DIR%
if errorlevel 1 goto failed
set "VS_CLI=%VOICE_HOME%\tools\cli\Scripts\python.exe"
goto bootstrap

:install
if not defined VS_YES goto first
if not defined VS_PROFILE goto invalid
goto bootstrap

:first
if defined VS_JSON goto invalid
call "%VS_ROOT%windows\preflight.cmd"
if errorlevel 1 goto failed
"%SystemRoot%\System32\choice.exe" /C YN /N /M "Prepare uv + Python 3.12? [Y/N] "
if errorlevel 2 exit /b 0
if not errorlevel 1 exit /b 1

:bootstrap
call "%VS_ROOT%windows\bootstrap.cmd"
if errorlevel 1 goto failed

:run
if /i "%VS_MODE%"=="welcome" goto welcome
"%VS_CLI%" -I -B -X utf8 "%VS_ROOT%launcher.py" %*
set "VS_EXIT=%errorlevel%"
goto finish

:welcome
"%VS_CLI%" -I -B -X utf8 "%VS_ROOT%launcher.py" welcome
if errorlevel 1 goto failed
exit /b 0

:failed
if /i "%VS_MODE%"=="welcome" pause
set "VS_EXIT=1"

:finish
if not defined VS_PROBE_DIR exit /b %VS_EXIT%
rem Delete only the fresh, marked child of TEMP created by this invocation.
"%VS_PS%" -NoLogo -NoProfile -NonInteractive -Command ^
  "$ErrorActionPreference='Stop';" ^
  "try {" ^
  "  $name=$env:VS_PROBE_DIR; if ($name -notmatch '^VS-Probe-\d+-\d+-\d+$'){ throw 'name' };" ^
  "  $dir=[IO.Path]::Combine($env:TEMP,$name);" ^
  "  if ($dir -ne $env:VOICE_HOME -or ([IO.File]::GetAttributes($dir) -band [IO.FileAttributes]::ReparsePoint)){throw 'dir'};" ^
  "  if ([IO.File]::ReadAllText([IO.Path]::Combine($dir,'.probe-owner')).Trim() -ne $name){throw 'owner'};" ^
  "  [IO.Directory]::Delete($dir,$true);" ^
  "} catch { [Console]::Error.WriteLine('Temporary VS-Probe folder retained in TEMP.'); exit 1 }"
exit /b %VS_EXIT%

:invalid
echo {"error":"Check the arguments. Installation requires --profile cpu-06, cuda-06 or cuda-17 and explicit --yes."}
exit /b 2

:help
echo HachiMic - Windows 11 x64 preview / Windows 10 22H2 x64 19045 experimental
echo voice.cmd                      Interactive setup / open studio
echo voice.cmd plan --json          Read-only preflight
echo voice.cmd doctor --json        Verify local model hashes
echo voice.cmd check --json         No downloads or recordings
echo voice.cmd install --profile cpu-06 --yes --json
echo More: docs/windows.md
exit /b 0

:pick_home
set "VS_BASE=%LOCALAPPDATA%"
if not defined VS_BASE set "VS_BASE=%USERPROFILE%\AppData\Local"
set "VS_OLD=%VS_BASE%\Voice Studio"
if not exist "%VS_OLD%\" goto new_home
rem Avoid starting PowerShell on every command of an existing installation.
if exist "%VS_OLD%\tools\cli\Scripts\python.exe" if not exist "%VS_OLD%\tools\cli\Scripts\python.exe\" goto old_home
rem Pass paths via the environment, never via a command string or a console code page.
"%VS_PS%" -NoLogo -NoProfile -NonInteractive -Command - < "%VS_ROOT%windows\preflight.ps1"
if "%errorlevel%"=="11" goto old_home
if "%errorlevel%"=="10" goto new_home
echo {"error":"Could not verify the previous data directory. Check VOICE_HOME."} 1>&2
exit /b 1

:old_home
set "VOICE_HOME=%VS_OLD%"
exit /b 0

:new_home
set "VOICE_HOME=%VS_BASE%\HachiMic"
exit /b 0
