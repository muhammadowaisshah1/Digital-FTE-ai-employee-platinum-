"""
alert_notifier.py
==================
Centralized alert notification for Silver Tier AI Employee.
Gold Tier PDF Section 7 — Alert Notification.

Alert channels:
  1. Desktop notification (Windows toast / plyer)
  2. Email notification (via Gmail MCP) for critical errors
  3. Alert file in /Vault/Alerts/ for persistent tracking

Severity levels:
  INFO     — informational, no action needed
  WARNING  — degraded state, may recover
  HIGH     — requires attention soon
  CRITICAL — requires immediate action

Usage:
    from alert_notifier import notify, notify_critical, notify_service_down

    notify("Email sent", severity="INFO", component="orchestrator")
    notify_critical("Gmail API auth failure", component="gmail_watcher")
    notify_service_down("linkedin", details="Session expired")
"""

import os
import json
import logging
import subprocess
from pathlib import Path
from datetime import datetime
from typing import Optional

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
BASE_DIR    = Path(os.getenv("BASE_DIR",   "D:/Digital_FTEs/Silver Tier"))
VAULT_PATH  = Path(os.getenv("VAULT_PATH", "D:/Digital_FTEs/Silver Tier/AI_Employee_Vault"))
ALERTS_DIR  = VAULT_PATH / "Alerts"
LOGS_DIR    = VAULT_PATH / "Logs"

ALERTS_DIR.mkdir(parents=True, exist_ok=True)
LOGS_DIR.mkdir(parents=True, exist_ok=True)

# Critical alerts are emailed to this address (set to None to disable)
ALERT_EMAIL_TO = os.getenv("ALERT_EMAIL_TO", "")

log = logging.getLogger("alert_notifier")

SEVERITY_LEVELS = ("INFO", "WARNING", "HIGH", "CRITICAL")


