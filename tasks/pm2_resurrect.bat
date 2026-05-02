@echo off
:: PM2 auto-start on Windows logon
:: Called by Task Scheduler — restores all saved PM2 processes
::
:: Requires: pm2 save was run at least once after pm2 start ecosystem.config.js

:: Wait for network to be available
ping -n 11 127.0.0.1 >nul 2>&1

cd /d "D:\Digital_FTEs\Silver Tier"
call pm2 resurrect >> "D:\Digital_FTEs\Silver Tier\pm2-logs\pm2-resurrect.log" 2>&1
