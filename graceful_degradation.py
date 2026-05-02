"""
graceful_degradation.py
========================
Queue-based graceful degradation for Silver Tier AI Employee.
Gold Tier PDF Section 7 — Graceful Degradation.

When a downstream service is unavailable (Gmail API, LinkedIn, Odoo),
actions are queued to /Vault/Queue/ instead of failing hard.
When service restores, queue is automatically drained.

Queue folders:
  /Vault/Queue/emails/    — queued email sends
  /Vault/Queue/invoices/  — queued invoice operations
  /Vault/Queue/posts/     — queued social media posts

Watchers keep collecting while services are down:
  "Claude Code unavailable → watchers keep collecting" (per spec)

Usage:
    from graceful_degradation import queue_failed_action, auto_restore_queues, queue_counts

    # When service is down — queue instead of fail
    queue_failed_action("email", payload={"to": "...", "subject": "...", "body": "..."})

    # When service restores — drain the queue
    summary = auto_restore_queues()
"""

import os
import sys
import json
import logging
import subprocess
from pathlib import Path
from datetime import datetime
from typing import Callable, Optional

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
BASE_DIR   = Path(os.getenv("BASE_DIR",   "D:/Digital_FTEs/Silver Tier"))
VAULT_PATH = Path(os.getenv("VAULT_PATH", "D:/Digital_FTEs/Silver Tier/AI_Employee_Vault"))

QUEUE_DIR     = VAULT_PATH / "Queue"
EMAIL_QUEUE   = QUEUE_DIR  / "emails"
INVOICE_QUEUE = QUEUE_DIR  / "invoices"
POST_QUEUE    = QUEUE_DIR  / "posts"

QUEUE_DIRS = {
    "email":   EMAIL_QUEUE,
    "invoice": INVOICE_QUEUE,
    "post":    POST_QUEUE,
}

# MCP email server path
EMAIL_MCP_SERVER = BASE_DIR / "mcp-servers" / "email-mcp" / "index.js"

log = logging.getLogger("graceful_degradation")


# ---------------------------------------------------------------------------
# Ensure queue directories exist
# ---------------------------------------------------------------------------
def _ensure_queue_dirs() -> None:
    for d in QUEUE_DIRS.values():
        d.mkdir(parents=True, exist_ok=True)

_ensure_queue_dirs()


# ---------------------------------------------------------------------------
# Service health checks
# ---------------------------------------------------------------------------
def _check_gmail_api() -> bool:
    """Ping Gmail API endpoint to check reachability."""
    try:
        import urllib.request
        urllib.request.urlopen("https://gmail.googleapis.com/", timeout=5)
        return True
    except Exception:
        return False


def _check_linkedin() -> bool:
    """Check if LinkedIn is reachable."""
    try:
        import urllib.request
        urllib.request.urlopen("https://www.linkedin.com/", timeout=5)
        return True
    except Exception:
        return False


def _check_email_mcp() -> bool:
    """Check if the local email MCP Node.js server responds."""
    if not EMAIL_MCP_SERVER.exists():
        return False
    try:
        result = subprocess.run(
            ["node", str(EMAIL_MCP_SERVER)],
            input='{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}\n',
            capture_output=True, text=True, timeout=10,
            encoding="utf-8", errors="replace",
        )
        return "send_email" in result.stdout
    except Exception:
        return False


SERVICE_CHECKS: dict[str, Callable[[], bool]] = {
    "email":    _check_email_mcp,
    "gmail":    _check_gmail_api,
    "linkedin": _check_linkedin,
}


def is_service_up(service: str) -> bool:
    """Return True if the named service is currently reachable."""
    checker = SERVICE_CHECKS.get(service)
    if not checker:
        return True  # Unknown service — assume up
    try:
        result = checker()
        log.debug(f"Service check [{service}]: {'UP' if result else 'DOWN'}")
        return result
    except Exception as e:
        log.warning(f"Service check failed for {service}: {e}")
        return False


def check_all_services() -> dict[str, bool]:
    """Check all registered services. Returns {name: is_up} dict."""
    return {name: is_service_up(name) for name in SERVICE_CHECKS}


