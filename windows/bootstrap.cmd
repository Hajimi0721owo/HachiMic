@echo off
rem Called only after consent. Keep the machine's normal PowerShell and TLS policies.
if not defined VS_ROOT exit /b 1
setlocal EnableExtensions DisableDelayedExpansion
set "VS_HOME_CONTEXT=bootstrap"
"%VS_PS%" -NoLogo -NoProfile -NonInteractive -Command - < "%VS_ROOT%windows\assert-home.ps1"
set "VS_EXIT=%errorlevel%"
if not "%VS_EXIT%"=="0" goto fail
set "VS_HOME_CONTEXT="
set "VS_UV="
for %%U in (uv.exe) do set "VS_UV=%%~$PATH:U"
if exist "%VOICE_HOME%\tools\uv.exe" set "VS_UV=%VOICE_HOME%\tools\uv.exe"
"%VS_PS%" -NoLogo -NoProfile -NonInteractive -Command - < "%VS_ROOT%windows\bootstrap.ps1"
set "VS_EXIT=%errorlevel%"
if not "%VS_EXIT%"=="0" goto fail
if not defined VS_UV set "VS_UV=%VOICE_HOME%\tools\uv.exe"
set "UV_PYTHON_INSTALL_DIR=%VOICE_HOME%\tools\python"
"%VS_UV%" --no-config --cache-dir "%VOICE_HOME%\cache\uv" venv --quiet --no-project --python 3.12 "%VOICE_HOME%\tools\cli" 1>&2
set "VS_EXIT=%errorlevel%"
if "%VS_EXIT%"=="0" exit /b 0
echo {"error":"Could not prepare Python 3.12.","stage":"create-cli","kind":"UvExit","code":%VS_EXIT%}

:fail
if %VS_EXIT% geq 1 exit /b %VS_EXIT%
exit /b 1
