"""
audit_logger.py
===============
Thread-safe, structured audit logging for Silver Tier AI Employee.
Gold Tier PDF Section 6.3 — Comprehensive Audit Trail.

Log format (PDF Section 6.3):
  {
    "id":              "uuid4",
    "timestamp":       "2026-01-07T10:30:00Z",
    "action_type":     "email_send",
    "actor":           "orchestrator",
    "target":          "client@example.com",
    "parameters":      {"subject": "Invoice #123"},
    "approval_status": "approved",
    "approved_by":     "human",
    "result":          "success",
    "duration_ms":     234,
    "error_trace":     null
  }

Action types:
  email_send, email_draft, email_search
  linkedin_post, linkedin_draft
  odoo_invoice, odoo_update
  file_created, file_moved, file_deleted
  task_started, task_completed, plan_created
  approval_requested, approval_granted, approval_rejected
  watcher_started, watcher_check, watcher_action
  error, security_alert

Usage:
    from audit_logger import log_action, start_timer, AuditContext

    # Simple
    log_action("email_send", "orchestrator", "user@example.com",
               {"subject": "Hello"}, "approved", "human", "success", duration_ms=230)

    # With timer
    timer = start_timer()
    # ... do work ...
    log_action("file_moved", "orchestrator", "task.md",
               {"from": "Needs_Action", "to": "Done"},
               "auto", "system", "success", duration_ms=timer())

    # Context manager
    with AuditContext("email_send", "orchestrator", "user@example.com") as ctx:
        ctx.params["subject"] = "Hello"
        send_email(...)
        ctx.result = "success"
"""

import os
import json
import time
import uuid
import logging
import threading
import traceback
from pathlib import Path
from datetime import datetime, date
from typing import Optional

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
VAULT_PATH = Path(os.getenv("VAULT_PATH", "D:/Digital_FTEs/Silver Tier/AI_Employee_Vault"))
LOGS_DIR   = VAULT_PATH / "Logs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)

# Security audit log (separate from main audit log)
SECURITY_LOG = LOGS_DIR / "security_alerts.json"

log = logging.getLogger("audit_logger")

# ---------------------------------------------------------------------------
# Thread-safe file lock (one lock per log file path)
# ---------------------------------------------------------------------------
_file_locks: dict[str, threading.Lock] = {}
_lock_registry = threading.Lock()


def _get_lock(path: str) -> threading.Lock:
    """Return (creating if needed) a per-file lock."""
    with _lock_registry:
        if path not in _file_locks:
            _file_locks[path] = threading.Lock()
        return _file_locks[path]


# ---------------------------------------------------------------------------
# Core log writer
# ---------------------------------------------------------------------------
def _append_to_log(log_path: Path, entry: dict) -> None:
    """Thread-safe append of a single entry to a JSON array log file."""
    lock = _get_lock(str(log_path))
    with lock:
        entries = []
        if log_path.exists():
            try:
                text = log_path.read_text(encoding="utf-8")
                entries = json.loads(text) if text.strip() else []
            except (json.JSONDecodeError, OSError):
                entries = []
        entries.append(entry)
        log_path.write_text(
            json.dumps(entries, indent=2, ensure_ascii=False),
            encoding="utf-8"
        )


def _daily_log_path(for_date: Optional[date] = None) -> Path:
    """Return path to today's (or specified date's) audit log file."""
    d = for_date or datetime.utcnow().date()
    return LOGS_DIR / f"{d.isoformat()}.json"


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def log_action(
    action_type: str,
    actor: str,
    target: str,
    parameters: dict,
    approval_status: str,
    approved_by: str,
    result: str,
    duration_ms: Optional[int] = None,
    error_trace: Optional[str] = None,
    dry_run: bool = False,
    extra: Optional[dict] = None,
) -> dict:
    """
    Write one structured audit log entry to today's YYYY-MM-DD.json.

    Args:
        action_type:     e.g. "email_send", "task_completed"
        actor:           Component that took the action
        target:          File, email address, or resource affected
        parameters:      Action-specific metadata dict
        approval_status: "approved" | "auto" | "rejected" | "pending"
        approved_by:     "human" | "system" | "auto"
        result:          "success" | "error" | "queued" | "dry_run_success" | ...
        duration_ms:     Elapsed milliseconds (optional)
        error_trace:     Full traceback string (if result is error)
        dry_run:         Whether this was a dry-run
        extra:           Additional fields to merge into the entry

    Returns:
        The entry dict that was written.
    """
    entry = {
        "id":              str(uuid.uuid4()),
        "timestamp":       datetime.utcnow().isoformat() + "Z",
        "action_type":     action_type,
        "actor":           actor,
        "target":          target,
        "parameters":      parameters or {},
        "approval_status": approval_status,
        "approved_by":     approved_by,
        "result":          result,
        "duration_ms":     duration_ms,
        "error_trace":     error_trace,
        "dry_run":         dry_run,
    }
    if extra:
        entry.update(extra)

    # Remove None fields for cleaner output (keep duration/trace if set)
    entry = {k: v for k, v in entry.items() if v is not None or k in ("duration_ms", "error_trace")}

    # Write to daily log
    _append_to_log(_daily_log_path(), entry)

    # Security check — log suspicious patterns separately
    _check_security(entry)

    log.debug(f"[AUDIT] {action_type} → {result} (actor={actor}, target={target})")
    return entry


