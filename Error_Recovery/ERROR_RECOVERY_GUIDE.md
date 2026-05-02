# Error Recovery Guide
## Silver Tier AI Employee — Comprehensive Error Handling

**File:** `error_handler.py` (project root)
**Gold Tier PDF Section:** 7 — Error Recovery & Graceful Degradation
**Last Updated:** 2026-03-05

---

## Overview

Every action in the AI Employee pipeline can fail. The error recovery system ensures:
- **No action is permanently lost** — failures queue, quarantine, or escalate
- **Transient failures auto-retry** — network blips resolve themselves
- **Human is alerted** — auth failures and system errors create alert files
- **Audit trail is always written** — even errors are logged with full traceback

---

## The 5 Error Categories

| # | Category  | What It Means                              | Recovery Action               |
|---|-----------|--------------------------------------------|-------------------------------|
| 1 | TRANSIENT | Network timeout, rate limit, 502/503/504   | Retry with exponential backoff |
| 2 | AUTH      | OAuth expired, 401/403, `invalid_grant`    | Alert + move to `/Needs_Review/` |
| 3 | LOGIC     | Missing fields, invalid task format        | Move to `/Needs_Review/`      |
| 4 | DATA      | JSON parse error, corrupt/malformed file   | Quarantine to `/Quarantine/`  |
| 5 | SYSTEM    | Disk full, out of memory, process crash    | Alert + queue action          |

---

## Retry Logic (Exponential Backoff)

TRANSIENT errors are automatically retried up to **4 times** before failing permanently.

```
Attempt 1 → fails → wait 1s
Attempt 2 → fails → wait 2s
Attempt 3 → fails → wait 4s
Attempt 4 → fails → log error + raise
```

**Decorator usage:**
```python
from error_handler import with_retry

@with_retry(max_attempts=4, base_delay=1.0, component="gmail_watcher")
def call_gmail_api():
    # Will auto-retry on ConnectionError, TimeoutError, HTTP 503, rate limits, etc.
    response = gmail.send(...)
    return response
```

**Manual classification + recovery:**
```python
from error_handler import classify_error, apply_recovery, ErrorCategory

try:
    send_email(to, subject, body)
except Exception as e:
    category = classify_error(e)
    action = apply_recovery(category, "orchestrator", e, task_file=task_path)
    print(f"Recovery: {action}")  # e.g. "moved_to_needs_review"
```

---

## Error Classification Rules

The classifier checks the exception message and type in priority order:

```
AUTH check first  → "403", "unauthorized", "invalid_grant", "token expired"
SYSTEM check next → "memory", "disk", "no space", "oserror"
DATA check next   → "json", "parse", "utf-8", "corrupt", "malformed"
TRANSIENT check   → "timeout", "connection reset", "rate limit", "503", "504"
LOGIC = default   → anything not matched above
```

**Test the classifier:**
```bash
python error_handler.py
# Runs 5 self-tests: ConnectionError, PermissionError, MemoryError, JSONDecodeError, ValueError
```

---

## Alert Files

Critical errors (AUTH and SYSTEM) automatically create alert `.md` files:

```
AI_Employee_Vault/Alerts/
└── ALERT_20260305_143022_gmail_watcher_auth.md
```

**Alert file contents:**
```markdown
# Alert: AUTH Error — gmail_watcher
severity: HIGH
category: auth
status: open

## Error
401 Insufficient Permission: ...

## Recommended Action
`re_authenticate`

## Next Steps
- Re-run gmail_auth.js
- Check credentials.json / token.json
```

**When you fix the issue:** Delete the alert file or change `status: open` → `status: resolved`.

---

## Vault Folders Used by Error Recovery

| Folder                         | Purpose                                                  |
|--------------------------------|----------------------------------------------------------|
| `AI_Employee_Vault/Alerts/`    | Open alert files — AUTH and SYSTEM critical errors       |
| `AI_Employee_Vault/Quarantine/` | DATA errors — corrupted/malformed files with sidecar     |
| `AI_Employee_Vault/Needs_Review/` | LOGIC and AUTH tasks needing human inspection         |
| `AI_Employee_Vault/Logs/errors.json` | All classified errors with full traceback (last 1000) |

---

## Error Log Format

Every error is written to `Logs/errors.json` in this format:

```json
{
  "timestamp":       "2026-03-05T14:30:22Z",
  "category":        "transient",
  "component":       "gmail_watcher",
  "error_type":      "ConnectionError",
  "error_message":   "Connection reset by peer",
  "traceback":       "Traceback (most recent call last):\n  ...",
  "context":         {"attempt": 3, "max_attempts": 4},
  "recovery_action": "retry_with_backoff",
  "resolved":        false
}
```

---

## Integration with Other Components

| Component           | How It Uses Error Recovery                                    |
|---------------------|---------------------------------------------------------------|
| `orchestrator.py`   | `@with_retry` on `_call_email_mcp()`; queues on final failure |
| `gmail_watcher.py`  | `@with_retry` wraps all Gmail API calls                       |
| `ralph_wiggum_hook.py` | Logs errors per iteration; continues loop on transient    |
| `health_check.py`   | Reads `errors.json`, creates desktop alerts for SYSTEM errors |
| `audit_logger.py`   | `log_error()` captures traceback for every failed action      |

---

## Common Scenarios & Resolutions

### Gmail API Goes Down
**Symptom:** `TRANSIENT` errors, emails not sending
**What happens:** Auto-retried 4×, then queued to `Queue/emails/`
**Resolution:** Gmail auto-restores; `health_check.py` drains the queue

### OAuth Token Expires
**Symptom:** `AUTH` error — `invalid_grant` or `401`
**What happens:** Alert file created, task moved to `Needs_Review/`
**Resolution:** Re-run `node gmail_auth.js`, re-process the task

### Task File Corrupted
**Symptom:** `DATA` error — `JSONDecodeError`
**What happens:** File quarantined to `Quarantine/` with error sidecar
**Resolution:** Fix or recreate the file, re-add to `Needs_Action/`

### LinkedIn Rate Limited
**Symptom:** `TRANSIENT` — `429 Too Many Requests`
**What happens:** Retry after backoff; if still failing, queued to `Queue/posts/`
**Resolution:** Automatic after rate limit window resets (usually 15 minutes)

### Disk Full
**Symptom:** `SYSTEM` — `No space left on device`
**What happens:** CRITICAL alert created, action queued
**Resolution:** Free disk space; `health_check.py` alerts at >85% disk usage
**Prevention:** Log rotation keeps `ralph_wiggum.log` ≤500 KB; logs capped at 1000 entries

---

## Quick Reference

```bash
# View all open alerts
ls AI_Employee_Vault/Alerts/

# View recent errors
python -c "import json; data=json.load(open('AI_Employee_Vault/Logs/errors.json')); [print(e['category'], e['error_message'][:60]) for e in data[-5:]]"

# View quarantined files
ls AI_Employee_Vault/Quarantine/

# Run error handler self-test (5 classification tests + retry test)
python error_handler.py

# Check error counts by category
python -c "
import json
data = json.load(open('AI_Employee_Vault/Logs/errors.json'))
from collections import Counter
print(Counter(e['category'] for e in data))
"
```