# ---------------------------------------------------------------------------
# Queue actions (when service is down)
# ---------------------------------------------------------------------------
def queue_failed_action(
    action_type: str,
    payload: dict,
    reason: str = "service_unavailable",
    source_file: Optional[str] = None,
) -> Path:
    """
    Save a failed action to the appropriate queue folder for later retry.

    Args:
        action_type: "email", "invoice", or "post"
        payload:     Action data (varies by type)
        reason:      Why it was queued (for diagnostics)
        source_file: Original task file path (for traceability)

    Returns:
        Path to the queue file created
    """
    queue_dir = QUEUE_DIRS.get(action_type, QUEUE_DIR)
    queue_dir.mkdir(parents=True, exist_ok=True)

    ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S_%f")[:21]
    queue_file = queue_dir / f"QUEUED_{ts}_{action_type}.json"

    entry = {
        "queued_at":    datetime.utcnow().isoformat() + "Z",
        "action_type":  action_type,
        "reason":       reason,
        "source_file":  source_file,
        "payload":      payload,
        "attempts":     0,
        "last_attempt": None,
        "last_error":   None,
        "status":       "pending",
    }

    queue_file.write_text(json.dumps(entry, indent=2, ensure_ascii=False), encoding="utf-8")
    log.info(f"Queued {action_type} action → {queue_file.name} (reason: {reason})")
    return queue_file


# ---------------------------------------------------------------------------
# Process queue (when service restores)
# ---------------------------------------------------------------------------
def process_queue(action_type: str, send_fn: Callable[[dict], bool]) -> dict:
    """
    Drain all pending items from the given action queue.

    Args:
        action_type: "email", "invoice", or "post"
        send_fn:     Function(payload) → True on success

    Returns:
        Summary: {processed, succeeded, failed, still_pending}
    """
    queue_dir = QUEUE_DIRS.get(action_type)
    if not queue_dir or not queue_dir.exists():
        return {"processed": 0, "succeeded": 0, "failed": 0, "still_pending": 0}

    queue_files = sorted(queue_dir.glob("QUEUED_*.json"))
    results = {"processed": 0, "succeeded": 0, "failed": 0, "still_pending": 0}

    for queue_file in queue_files:
        try:
            entry = json.loads(queue_file.read_text(encoding="utf-8"))
        except Exception as e:
            log.error(f"Cannot read queue file {queue_file.name}: {e}")
            continue

        if entry.get("status") != "pending":
            continue

        results["processed"] += 1
        entry["attempts"] += 1
        entry["last_attempt"] = datetime.utcnow().isoformat() + "Z"

        try:
            success = send_fn(entry["payload"])
            if success:
                entry["status"] = "completed"
                results["succeeded"] += 1
                log.info(f"Queue item completed: {queue_file.name}")
            else:
                entry["status"] = "failed"
                results["failed"] += 1
                log.warning(f"Queue send_fn returned False: {queue_file.name}")
        except Exception as exc:
            entry["status"] = "failed"
            entry["last_error"] = str(exc)
            results["failed"] += 1
            log.error(f"Queue processing error [{queue_file.name}]: {exc}")

        queue_file.write_text(json.dumps(entry, indent=2, ensure_ascii=False), encoding="utf-8")

    # Count still-pending
    results["still_pending"] = sum(
        1 for f in queue_dir.glob("QUEUED_*.json")
        if _read_status(f) == "pending"
    )

    log.info(
        f"Queue [{action_type}]: processed={results['processed']}, "
        f"ok={results['succeeded']}, failed={results['failed']}, "
        f"still_pending={results['still_pending']}"
    )
    return results


def _read_status(f: Path) -> str:
    try:
        return json.loads(f.read_text(encoding="utf-8")).get("status", "unknown")
    except Exception:
        return "unknown"


def queue_counts() -> dict[str, int]:
    """Return count of pending items per queue type."""
    counts = {}
    for name, queue_dir in QUEUE_DIRS.items():
        if not queue_dir.exists():
            counts[name] = 0
            continue
        try:
            counts[name] = sum(
                1 for f in queue_dir.glob("QUEUED_*.json")
                if _read_status(f) == "pending"
            )
        except Exception:
            counts[name] = -1
    return counts