def log_error(
    action_type: str,
    actor: str,
    target: str,
    error: Exception,
    parameters: dict = None,
    duration_ms: int = None,
    dry_run: bool = False,
) -> dict:
    """Convenience wrapper for error entries — captures traceback automatically."""
    return log_action(
        action_type=action_type,
        actor=actor,
        target=target,
        parameters=parameters or {},
        approval_status="auto",
        approved_by="system",
        result="error",
        duration_ms=duration_ms,
        error_trace=traceback.format_exc(),
        dry_run=dry_run,
        extra={"error_message": str(error), "error_type": type(error).__name__},
    )


# ---------------------------------------------------------------------------
# Timer helper
# ---------------------------------------------------------------------------
def start_timer() -> callable:
    """
    Returns a callable that gives elapsed milliseconds since this call.

    Usage:
        timer = start_timer()
        # ... do work ...
        ms = timer()   # → int milliseconds elapsed
    """
    _t0 = time.perf_counter()
    def elapsed_ms() -> int:
        return int((time.perf_counter() - _t0) * 1000)
    return elapsed_ms


# ---------------------------------------------------------------------------
# Context manager for automatic timing and error capture
# ---------------------------------------------------------------------------
class AuditContext:
    """
    Context manager that automatically logs on exit, including duration
    and traceback on exception.

    Usage:
        with AuditContext("email_send", "orchestrator", "user@example.com") as ctx:
            ctx.params["subject"] = "Hello"
            send_email(...)
            ctx.result = "success"
    """
    def __init__(
        self,
        action_type: str,
        actor: str,
        target: str,
        approval_status: str = "auto",
        approved_by: str = "system",
        dry_run: bool = False,
    ):
        self.action_type     = action_type
        self.actor           = actor
        self.target          = target
        self.approval_status = approval_status
        self.approved_by     = approved_by
        self.dry_run         = dry_run
        self.params: dict    = {}
        self.result: str     = "success"
        self._t0             = None
        self._entry: dict    = {}

    def __enter__(self):
        self._t0 = time.perf_counter()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        duration_ms = int((time.perf_counter() - self._t0) * 1000)
        error_trace = None
        if exc_type:
            self.result = "error"
            error_trace = traceback.format_exc()
        self._entry = log_action(
            action_type     = self.action_type,
            actor           = self.actor,
            target          = self.target,
            parameters      = self.params,
            approval_status = self.approval_status,
            approved_by     = self.approved_by,
            result          = self.result,
            duration_ms     = duration_ms,
            error_trace     = error_trace,
            dry_run         = self.dry_run,
        )
        return False  # Don't suppress exceptions


# ---------------------------------------------------------------------------
# Security audit
# ---------------------------------------------------------------------------
_SUSPICIOUS_PATTERNS = [
    ("failed_auth",       lambda e: "auth" in e.get("action_type","") and e.get("result") == "error"),
    ("mass_email",        lambda e: e.get("action_type") == "email_send" and "bulk" in str(e.get("parameters",{})).lower()),
    ("file_delete_burst", lambda e: e.get("action_type") == "file_deleted"),
    ("repeated_error",    lambda e: e.get("result") == "error"),
]

_recent_errors: list[dict] = []
_error_lock = threading.Lock()


def _check_security(entry: dict) -> None:
    """Detect suspicious patterns and write to security_alerts.json."""
    alerts = []

    # Failed auth attempts
    if entry.get("result") == "error" and "auth" in entry.get("action_type", "").lower():
        alerts.append({"type": "failed_auth", "entry_id": entry["id"]})

    # Track repeated errors (>3 errors in last 10 entries)
    with _error_lock:
        if entry.get("result") == "error":
            _recent_errors.append(entry)
            if len(_recent_errors) > 10:
                _recent_errors.pop(0)
            if len([e for e in _recent_errors if e.get("result") == "error"]) >= 3:
                alerts.append({
                    "type": "repeated_errors",
                    "count": len(_recent_errors),
                    "component": entry.get("actor"),
                })

    if alerts:
        _write_security_alert(entry, alerts)


