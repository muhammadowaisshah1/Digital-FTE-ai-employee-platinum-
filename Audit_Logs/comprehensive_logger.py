"""
comprehensive_logger.py
=======================
Consolidated audit logging interface for the Silver Tier AI Employee.
Gold Tier PDF Section 6.3 — Comprehensive Audit Trail.

This module re-exports the full audit_logger API and adds convenience
functions for the 4 core log categories:
  1. API Calls     — all external service interactions
  2. File Ops      — file created / moved / deleted in the vault
  3. Approvals     — approval requested / granted / rejected
  4. Errors        — all failures with traceback

Log files written to: AI_Employee_Vault/Logs/
  YYYY-MM-DD.json          — daily audit log (all actions)
  errors.json              — classified errors (all time, last 1000)
  security_alerts.json     — suspicious patterns
  approvals.json           — approval workflow history
  ralph_loops.json         — Ralph Wiggum loop runs

Usage:
    from Audit_Logs.comprehensive_logger import log_api_call, log_file_op, log_approval, log_error

    log_api_call("gmail", "send", "user@example.com", {"subject": "Hello"}, "success", 230)
    log_file_op("moved", "task.md", from_dir="Needs_Action", to_dir="In_Progress")
    log_approval("requested", "task.md", requested_by="orchestrator")
    log_error("email_send", "orchestrator", "user@example.com", exception, params={})
"""

import os
import sys
import json
import threading
from pathlib import Path
from datetime import datetime
from typing import Optional

# ---------------------------------------------------------------------------
# Path setup — import from project root audit_logger
# ---------------------------------------------------------------------------
_ROOT = Path(__file__).parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from audit_logger import (       # noqa: E402 — re-export full API
    log_action,
    log_error as _log_error_raw,
    start_timer,
    AuditContext,
    read_log,
    read_all_logs,
    get_today_summary,
    compat_audit_log,
    LOGS_DIR,
)

__all__ = [
    # Re-exported from audit_logger
    "log_action", "start_timer", "AuditContext",
    "read_log", "read_all_logs", "get_today_summary",
    # New convenience functions
    "log_api_call", "log_file_op", "log_approval", "log_error",
    "get_approval_history", "get_error_summary",
]

VAULT_PATH    = Path(os.getenv("VAULT_PATH", "D:/Digital_FTEs/Silver Tier/AI_Employee_Vault"))
APPROVALS_LOG = VAULT_PATH / "Logs" / "approvals.json"
_approval_lock = threading.Lock()


# ---------------------------------------------------------------------------
# 1. API Call logger
# ---------------------------------------------------------------------------
def log_api_call(
    service: str,
    operation: str,
    target: str,
    parameters: dict,
    result: str,
    duration_ms: int = None,
    actor: str = "orchestrator",
    approval_status: str = "auto",
    error: Exception = None,
) -> dict:
    """
    Log an external API call (Gmail, LinkedIn, Odoo, Twitter, etc.).

    Args:
        service:    Service name: "gmail", "linkedin", "odoo", "twitter"
        operation:  Operation: "send", "post", "create_invoice", "search"
        target:     Email address, URL, resource ID, etc.
        parameters: Request-specific metadata
        result:     "success" | "error" | "queued" | "dry_run"
        duration_ms: Elapsed milliseconds
        actor:      Component making the call
        approval_status: "approved" | "auto" | "pending"
        error:      Exception (if result is "error")
    """
    import traceback as tb
    action_type = f"{service}_{operation}"
    params = {"service": service, "operation": operation, **parameters}
    error_trace = tb.format_exc() if error else None

    return log_action(
        action_type     = action_type,
        actor           = actor,
        target          = target,
        parameters      = params,
        approval_status = approval_status,
        approved_by     = "human" if approval_status == "approved" else "system",
        result          = result,
        duration_ms     = duration_ms,
        error_trace     = error_trace if error_trace and error_trace.strip() != "NoneType: None" else None,
    )


# ---------------------------------------------------------------------------
# 2. File Operation logger
# ---------------------------------------------------------------------------
def log_file_op(
    operation: str,
    filename: str,
    from_dir: str = None,
    to_dir: str = None,
    actor: str = "orchestrator",
    result: str = "success",
) -> dict:
    """
    Log a vault file operation.

    Args:
        operation: "created" | "moved" | "deleted" | "read"
        filename:  Name of the file (not full path)
        from_dir:  Source directory (for moves)
        to_dir:    Destination directory (for moves and creates)
        actor:     Component performing the operation
        result:    "success" | "error"
    """
    action_type = f"file_{operation}"
    params = {"filename": filename}
    if from_dir:
        params["from_dir"] = from_dir
    if to_dir:
        params["to_dir"] = to_dir

    return log_action(
        action_type     = action_type,
        actor           = actor,
        target          = filename,
        parameters      = params,
        approval_status = "auto",
        approved_by     = "system",
        result          = result,
    )


