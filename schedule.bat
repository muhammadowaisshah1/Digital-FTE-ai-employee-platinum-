@echo off
:: ================================================================
:: AI Employee — Silver Tier
:: schedule.bat — Start all watchers and background services
::
:: Called by Task Scheduler at logon, or run manually.
:: Each process is launched minimized, logging to its own log file.
:: ================================================================

setlocal

:: --- Paths ---
set BASE=D:\Digital_FTEs\Silver Tier
set VAULT=%BASE%\AI_Employee_Vault
set CREDS=%BASE%\credentials.json
set TOKEN=%BASE%\token.json
set PYTHON=python

:: Ensure Logs directory exists
if not exist "%VAULT%\Logs" mkdir "%VAULT%\Logs"

cd /d "%BASE%"

echo ================================================================
echo  AI Employee ^| Silver Tier ^| %DATE% %TIME%
echo  Starting all watchers...
echo ================================================================
echo.

:: --- 1. Orchestrator ---
echo [1/5] Orchestrator...
tasklist /FI "WINDOWTITLE eq AI-Orchestrator" 2>nul | find /I "cmd.exe" >nul
if errorlevel 1 (
    start "AI-Orchestrator" /min cmd /c ^
        "set VAULT_PATH=%VAULT% && set GMAIL_CREDS=%CREDS% && set GMAIL_TOKEN=%TOKEN% ^
         && cd /d %BASE% && %PYTHON% orchestrator.py >> %VAULT%\Logs\orchestrator.log 2>&1"
    echo   Started.
) else (
    echo   Already running, skipped.
)
timeout /t 3 /nobreak >nul

:: --- 2. Gmail Watcher ---
echo [2/5] Gmail Watcher...
start "AI-Gmail" /min cmd /c ^
    "set VAULT_PATH=%VAULT% && set GMAIL_CREDS=%CREDS% && set GMAIL_TOKEN=%TOKEN% ^
     && cd /d %BASE% && %PYTHON% gmail_watcher.py >> %VAULT%\Logs\gmail_watcher.log 2>&1"
echo   Started.
timeout /t 3 /nobreak >nul

:: --- 3. WhatsApp Watcher ---
echo [3/5] WhatsApp Watcher...
start "AI-WhatsApp" /min cmd /c ^
    "set VAULT_PATH=%VAULT% && set GMAIL_CREDS=%CREDS% ^
     && cd /d %BASE% && %PYTHON% whatsapp_watcher.py >> %VAULT%\Logs\whatsapp_watcher.log 2>&1"
echo   Started.
timeout /t 3 /nobreak >nul

:: --- 4. LinkedIn Watcher ---
echo [4/5] LinkedIn Watcher...
start "AI-LinkedIn" /min cmd /c ^
    "set VAULT_PATH=%VAULT% && set GMAIL_CREDS=%CREDS% ^
     && cd /d %BASE% && %PYTHON% linkedin_watcher.py >> %VAULT%\Logs\linkedin_watcher.log 2>&1"
echo   Started.
timeout /t 3 /nobreak >nul

:: --- 5. Approval Handler ---
echo [5/5] Approval Handler...
start "AI-Approvals" /min cmd /c ^
    "set VAULT_PATH=%VAULT% && set GMAIL_CREDS=%CREDS% && set GMAIL_TOKEN=%TOKEN% ^
     && cd /d %BASE% && %PYTHON% approval_handler.py >> %VAULT%\Logs\approval_handler.log 2>&1"
echo   Started.

echo.
echo ================================================================
echo  All services launched. Logs -> %VAULT%\Logs\
echo ================================================================