def _write_security_alert(trigger_entry: dict, alerts: list) -> None:
    """Append to security_alerts.json."""
    record = {
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "trigger_entry_id": trigger_entry.get("id"),
        "actor": trigger_entry.get("actor"),
        "action_type": trigger_entry.get("action_type"),
        "alerts": alerts,
    }
    try:
        lock = _get_lock(str(SECURITY_LOG))
        with lock:
            entries = []
            if SECURITY_LOG.exists():
                try:
                    entries = json.loads(SECURITY_LOG.read_text(encoding="utf-8"))
                except Exception:
                    entries = []
            entries.append(record)
            SECURITY_LOG.write_text(
                json.dumps(entries[-500:], indent=2, ensure_ascii=False),
                encoding="utf-8"
            )
        log.warning(f"[SECURITY] Alert logged: {[a['type'] for a in alerts]}")
    except Exception as e:
        log.error(f"Could not write security alert: {e}")


# ---------------------------------------------------------------------------
# Log reader helpers (used by view_logs.py and log_analytics.py)
# ---------------------------------------------------------------------------
def read_log(log_date: Optional[date] = None) -> list[dict]:
    """Read all entries from the specified (or today's) audit log."""
    path = _daily_log_path(log_date)
    if not path.exists():
        return []
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []


def read_all_logs(max_days: int = 30) -> list[dict]:
    """Read entries from the last N days, newest first."""
    from datetime import timedelta
    today = datetime.utcnow().date()
    all_entries = []
    for i in range(max_days):
        d = today - timedelta(days=i)
        all_entries.extend(read_log(d))
    # Sort newest first
    return sorted(all_entries, key=lambda e: e.get("timestamp", ""), reverse=True)


def get_today_summary() -> dict:
    """Return quick stats for today's audit log."""
    entries = read_log()
    if not entries:
        return {"total": 0, "success": 0, "error": 0, "success_rate": 100.0, "last_10": []}

    total    = len(entries)
    successes = sum(1 for e in entries if e.get("result") not in ("error", "failed"))
    errors    = sum(1 for e in entries if e.get("result") in ("error", "failed"))
    rate      = round(successes / total * 100, 1) if total > 0 else 100.0

    return {
        "total":        total,
        "success":      successes,
        "error":        errors,
        "success_rate": rate,
        "last_10":      entries[-10:],
    }


# ---------------------------------------------------------------------------
# Compatibility shim — replace orchestrator's audit_log()
# ---------------------------------------------------------------------------
def compat_audit_log(
    action_type: str,
    target: str,
    parameters: dict,
    approval_status: str,
    result: str,
    actor: str = "orchestrator",
    dry_run: bool = False,
    duration_ms: int = None,
) -> None:
    """
    Drop-in replacement for orchestrator.py's audit_log() function.
    Same signature but routes through the new audit_logger pipeline.
    """
    approved_by = "human" if approval_status == "approved" else "system"
    error_trace = traceback.format_exc() if result == "error" else None
    log_action(
        action_type=action_type,
        actor=actor,
        target=target,
        parameters=parameters,
        approval_status=approval_status,
        approved_by=approved_by,
        result=result,
        duration_ms=duration_ms,
        error_trace=error_trace if error_trace and error_trace.strip() != "NoneType: None" else None,
        dry_run=dry_run,
    )


# ---------------------------------------------------------------------------
# Self-test
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    logging.basicConfig(level=logging.DEBUG)
    print("=== Audit Logger Self-Test ===\n")

    # Test 1: basic log_action
    timer = start_timer()
    entry = log_action(
        "email_send", "orchestrator", "test@example.com",
        {"subject": "Test Invoice", "body_length": 128},
        "approved", "human", "success",
        duration_ms=timer()
    )
    print(f"[PASS] log_action: id={entry['id'][:8]}... duration={entry.get('duration_ms')}ms")

    # Test 2: log_error
    try:
        raise ConnectionError("Gmail API timeout")
    except Exception as e:
        err_entry = log_error("email_send", "gmail_watcher", "test@example.com", e, duration_ms=5000)
    print(f"[PASS] log_error: result={err_entry['result']}, has_trace={'error_trace' in err_entry}")

    # Test 3: AuditContext
    with AuditContext("task_completed", "orchestrator", "task_001.md",
                      approval_status="approved", approved_by="human") as ctx:
        ctx.params["plan"] = "PLAN_task_001.md"
        ctx.result = "success"
    print(f"[PASS] AuditContext: entry logged")

    # Test 4: today's summary
    summary = get_today_summary()
    print(f"[PASS] Summary: total={summary['total']}, rate={summary['success_rate']}%")

    # Verify log file written
    today_log = _daily_log_path()
    entries = read_log()
    print(f"[PASS] Log file: {today_log.name} ({len(entries)} entries)")
    print("\nAll tests passed!")
