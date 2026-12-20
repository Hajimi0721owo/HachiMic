@echo off
rem Read-only fallback when the Python entry point does not yet exist.
rem Feeds fixed local scripts to Windows PowerShell 5.1 stdin without altering execution policy.
if not defined VS_ROOT exit /b 1
setlocal EnableExtensions DisableDelayedExpansion
set "VS_HOME_CONTEXT=preflight"
"%VS_PS%" -NoLogo -NoProfile -NonInteractive -Command - < "%VS_ROOT%windows\assert-home.ps1"
set "VS_EXIT=%errorlevel%"
if not "%VS_EXIT%"=="0" goto fail
"%VS_PS%" -NoLogo -NoProfile -NonInteractive -Command - < "%VS_ROOT%windows\preflight.ps1"
set "VS_EXIT=%errorlevel%"
if not "%VS_EXIT%"=="0" goto fail
exit /b 0

:fail
if %VS_EXIT% geq 1 exit /b %VS_EXIT%
exit /b 1
