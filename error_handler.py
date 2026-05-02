"""
error_handler.py
================
Centralized error handling for Silver Tier AI Employee.
Gold Tier PDF Section 7 — Comprehensive Error Recovery.

5 Error Categories:
  1. TRANSIENT  - Network timeouts, rate limits, temporary API issues
  2. AUTH       - OAuth expired, credentials missing, permission denied
  3. LOGIC      - Invalid task format, missing fields, business rule violations
  4. DATA       - Corrupt files, JSON parse errors, encoding issues
  5. SYSTEM     - Out of memory, disk full, process crashes

Usage:
    from error_handler import with_retry, classify_error, ErrorCategory, apply_recovery

    @with_retry(max_attempts=4, component="gmail_watcher")
    def my_api_call():
        ...

    category = classify_error(exception)
    apply_recovery(category, "orchestrator", exception, task_file=path)
"""

import os
import json
import time
import logging
import functools
import traceback
import shutil
from enum import Enum
from pathlib import Path
from datetime import datetime
from typing import Callable, Any, Optional

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
BASE_DIR   = Path(os.getenv("BASE_DIR",   "D:/Digital_FTEs/Silver Tier"))
VAULT_PATH = Path(os.getenv("VAULT_PATH", "D:/Digital_FTEs/Silver Tier/AI_Employee_Vault"))

LOGS_DIR        = VAULT_PATH / "Logs"
ERRORS_LOG      = LOGS_DIR / "errors.json"
ALERTS_DIR      = VAULT_PATH / "Alerts"
QUARANTINE_DIR  = VAULT_PATH / "Quarantine"
NEEDS_REVIEW_DIR = VAULT_PATH / "Needs_Review"

for _d in [LOGS_DIR, ALERTS_DIR, QUARANTINE_DIR, NEEDS_REVIEW_DIR]:
    _d.mkdir(parents=True, exist_ok=True)

log = logging.getLogger("error_handler")


# ---------------------------------------------------------------------------
# Error Categories
# ---------------------------------------------------------------------------
class ErrorCategory(Enum):
    TRANSIENT = "transient"   # Retry — will likely resolve itself
    AUTH      = "auth"        # Re-authenticate — credentials issue
    LOGIC     = "logic"       # Fix task/data — won't resolve by retrying
    DATA      = "data"        # Quarantine — corrupted or malformed data
    SYSTEM    = "system"      # Alert — infrastructure level issue


# Recovery strategy per category
RECOVERY_STRATEGY = {
    ErrorCategory.TRANSIENT: "retry_with_backoff",
    ErrorCategory.AUTH:      "re_authenticate",
    ErrorCategory.LOGIC:     "move_to_needs_review",
    ErrorCategory.DATA:      "quarantine_file",
    ErrorCategory.SYSTEM:    "alert_and_queue",
}


# ---------------------------------------------------------------------------
# Error classification patterns
# ---------------------------------------------------------------------------
_TRANSIENT_PATTERNS = [
    "timeout", "timed out", "connection reset", "connection refused",
    "temporarily unavailable", "rate limit", "too many requests",
    "503", "504", "502", "network", "ssl", "eof occurred",
    "broken pipe", "remote disconnected", "connection aborted",
    "service unavailable", "gateway", "read timeout",
]

_AUTH_PATTERNS = [
    "unauthorized", "403", "401", "forbidden", "invalid_grant",
    "token expired", "token_expired", "credentials", "permission denied",
    "insufficient permission", "access denied", "authentication",
    "login failed", "not authenticated", "invalid credentials",
    "authenticationerror", "invalidgrant",
]

_DATA_PATTERNS = [
    "json", "decode", "encode", "utf-8", "unicode", "parse",
    "malformed", "corrupt", "invalid syntax", "unexpected token",
    "not valid json", "decodeerror", "jsondecodeerror",
]

_SYSTEM_PATTERNS = [
    "memory", "disk", "no space", "out of memory", "oom",
    "killed", "segfault", "segmentation", "stack overflow",
    "cannot allocate", "resource unavailable", "too many open files",
    "oserror", "permissionerror", "winerror",
]


