# Skill: Comprehensive Audit Logging
**Category:** Infrastructure
**Gold Tier PDF Section:** 6.3 — Audit Trail
**Files:** `audit_logger.py`, `Audit_Logs/comprehensive_logger.py`

---

## Overview

Every action in the Silver Tier AI Employee — API calls, file moves, approvals, errors — is recorded in a structured JSON audit log. The log is the single source of truth for the CEO Briefing, success rate calculations, and security monitoring.

---

## Log Format (PDF Section 6.3)

```json
{
  "id":              "a3f8c2d1-...",
  "timestamp":       "2026-03-05T14:30:22Z",
  "action_type":     "email_send",
  "actor":           "orchestrator",
  "target":          "client@example.com",
  "parameters":      {"subject": "Invoice #1234", "body_length": 245},
  "approval_status": "approved",
  "approved_by":     "human",
  "result":          "success",
  "duration_ms":     234,
  "error_trace":     null
}
```

---

## Log Files

| File | Contents | Max Size |
|------|----------|----------|
| `Logs/YYYY-MM-DD.json` | All actions for that day | Unbounded (rotated daily) |
| `Logs/errors.json` | Classified errors with traceback | Last 1,000 entries |
| `Logs/security_alerts.json` | Suspicious patterns | Last 500 entries |
| `Logs/approvals.json` | Approval workflow history | Last 2,000 entries |
| `Logs/ralph_loops.json` | Ralph Wiggum loop runs | Last 500 entries |

---

## Action Types Logged

### API Calls
| Type | Trigger |
|------|---------|
| `email_send` | Email sent via Gmail MCP |
| `email_draft` | Email draft created |
| `linkedin_post` | LinkedIn post published |
| `linkedin_draft` | LinkedIn post saved to approval |
| `odoo_invoice` | Invoice created in Odoo |
| `odoo_update` | Odoo record updated |
| `twitter_post` | Tweet published |

### File Operations
| Type | Trigger |
|------|---------|
| `file_created` | New task/plan/approval file written |
| `file_moved` | Task moved between vault folders |
| `file_deleted` | File removed from vault |

### Workflow Events
| Type | Trigger |
|------|---------|
| `task_started` | Task moved to `/In_Progress/` |
| `task_completed` | Task moved to `/Done/` |
| `plan_created` | Plan file written by plan_builder |
| `approval_requested` | Approval file written to `/Pending_Approval/` |
| `approval_granted` | Approval file moved to `/Approved/` |
| `approval_rejected` | Approval file moved to `/Rejected/` |
| `ralph_loop_started` | Ralph Wiggum loop begins |
| `ralph_loop_completed` | Ralph Wiggum loop ends |
| `watcher_started` | PM2 watcher process starts |
| `watcher_check` | Watcher polls its source |
| `watcher_action` | Watcher picks up an email/file |

### Error & Security
| Type | Trigger |
|------|---------|
| `error` | Any caught exception |
| `security_alert` | Failed auth, repeated errors, bulk sends |

---

## Usage

### Simple log entry
```python
from audit_logger import log_action, start_timer

timer = start_timer()
# ... do work ...
log_action(
    action_type     = "email_send",
    actor           = "orchestrator",
    target          = "client@example.com",
    parameters      = {"subject": "Invoice #1234"},
    approval_status = "approved",
    approved_by     = "human",
    result          = "success",
    duration_ms     = timer(),
)
```

### Context manager (auto-timing + error capture)
```python
from audit_logger import AuditContext

with AuditContext("linkedin_post", "linkedin_poster", "post_20260305") as ctx:
    ctx.params["content_length"] = 280
    ctx.approval_status = "approved"
    ctx.approved_by = "human"
    publish_post(...)
    ctx.result = "success"
# Logs on exit — captures duration and traceback if exception thrown
```

### 4 convenience functions (from comprehensive_logger)
```python
from Audit_Logs.comprehensive_logger import log_api_call, log_file_op, log_approval, log_error

# 1. API call
log_api_call("gmail", "send", "user@example.com",
             {"subject": "Hello"}, "success", duration_ms=230)

# 2. File operation
log_file_op("moved", "task_001.md",
            from_dir="Needs_Action", to_dir="Done")

# 3. Approval event
log_approval("granted", "APPROVAL_email_task.md",
             decided_by="human", details={"approved_at": "14:32"})

# 4. Error with traceback
try:
    call_api()
except Exception as e:
    log_error("gmail_send", "orchestrator", "client@example.com", e)
```

---

## Reading Logs

```python
from audit_logger import read_log, read_all_logs, get_today_summary

# Today's entries
entries = read_log()

# Last 7 days, newest first
all_entries = read_all_logs(max_days=7)

# Quick stats
summary = get_today_summary()
# → {"total": 24, "success": 16, "error": 8, "success_rate": 66.7}
```

---

## Thread Safety

All log writes use per-file `threading.Lock()` objects. Multiple PM2 processes
(orchestrator, watchers, ralph_wiggum) can write to the same daily log
simultaneously without data corruption.

---

## Security Monitoring

The logger automatically detects and flags suspicious patterns:

| Pattern | Threshold | Action |
|---------|-----------|--------|
| Failed auth attempts | Any | Logged to `security_alerts.json` |
| Repeated errors | ≥3 errors in last 10 entries | Logged to `security_alerts.json` |
| Mass email | `bulk` in parameters | Flagged (not blocked) |

View security alerts:
```bash
python -c "import json; [print(a) for a in json.load(open('AI_Employee_Vault/Logs/security_alerts.json'))[-5:]]"
```

---

## CEO Briefing Integration

The CEO Briefing generator reads audit logs to compute:
- **Success rate** — `(non-error actions / total actions) × 100`
- **Top action types** — most frequent action_type values
- **Activity by component** — grouped by `actor` field
- **Error details** — `result == "error"` entries with traceback snippets

The briefing reads from daily log files matching the current week's date range.

---

## Self-Test

```bash
# Test audit_logger directly (4 tests)
python audit_logger.py

# Test comprehensive_logger (6 tests including all 4 convenience functions)
python Audit_Logs/comprehensive_logger.py

# View today's log summary
python -c "
import sys; sys.path.insert(0,'.')
from audit_logger import get_today_summary
s = get_today_summary()
print(f'Total: {s[\"total\"]} | Success: {s[\"success\"]} | Errors: {s[\"error\"]} | Rate: {s[\"success_rate\"]}%')
"
```

---

## Files

| File | Purpose |
|------|---------|
| `audit_logger.py` | Core logger — thread-safe JSON writer, security monitor |
| `Audit_Logs/comprehensive_logger.py` | Convenience wrappers for 4 log categories |
| `skills/audit_logging/SKILL.md` | This documentation |
| `AI_Employee_Vault/Logs/YYYY-MM-DD.json` | Daily audit logs |
| `AI_Employee_Vault/Logs/errors.json` | Classified error log |
| `AI_Employee_Vault/Logs/approvals.json` | Approval history |
| `AI_Employee_Vault/Logs/security_alerts.json` | Security events |
