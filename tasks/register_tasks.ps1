# =============================================================
# register_tasks.ps1
# AI Employee Silver Tier — Register all Task Scheduler tasks
#
# Run ONCE as Administrator from PowerShell:
#   cd "D:\Digital_FTEs\Silver Tier\tasks"
#   Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
#   .\register_tasks.ps1
# =============================================================

$BASE  = "D:\Digital_FTEs\Silver Tier"
$VAULT = "$BASE\AI_Employee_Vault"
$LOGS  = "$VAULT\Logs"
$PYTHON = (Get-Command python).Source

# Ensure Logs dir exists
New-Item -ItemType Directory -Force -Path $LOGS | Out-Null

Write-Host "================================================================"
Write-Host " AI Employee — Silver Tier — Registering Task Scheduler Tasks"
Write-Host "================================================================"
Write-Host ""

# ---------------------------------------------------------------------------
# Helper: register a single task from XML
# ---------------------------------------------------------------------------
function Register-AITask {
    param(
        [string]$Name,
        [string]$XmlFile,
        [string]$Description
    )
    Write-Host "  Registering: $Name ..."
    $xmlPath = Join-Path $PSScriptRoot $XmlFile
    try {
        # Read XML (files are UTF-8), re-register (overwrite if exists)
        $xml = Get-Content -Path $xmlPath -Raw -Encoding UTF8
        Register-ScheduledTask `
            -Xml $xml `
            -TaskName $Name `
            -TaskPath "\AI Employee\" `
            -Force `
            -ErrorAction Stop | Out-Null
        Write-Host "    OK" -ForegroundColor Green
    } catch {
        Write-Host "    FAILED: $_" -ForegroundColor Red
    }
}

# ---------------------------------------------------------------------------
# 1. Startup — all watchers at logon
# ---------------------------------------------------------------------------
Register-AITask `
    -Name        "Startup Watchers" `
    -XmlFile     "startup_watchers.xml" `
    -Description "Start all AI Employee watcher processes at user logon"

# ---------------------------------------------------------------------------
# 2. Health Check — every 30 minutes
# ---------------------------------------------------------------------------
Register-AITask `
    -Name        "Health Check" `
    -XmlFile     "health_check.xml" `
    -Description "Monitor watcher processes and restart if crashed"

# ---------------------------------------------------------------------------
# 3. LinkedIn Poster — every 2 hours
# ---------------------------------------------------------------------------
Register-AITask `
    -Name        "LinkedIn Poster" `
    -XmlFile     "linkedin_poster.xml" `
    -Description "Run linkedin_poster.py every 2 hours"

# ---------------------------------------------------------------------------
# 4. Daily Summary — every day at 8 AM
# ---------------------------------------------------------------------------
Register-AITask `
    -Name        "Daily Summary" `
    -XmlFile     "daily_summary.xml" `
    -Description "Generate daily activity report and update Dashboard.md"

# ---------------------------------------------------------------------------
# 5. PM2 Resurrect — restore all PM2 processes at logon (replaces schedule.bat)
# ---------------------------------------------------------------------------
Write-Host "  Registering: PM2 Resurrect ..."
try {
    $pm2Action = New-ScheduledTaskAction `
        -Execute    'cmd.exe' `
        -Argument   '/c "D:\Digital_FTEs\Silver Tier\tasks\pm2_resurrect.bat"' `
        -WorkingDirectory 'D:\Digital_FTEs\Silver Tier'

    $pm2Trigger  = New-ScheduledTaskTrigger -AtLogOn
    $pm2Settings = New-ScheduledTaskSettingsSet `
        -ExecutionTimeLimit  (New-TimeSpan -Minutes 5) `
        -RestartCount        2 `
        -RestartInterval     (New-TimeSpan -Minutes 1) `
        -StartWhenAvailable

    Register-ScheduledTask `
        -TaskName    'PM2 Resurrect' `
        -TaskPath    '\AI Employee\' `
        -Action      $pm2Action `
        -Trigger     $pm2Trigger `
        -Settings    $pm2Settings `
        -Force `
        -ErrorAction Stop | Out-Null

    Write-Host "    OK" -ForegroundColor Green
} catch {
    Write-Host "    FAILED: $_" -ForegroundColor Red
}

# ---------------------------------------------------------------------------
# Result
# ---------------------------------------------------------------------------
Write-Host ""
Write-Host "================================================================"
Write-Host " Tasks registered under: Task Scheduler > \AI Employee\"
Write-Host ""
Write-Host " To verify:"
Write-Host "   Get-ScheduledTask -TaskPath '\AI Employee\' | Format-Table"
Write-Host ""
Write-Host " To run a task immediately:"
Write-Host "   Start-ScheduledTask -TaskPath '\AI Employee\' -TaskName 'Health Check'"
Write-Host ""
Write-Host " To unregister all:"
Write-Host "   Get-ScheduledTask -TaskPath '\AI Employee\' | Unregister-ScheduledTask -Confirm:`$false"
Write-Host "================================================================"
