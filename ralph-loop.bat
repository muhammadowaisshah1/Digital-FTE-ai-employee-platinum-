@echo off
REM ralph-loop.bat — Ralph Wiggum Autonomous Loop wrapper for Windows
REM
REM Usage:
REM   ralph-loop.bat "Send invoice to client" --auto-approve
REM   ralph-loop.bat --task "20260304_task.md" --max-iter 5
REM   ralph-loop.bat --create-and-run --prompt "Draft LinkedIn post" --to "" --subject "Post" --body "Content here"
REM
REM The loop monitors a task file through the full pipeline and re-triggers
REM reasoning/execution at each stuck state until the task reaches /Done.
REM Max 10 iterations — never infinite.

setlocal

REM Locate Python
where python >nul 2>&1
if %ERRORLEVEL% NEQ 0 (
    echo [ralph-loop] ERROR: python not found in PATH
    exit /b 1
)

REM Locate ralph_wiggum_hook.py relative to this script
set SCRIPT_DIR=%~dp0
set HOOK=%SCRIPT_DIR%ralph_wiggum_hook.py

if not exist "%HOOK%" (
    echo [ralph-loop] ERROR: ralph_wiggum_hook.py not found at %HOOK%
    exit /b 1
)

REM Pass all arguments through to the Python script
python "%HOOK%" %*
exit /b %ERRORLEVEL%
