@echo off
echo Starting AI Employee Watchers...
echo.

cd /d "D:\Digital_FTEs\Bronze Tier"

start "Gmail Watcher" cmd /k "set VAULT_PATH=D:\Digital_FTEs\Bronze Tier\AI_Employee_Vault && set GMAIL_CREDS=D:\Digital_FTEs\Bronze Tier\credentials.json && python gmail_watcher.py"

timeout /t 2 /nobreak >nul

start "File Watcher" cmd /k "set VAULT_PATH=D:\Digital_FTEs\Bronze Tier\AI_Employee_Vault && set GMAIL_CREDS=D:\Digital_FTEs\Bronze Tier\credentials.json && python file_watcher.py"

echo Both watchers started in separate windows.
