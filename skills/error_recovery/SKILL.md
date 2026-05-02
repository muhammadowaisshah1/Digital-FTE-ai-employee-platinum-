# Skill: Error Recovery & Graceful Degradation
**Category:** Infrastructure
**Gold Tier Requirement:** PDF Section 7
**Files:** `error_handler.py`, `graceful_degradation.py`, `alert_notifier.py`, `health_check.py`

---

## Overview

The Silver Tier AI Employee implements comprehensive error recovery so that no action is permanently lost when a service is unavailable or a transient failure occurs.

---

## Error Categories (5 Types)

| # | Category  | Trigger                                  | Recovery Strategy         |
|---|-----------|------------------------------------------|---------------------------|
| 1 | TRANSIENT | Network timeout, rate limit, 503/504     | Retry with exponential backoff |
| 2 | AUTH      | OAuth expired, 401/403, invalid_grant    | Alert + move to Needs_Review   |
| 3 | LOGIC     | Missing fields, invalid task format      | Move to Needs_Review           |
| 4 | DATA      | JSON parse error, corrupted file         | Quarantine file                |
| 5 | SYSTEM    | Disk full, OOM, process crash            | Alert + queue action           |

---

## Retry Decorator

```python
from error_handler import with_retry

@with_retry(max_attempts=4, base_delay=1.0, component="gmail_watcher")
def call_gmail_api():
    # Retries: 1s → 2s → 4s → 8s
    ...
```

Retry delays: **1s → 2s → 4s → 8s** (exponential backoff, doubles each attempt).
Only TRANSIENT errors trigger retries. AUTH/LOGIC/DATA/SYSTEM fail immediately after classification.

---

## Graceful Degradation (Queue System)

When a service is down, actions are **queued** instead of failing:

```
/Vault/Queue/
  emails/     ← queued email sends
  invoices/   ← queued invoice operations
  posts/      ← queued LinkedIn posts
```

```python
from graceful_degradation import send_or_queue_email, queue_counts, auto_restore_queues

# Smart send: queues if MCP is down
send_or_queue_email("user@example.com", "Subject", "Body")

# Check what's queued
counts = queue_counts()  # → {"email": 2, "invoice": 0, "post": 1}

# Drain queues when services restore
auto_restore_queues()
```

### Per-Service Behavior

| Service Down            | Behavior                                      |
|-------------------------|-----------------------------------------------|
| Gmail API               | Emails queued to Queue/emails/               |
| LinkedIn                | Posts queued to Queue/posts/                 |
| Odoo                    | Invoices queued to Queue/invoices/           |
| Claude Code unavailable | Watchers keep collecting tasks to Needs_Action/ |

---

## Health Check (Every 5 Minutes)

`health_check.py` runs as a PM2 process on a 5-minute loop:

```bash
python health_check.py --status       # Print status table
python health_check.py --loop         # Loop every 5 minutes
python health_check.py --dry-run      # Check without restarting
```

**Checks:**
- All 7 PM2 processes (orchestrator, watchers, approval-handler, health-check itself)
- Disk space (warn >85%, critical >95%)
- Memory (warn >85%, critical >95%)
- CPU (warn >80%, critical >95%)
- External services: Gmail API, LinkedIn, Email MCP
- Queue sizes

**Auto-actions:**
- Restarts downed processes automatically
- Sends desktop notification after 2 consecutive failures
- Drains queues when services restore
- Writes to `Logs/health.json`

---

## Alert System

Three alert channels for critical errors:

| Channel        | Trigger                      | File Location          |
|----------------|------------------------------|------------------------|
| Desktop toast  | WARNING and above            | (none — Windows popup) |
| Alert .md file | HIGH and CRITICAL            | `/Alerts/ALERT_*.md`   |
| Email          | CRITICAL only (if configured) | Sent via Gmail MCP    |

```python
from alert_notifier import notify, notify_critical, notify_service_down

notify("Task failed", severity="HIGH", component="orchestrator")
notify_critical("Gmail auth expired", component="gmail_watcher")
notify_service_down("linkedin")  # HIGH severity
```

**Alert files** live in `/Vault/Alerts/`. Mark `status: resolved` or delete when fixed.

---

## Vault Folders Added

| Folder          | Purpose                                        |
|-----------------|------------------------------------------------|
| `/Queue/emails/` | Queued email sends (retry when MCP restores) |
| `/Queue/invoices/` | Queued invoice ops (Odoo integration)      |
| `/Queue/posts/`  | Queued LinkedIn posts                         |
| `/Quarantine/`  | Corrupted/malformed files                      |
| `/Needs_Review/` | Logic errors needing human review            |
| `/Alerts/`      | Open alert files for critical errors           |

---

## Logs Written

| File                  | Contents                               |
|-----------------------|----------------------------------------|
| `Logs/errors.json`    | All classified errors with traceback   |
| `Logs/health.json`    | Health check results (last 500)        |
| `Logs/health_check.log` | Health check activity log            |

---

## PM2 Process

```javascript
// ecosystem.config.js
{
  name: 'health-check',
  script: 'health_check.py',
  args: '--loop --interval 300',  // every 5 minutes
  cron_restart: '*/5 * * * *',    // backup cron trigger
}
```

Start with all other processes:
```bash
pm2 start ecosystem.config.js
pm2 logs health-check --lines 20
```

---

## Testing Error Recovery

```bash
# 1. Test error classification
python error_handler.py

# 2. Test queue system + service checks
python graceful_degradation.py

# 3. Test alert notifier
python alert_notifier.py --test

# 4. Run full health check
python health_check.py --status

# 5. Simulate transient failure recovery
#    a. Stop email MCP: kill node process
#    b. Send email task — should queue instead of fail
#    c. Restart node/MCP
#    d. Run health_check — should drain queue automatically
```

---

## Integration Points

- **`orchestrator.py`:** Uses `@with_retry` on `_call_email_mcp`, queues on failure via `queue_failed_action`
- **`gmail_watcher.py`:** `@with_retry` wraps Gmail API calls
- **`base_watcher.py`:** Error loop catches exceptions, classifies, and logs
- **`health_check.py`:** Calls `auto_restore_queues()` when services come back online
- **`alert_notifier.py`:** Called by both `error_handler.py` and `health_check.py`