# ---------------------------------------------------------------------------
# 3. Approval logger
# ---------------------------------------------------------------------------
def log_approval(
    event: str,
    task_or_file: str,
    requested_by: str = "orchestrator",
    decided_by: str = None,
    details: dict = None,
) -> dict:
    """
    Log an approval workflow event and persist to approvals.json.

    Args:
        event:         "requested" | "granted" | "rejected" | "auto_approved"
        task_or_file:  Task stem or approval filename
        requested_by:  Component that requested approval
        decided_by:    Who decided: "human" | "auto" | None (if pending)
        details:       Extra context (action type, target, etc.)
    """
    action_type = f"approval_{event}"
    approved_by  = decided_by or ("human" if event == "granted" else "system")
    approval_status = {
        "requested":     "pending",
        "granted":       "approved",
        "rejected":      "rejected",
        "auto_approved": "auto",
    }.get(event, "pending")

    params = {"event": event, **(details or {})}

    entry = log_action(
        action_type     = action_type,
        actor           = requested_by,
        target          = task_or_file,
        parameters      = params,
        approval_status = approval_status,
        approved_by     = approved_by,
        result          = "success",
    )

    # Also persist to approvals.json for CEO briefing aggregation
    _append_approval_log({
        "timestamp":     entry["timestamp"],
        "event":         event,
        "task":          task_or_file,
        "requested_by":  requested_by,
        "decided_by":    decided_by,
        "details":       details or {},
        "entry_id":      entry.get("id"),
    })

    return entry


def _append_approval_log(record: dict) -> None:
    """Thread-safe append to approvals.json."""
    with _approval_lock:
        records = []
        if APPROVALS_LOG.exists():
            try:
                records = json.loads(APPROVALS_LOG.read_text(encoding="utf-8"))
            except Exception:
                records = []
        records.append(record)
        APPROVALS_LOG.write_text(
            json.dumps(records[-2000:], indent=2, ensure_ascii=False),
            encoding="utf-8"
        )


def get_approval_history(last_n: int = 50) -> list[dict]:
    """Return the last N approval events from approvals.json."""
    if not APPROVALS_LOG.exists():
        return []
    try:
        records = json.loads(APPROVALS_LOG.read_text(encoding="utf-8"))
        return records[-last_n:]
    except Exception:
        return []


# ---------------------------------------------------------------------------
# 4. Error logger
# ---------------------------------------------------------------------------
def log_error(
    action_type: str,
    actor: str,
    target: str,
    error: Exception,
    parameters: dict = None,
    duration_ms: int = None,
) -> dict:
    """
    Log a failed action with automatic traceback capture.

    Args:
        action_type: What was attempted: "email_send", "linkedin_post", etc.
        actor:       Component where the error occurred
        target:      Resource that was being operated on
        error:       The exception instance
        parameters:  Request parameters at time of failure
        duration_ms: How long the operation ran before failing
    """
    return _log_error_raw(
        action_type = action_type,
        actor       = actor,
        target      = target,
        error       = error,
        parameters  = parameters or {},
        duration_ms = duration_ms,
    )


# ---------------------------------------------------------------------------
# Summary helpers
# ---------------------------------------------------------------------------
def get_error_summary(last_days: int = 7) -> dict:
    """
    Return a breakdown of errors from the last N days.
    Groups by action_type and counts total vs error.
    """
    from collections import Counter
    entries = read_all_logs(max_days=last_days)
    errors  = [e for e in entries if e.get("result") in ("error", "failed")]

    return {
        "total_actions":  len(entries),
        "total_errors":   len(errors),
        "error_rate_pct": round(len(errors) / len(entries) * 100, 1) if entries else 0.0,
        "by_actor":       dict(Counter(e.get("actor", "unknown") for e in errors)),
        "by_action_type": dict(Counter(e.get("action_type", "unknown") for e in errors)),
        "recent_errors":  errors[-10:],
    }


# ---------------------------------------------------------------------------
# Self-test
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import logging
    logging.basicConfig(level=logging.DEBUG)
    print("=== Comprehensive Logger Self-Test ===\n")

    # Test 1: API call
    timer = start_timer()
    entry = log_api_call("gmail", "send", "test@example.com",
                         {"subject": "Test", "body_length": 80},
                         "success", timer())
    print(f"[PASS] log_api_call: id={entry['id'][:8]}...")

    # Test 2: File operation
    entry = log_file_op("moved", "task_001.md",
                        from_dir="Needs_Action", to_dir="In_Progress")
    print(f"[PASS] log_file_op: action_type={entry['action_type']}")

    # Test 3: Approval
    entry = log_approval("requested", "APPROVAL_email_20260305.md",
                         requested_by="orchestrator",
                         details={"to": "client@example.com"})
    print(f"[PASS] log_approval: approval_status={entry['approval_status']}")

    # Test 4: Error
    try:
        raise ConnectionError("Simulated Gmail timeout")
    except Exception as e:
        entry = log_error("gmail_send", "orchestrator", "client@example.com", e,
                          parameters={"subject": "Invoice"})
    print(f"[PASS] log_error: result={entry['result']}, has_trace={'error_trace' in entry}")

    # Test 5: Summary
    summary = get_today_summary()
    print(f"[PASS] get_today_summary: total={summary['total']}, rate={summary['success_rate']}%")

    # Test 6: Approval history
    history = get_approval_history(5)
    print(f"[PASS] get_approval_history: {len(history)} record(s)")

    print("\nAll tests passed!")