# ---------------------------------------------------------------------------
# Desktop notification
# ---------------------------------------------------------------------------
def _desktop_notify(title: str, message: str, severity: str = "WARNING") -> None:
    """Send a Windows desktop notification."""
    # Try plyer first
    try:
        from plyer import notification
        notification.notify(
            title=title,
            message=message[:256],
            app_name="AI Employee",
            timeout=10,
        )
        return
    except Exception:
        pass

    # Fallback: PowerShell balloon tip
    try:
        icon = "Error" if severity == "CRITICAL" else "Warning"
        ps = (
            f'Add-Type -AssemblyName System.Windows.Forms; '
            f'$n = New-Object System.Windows.Forms.NotifyIcon; '
            f'$n.Icon = [System.Drawing.SystemIcons]::{icon}; '
            f'$n.Visible = $true; '
            f'$n.ShowBalloonTip(8000, "{title}", "{message[:200]}", '
            f'[System.Windows.Forms.ToolTipIcon]::{icon})'
        )
        subprocess.Popen(
            ["powershell", "-WindowStyle", "Hidden", "-Command", ps],
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except Exception as e:
        log.debug(f"Desktop notification failed: {e}")


# ---------------------------------------------------------------------------
# Alert file
# ---------------------------------------------------------------------------
def _write_alert_file(
    title: str,
    message: str,
    severity: str,
    component: str,
    details: str = "",
) -> Path:
    """Write a structured alert .md file to /Alerts/."""
    ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    safe_component = component.replace(" ", "_").replace("/", "_")
    alert_file = ALERTS_DIR / f"ALERT_{ts}_{severity}_{safe_component}.md"

    content = f"""# Alert: {title}
timestamp: {datetime.utcnow().isoformat()}Z
severity: {severity}
component: {component}
status: open

## Message
{message}

{('## Details\n' + details) if details else ''}

## Next Steps
- Review `Logs/errors.json` for full context
- Check PM2 status: `pm2 status`
- After resolving, change status to: resolved or delete this file
"""
    try:
        alert_file.write_text(content, encoding="utf-8")
        log.info(f"Alert file: {alert_file.name}")
    except Exception as e:
        log.warning(f"Could not write alert file: {e}")
    return alert_file


# ---------------------------------------------------------------------------
# Email alert (critical only)
# ---------------------------------------------------------------------------
def _email_alert(title: str, message: str, component: str) -> None:
    """Send an email alert for critical failures."""
    if not ALERT_EMAIL_TO:
        log.debug("No ALERT_EMAIL_TO configured — skipping email alert")
        return

    mcp_server = BASE_DIR / "mcp-servers" / "email-mcp" / "index.js"
    if not mcp_server.exists():
        log.warning("Email MCP server not found — cannot send alert email")
        return

    gmail_creds = os.getenv("GMAIL_CREDS", str(BASE_DIR / "credentials.json"))
    gmail_token = os.getenv("GMAIL_TOKEN", str(BASE_DIR / "token.json"))

    _MCP_INIT = (
        '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}\n'
    )
    tool_request = json.dumps({
        "jsonrpc": "2.0", "id": 2,
        "method": "tools/call",
        "params": {
            "name": "send_email",
            "arguments": {
                "to": ALERT_EMAIL_TO,
                "subject": f"[AI Employee CRITICAL] {title}",
                "body": f"Component: {component}\n\n{message}\n\nTimestamp: {datetime.utcnow().isoformat()}Z",
            }
        }
    }) + "\n"

    try:
        result = subprocess.run(
            ["node", str(mcp_server)],
            input=_MCP_INIT + tool_request,
            capture_output=True, text=True, timeout=30,
            encoding="utf-8", errors="replace",
            env={**os.environ, "GMAIL_CREDENTIALS": gmail_creds, "GMAIL_TOKEN": gmail_token},
        )
        if "messageId" in result.stdout:
            log.info(f"Alert email sent to {ALERT_EMAIL_TO}")
        else:
            log.warning(f"Alert email may have failed. stderr: {result.stderr[:200]}")
    except Exception as e:
        log.warning(f"Alert email exception: {e}")


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def notify(
    message: str,
    severity: str = "WARNING",
    component: str = "system",
    title: str = None,
    details: str = "",
    desktop: bool = True,
    alert_file: bool = True,
) -> dict:
    """
    Send a notification through configured channels.

    Args:
        message:    Short notification message
        severity:   INFO | WARNING | HIGH | CRITICAL
        component:  Source component name
        title:      Alert title (defaults to severity + component)
        details:    Extended details for alert file
        desktop:    Whether to send desktop notification
        alert_file: Whether to write to /Alerts/

    Returns:
        Dict with channels used and alert file path
    """
    severity = severity.upper()
    if severity not in SEVERITY_LEVELS:
        severity = "WARNING"

    effective_title = title or f"AI Employee — {severity}: {component}"
    log.log(
        logging.CRITICAL if severity == "CRITICAL" else
        logging.WARNING  if severity in ("HIGH", "WARNING") else
        logging.INFO,
        f"[{severity}] {component}: {message}"
    )

    result = {"severity": severity, "component": component, "channels": []}

    # Desktop notification for WARNING and above
    if desktop and severity in ("WARNING", "HIGH", "CRITICAL"):
        _desktop_notify(effective_title, message, severity)
        result["channels"].append("desktop")

    # Alert file for HIGH and CRITICAL
    if alert_file and severity in ("HIGH", "CRITICAL"):
        path = _write_alert_file(effective_title, message, severity, component, details)
        result["alert_file"] = str(path)
        result["channels"].append("alert_file")

    # Email for CRITICAL only
    if severity == "CRITICAL" and ALERT_EMAIL_TO:
        _email_alert(effective_title, message, component)
        result["channels"].append("email")

    return result


def notify_critical(message: str, component: str = "system", details: str = "") -> dict:
    """Shorthand for critical alerts — desktop + alert file + email."""
    return notify(message, severity="CRITICAL", component=component, details=details)


def notify_service_down(service: str, details: str = "") -> dict:
    """Notify that a service is down — HIGH severity."""
    msg = f"{service} service is DOWN — actions will be queued until restored"
    return notify(msg, severity="HIGH", component=service, details=details)


def notify_service_restored(service: str, queue_drained: int = 0) -> dict:
    """Notify that a service has been restored."""
    msg = f"{service} service RESTORED"
    if queue_drained:
        msg += f" — {queue_drained} queued action(s) processed"
    return notify(msg, severity="INFO", component=service, desktop=False, alert_file=False)


def notify_health_check(
    summary: str,
    watchers: dict,
    resources: dict = None,
) -> dict:
    """Send health check notification if any services are down."""
    if summary == "all_ok":
        return {"severity": "INFO", "channels": []}

    # Build message
    down = [name for name, info in watchers.items() if info.get("status") != "running"]
    msg = f"Health check: {summary}. Down: {', '.join(down) if down else 'none'}"
    details_parts = []
    if resources:
        details_parts.append(f"Disk: {resources.get('disk_percent', '?')}% | "
                             f"Memory: {resources.get('memory_percent', '?')}% | "
                             f"CPU: {resources.get('cpu_percent', '?')}%")
    for name, info in watchers.items():
        if info.get("status") != "running":
            details_parts.append(f"  {name}: {info}")

    return notify(
        msg,
        severity="HIGH" if summary == "partial_failure" else "CRITICAL",
        component="health_check",
        details="\n".join(details_parts),
    )


def list_open_alerts() -> list[dict]:
    """Return all open alert files from /Alerts/."""
    alerts = []
    for f in sorted(ALERTS_DIR.glob("ALERT_*.md"), reverse=True):
        try:
            content = f.read_text(encoding="utf-8")
            # Quick parse of header fields
            alert = {"file": f.name, "path": str(f)}
            for line in content.splitlines()[:10]:
                for field in ("timestamp", "severity", "component", "status"):
                    if line.startswith(f"{field}:"):
                        alert[field] = line.split(":", 1)[1].strip()
            if alert.get("status", "open") == "open":
                alerts.append(alert)
        except Exception:
            pass
    return alerts


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import argparse
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)-8s | %(message)s")

    parser = argparse.ArgumentParser(description="AI Employee Alert Notifier")
    parser.add_argument("--list", action="store_true", help="List open alerts")
    parser.add_argument("--test", action="store_true", help="Send a test notification")
    args = parser.parse_args()

    if args.list:
        alerts = list_open_alerts()
        if alerts:
            print(f"\nOpen alerts ({len(alerts)}):")
            for a in alerts:
                print(f"  [{a.get('severity','?')}] {a.get('component','?')} — {a.get('timestamp','?')}")
        else:
            print("No open alerts.")

    elif args.test:
        print("Sending test notification...")
        result = notify("Test alert from alert_notifier.py", severity="WARNING", component="self_test")
        print(f"Channels used: {result['channels']}")
    else:
        parser.print_help()