def classify_error(exc: Exception, context: str = "") -> ErrorCategory:
    """
    Classify an exception into one of the 5 error categories.
    Checks patterns in priority order: AUTH > SYSTEM > DATA > TRANSIENT > LOGIC.
    """
    msg = f"{type(exc).__name__} {str(exc)} {context}".lower()

    if any(p in msg for p in _AUTH_PATTERNS):
        return ErrorCategory.AUTH

    if any(p in msg for p in _SYSTEM_PATTERNS):
        return ErrorCategory.SYSTEM

    if any(p in msg for p in _DATA_PATTERNS):
        return ErrorCategory.DATA

    if any(p in msg for p in _TRANSIENT_PATTERNS):
        return ErrorCategory.TRANSIENT

    return ErrorCategory.LOGIC


# ---------------------------------------------------------------------------
# Error logging
# ---------------------------------------------------------------------------
def log_error(
    category: ErrorCategory,
    component: str,
    error: Exception,
    context: dict = None,
    recovery_action: str = None,
) -> dict:
    """
    Log a structured error entry to Logs/errors.json.
    Also creates alert files for AUTH and SYSTEM errors.
    """
    entry = {
        "timestamp":       datetime.utcnow().isoformat() + "Z",
        "category":        category.value,
        "component":       component,
        "error_type":      type(error).__name__,
        "error_message":   str(error),
        "traceback":       traceback.format_exc(),
        "context":         context or {},
        "recovery_action": recovery_action or RECOVERY_STRATEGY[category],
        "resolved":        False,
    }

    # Append to errors.json (keep last 1000)
    entries = []
    if ERRORS_LOG.exists():
        try:
            entries = json.loads(ERRORS_LOG.read_text(encoding="utf-8"))
        except Exception:
            entries = []
    entries.append(entry)
    ERRORS_LOG.write_text(
        json.dumps(entries[-1000:], indent=2, ensure_ascii=False),
        encoding="utf-8"
    )

    log.error(f"[{category.value.upper()}] {component}: {error}")

    # Create alert file for high-severity errors
    if category in (ErrorCategory.AUTH, ErrorCategory.SYSTEM):
        _create_alert_file(category, component, str(error))

    return entry


def _create_alert_file(category: ErrorCategory, component: str, message: str) -> None:
    """Write an alert .md file to /Alerts/ for critical errors."""
    ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    alert_file = ALERTS_DIR / f"ALERT_{ts}_{component}_{category.value}.md"

    severity = "CRITICAL" if category == ErrorCategory.SYSTEM else "HIGH"
    if category == ErrorCategory.AUTH:
        next_steps = "- Re-run gmail_auth.js or relevant OAuth flow\n- Check credentials.json / token.json"
    else:
        next_steps = "- Check disk space: `df -h`\n- Check PM2: `pm2 status`\n- Review Logs/health.json"

    content = f"""# Alert: {category.value.upper()} Error — {component}
timestamp: {datetime.utcnow().isoformat()}Z
category: {category.value}
component: {component}
severity: {severity}
status: open

## Error
```
{message}
```

## Recommended Action
`{RECOVERY_STRATEGY[category]}`

## Next Steps
{next_steps}
- Review Logs/errors.json for full traceback
- After fixing, delete this file or change status to: resolved
"""
    try:
        alert_file.write_text(content, encoding="utf-8")
        log.info(f"Alert file created: {alert_file.name}")
    except Exception as e:
        log.warning(f"Could not write alert file: {e}")


# ---------------------------------------------------------------------------
# Retry decorator with exponential backoff
# ---------------------------------------------------------------------------
def with_retry(
    max_attempts: int = 4,
    base_delay: float = 1.0,
    retryable_categories: tuple = (ErrorCategory.TRANSIENT,),
    component: str = "unknown",
):
    """
    Decorator: retry on transient errors with exponential backoff.
    Delays: 1s → 2s → 4s → 8s (doubles each retry, up to max_attempts).

    Args:
        max_attempts:          Total tries including first attempt (default 4)
        base_delay:            Initial backoff in seconds (doubles each retry)
        retryable_categories:  Error categories that trigger a retry
        component:             Name for error logging context
    """
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        def wrapper(*args, **kwargs) -> Any:
            last_exc = None
            for attempt in range(1, max_attempts + 1):
                try:
                    return func(*args, **kwargs)
                except Exception as exc:
                    last_exc = exc
                    category = classify_error(exc)

                    if attempt == max_attempts or category not in retryable_categories:
                        log_error(
                            category, component or func.__name__, exc,
                            context={"attempt": attempt, "max_attempts": max_attempts},
                        )
                        raise

                    delay = base_delay * (2 ** (attempt - 1))
                    log.warning(
                        f"[{category.value}] {func.__name__} attempt {attempt}/{max_attempts} "
                        f"failed: {exc}. Retrying in {delay:.0f}s..."
                    )
                    time.sleep(delay)
            raise last_exc
        return wrapper
    return decorator