# ---------------------------------------------------------------------------
# Smart send helpers: queue if down, send if up
# ---------------------------------------------------------------------------
def send_or_queue_email(
    to: str,
    subject: str,
    body: str,
    source_file: str = None,
) -> bool:
    """
    Try to send email via MCP. Queue it if service is down.
    Returns True if sent immediately, False if queued (not an error).
    """
    if not is_service_up("email"):
        log.warning("Email MCP down — queuing email for later")
        queue_failed_action(
            "email",
            payload={"to": to, "subject": subject, "body": body},
            reason="email_mcp_unavailable",
            source_file=source_file,
        )
        return False

    try:
        if str(BASE_DIR) not in sys.path:
            sys.path.insert(0, str(BASE_DIR))
        from orchestrator import _call_email_mcp
        result = _call_email_mcp("send_email", {"to": to, "subject": subject, "body": body})
        if result.get("success"):
            log.info(f"Email sent: {to}")
            return True
        else:
            err = result.get("error", "unknown")
            log.error(f"Email send failed: {err} — queuing")
            queue_failed_action(
                "email",
                payload={"to": to, "subject": subject, "body": body},
                reason=f"send_failed: {err}",
                source_file=source_file,
            )
            return False
    except Exception as exc:
        log.error(f"Email exception: {exc} — queuing")
        queue_failed_action(
            "email",
            payload={"to": to, "subject": subject, "body": body},
            reason=str(exc),
            source_file=source_file,
        )
        return False


def post_or_queue_linkedin(
    post_title: str,
    post_body: str,
    source_file: str = None,
) -> bool:
    """
    Queue a LinkedIn post if LinkedIn is unreachable.
    Returns True if LinkedIn is up (poster cron will handle it), False if queued.
    """
    if not is_service_up("linkedin"):
        log.warning("LinkedIn unreachable — queuing post")
        queue_failed_action(
            "post",
            payload={"title": post_title, "body": post_body},
            reason="linkedin_unreachable",
            source_file=source_file,
        )
        return False
    log.info("LinkedIn reachable — linkedin_poster.py cron will handle posting")
    return True


# ---------------------------------------------------------------------------
# Auto-restore: drain all queues when services recover
# ---------------------------------------------------------------------------
def auto_restore_queues() -> dict:
    """
    Called when services are detected as restored (by health_check.py).
    Drains all pending queue items across all queue types.
    Returns summary per queue type.
    """
    summary = {}

    # --- Email queue ---
    if is_service_up("email"):
        log.info("Email service UP — draining email queue...")
        try:
            if str(BASE_DIR) not in sys.path:
                sys.path.insert(0, str(BASE_DIR))
            from orchestrator import _call_email_mcp

            def _send(payload: dict) -> bool:
                r = _call_email_mcp("send_email", payload)
                return r.get("success", False)

            summary["email"] = process_queue("email", _send)
        except Exception as e:
            summary["email"] = {"error": str(e)}
    else:
        summary["email"] = {"skipped": "service still down"}

    # --- Post queue ---
    if is_service_up("linkedin"):
        log.info("LinkedIn UP — marking queued posts as pending_poster (cron will send)...")
        restored = 0
        for f in sorted(POST_QUEUE.glob("QUEUED_*.json")):
            try:
                entry = json.loads(f.read_text(encoding="utf-8"))
                if entry.get("status") == "pending":
                    entry["status"] = "pending_poster"
                    f.write_text(json.dumps(entry, indent=2), encoding="utf-8")
                    restored += 1
            except Exception:
                pass
        summary["post"] = {"marked_for_poster": restored}
    else:
        summary["post"] = {"skipped": "linkedin still down"}

    # --- Invoice queue: log pending count (Odoo integration placeholder) ---
    inv_pending = queue_counts().get("invoice", 0)
    summary["invoice"] = {"pending": inv_pending, "note": "Odoo integration pending"}

    log.info(f"Auto-restore completed: {summary}")
    return summary


# ---------------------------------------------------------------------------
# CLI: check queue status
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)-8s | %(message)s")

    print("\n=== Silver Tier — Graceful Degradation Status ===\n")

    # Service checks
    print("Service Status:")
    for svc, up in check_all_services().items():
        status = "UP   [OK]" if up else "DOWN [!!]"
        print(f"  {svc:15s}  {status}")

    # Queue counts
    print("\nQueue Pending Items:")
    for q_type, count in queue_counts().items():
        print(f"  {q_type:10s}  {count} pending")

    print()