# ---------------------------------------------------------------------------
# Recovery strategy executor
# ---------------------------------------------------------------------------
def apply_recovery(
    category: ErrorCategory,
    component: str,
    error: Exception,
    task_file: Optional[Path] = None,
    queue_payload: Optional[dict] = None,
    queue_type: str = "email",
) -> str:
    """
    Apply the recovery strategy for the given error category.
    Returns a string describing the action taken.
    """
    strategy = RECOVERY_STRATEGY[category]

    if strategy == "retry_with_backoff":
        # Retries are handled by @with_retry decorator
        return "retried"

    elif strategy == "re_authenticate":
        _create_alert_file(category, component, str(error))
        if task_file and task_file.exists():
            _move_to_needs_review(task_file, "auth_error", str(error))
        return "moved_to_needs_review_auth"

    elif strategy == "move_to_needs_review":
        if task_file and task_file.exists():
            _move_to_needs_review(task_file, "logic_error", str(error))
        return "moved_to_needs_review"

    elif strategy == "quarantine_file":
        if task_file and task_file.exists():
            _quarantine_file(task_file, str(error))
        return "quarantined"

    elif strategy == "alert_and_queue":
        _create_alert_file(category, component, str(error))
        if queue_payload:
            try:
                from graceful_degradation import queue_failed_action
                queue_failed_action(queue_type, payload=queue_payload, reason=str(error))
            except ImportError:
                log.warning("graceful_degradation not available for queuing")
        return "alerted_and_queued"

    return "no_action"


def _move_to_needs_review(task_file: Path, reason: str, error_msg: str) -> None:
    """Move a task file to /Needs_Review/ with error annotation."""
    dest = NEEDS_REVIEW_DIR / task_file.name
    try:
        content = task_file.read_text(encoding="utf-8")
        annotated = f"<!-- ERROR: {reason} — {error_msg} -->\n<!-- Moved by error_handler at {datetime.utcnow().isoformat()}Z -->\n\n{content}"
        dest.write_text(annotated, encoding="utf-8")
        task_file.unlink()
        log.info(f"Moved to Needs_Review: {task_file.name}")
    except Exception as e:
        log.error(f"Could not move to Needs_Review: {e}")


def _quarantine_file(task_file: Path, error_msg: str) -> None:
    """Move a corrupted file to /Quarantine/ with error sidecar."""
    dest = QUARANTINE_DIR / task_file.name
    try:
        shutil.move(str(task_file), str(dest))
        sidecar = QUARANTINE_DIR / f"{task_file.stem}_ERROR.txt"
        sidecar.write_text(
            f"Quarantined: {datetime.utcnow().isoformat()}Z\nReason: {error_msg}\n",
            encoding="utf-8"
        )
        log.info(f"Quarantined: {task_file.name}")
    except Exception as e:
        log.error(f"Could not quarantine file: {e}")


# ---------------------------------------------------------------------------
# Quick self-test
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    logging.basicConfig(level=logging.DEBUG)
    print("=== Error Handler Self-Test ===\n")

    tests = [
        (ConnectionError("Connection reset by peer"),        "TRANSIENT"),
        (PermissionError("403 Insufficient Permission"),      "AUTH"),
        (MemoryError("Out of memory"),                        "SYSTEM"),
        (json.JSONDecodeError("Unexpected token", "", 0),     "DATA"),
        (ValueError("Missing required field: to"),            "LOGIC"),
    ]

    all_pass = True
    for exc, expected in tests:
        got = classify_error(exc)
        status = "PASS" if got.value == expected.lower() else "FAIL"
        if status == "FAIL":
            all_pass = False
        print(f"  [{status}] {type(exc).__name__}: expected={expected}, got={got.value.upper()}")

    print(f"\n{'All tests passed!' if all_pass else 'Some tests FAILED.'}")

    # Test retry decorator
    call_count = [0]
    @with_retry(max_attempts=3, base_delay=0.1, component="self_test")
    def flaky():
        call_count[0] += 1
        if call_count[0] < 3:
            raise ConnectionError("Simulated timeout")
        return "success"

    print("\n=== Retry Decorator Test ===")
    try:
        result = flaky()
        print(f"  [PASS] Succeeded after {call_count[0]} attempts: {result}")
    except Exception as e:
        print(f"  [FAIL] {e}")
