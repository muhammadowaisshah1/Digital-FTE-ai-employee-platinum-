"""
cloud_orchestrator.py - Cloud Agent for Platinum-tier Digital FTE
=================================================================
Runs on a remote VM 24/7. Handles DRAFT-ONLY operations for email
and social media domains.

Scope (DRAFT ONLY — never executes final send/post):
  - Watches /Needs_Action/email/   -> creates draft replies
  - Watches /Needs_Action/social/  -> creates draft posts
  - Writes plans to /Plans/<domain>/
  - Creates approval requests in /Pending_Approval/<domain>/
  - Writes status updates to /Updates/ (NOT Dashboard.md)
  - Heartbeat at /Updates/cloud_heartbeat.json

Forbidden (never touches):
  - WhatsApp, payments, banking
  - Dashboard.md (single-writer rule: local agent only)
  - Final send/post execution

Design:
  - claim-by-move: Needs_Action/<domain>/ -> In_Progress/cloud/
  - All created files tagged with `agent: cloud` in frontmatter
  - Polls every 15 seconds
  - Git sync trigger after processing via vault_sync.py --push
  - Graceful shutdown on SIGTERM / SIGINT
"""

import os
import sys
import json
import time
import shutil
import signal
import logging
import argparse
import subprocess
from pathlib import Path
from datetime import datetime, timedelta, timezone
from uuid import uuid4

# ---------------------------------------------------------------------------
# Error recovery integration (same pattern as orchestrator.py)
# ---------------------------------------------------------------------------
try:
    from error_handler import with_retry, classify_error, ErrorCategory, apply_recovery, log_error
    _ERROR_RECOVERY_AVAILABLE = True
except ImportError:
    _ERROR_RECOVERY_AVAILABLE = False

    def with_retry(*a, **kw):
        """Stub decorator when error_handler is unavailable."""
        def decorator(fn):
            return fn
        return decorator

# Audit logger integration (same pattern as orchestrator.py)
try:
    from audit_logger import compat_audit_log as _audit_logger_fn
    _AUDIT_LOGGER_AVAILABLE = True
except ImportError:
    _AUDIT_LOGGER_AVAILABLE = False

# ---------------------------------------------------------------------------
# CONFIGURATION
# ---------------------------------------------------------------------------
VAULT_PATH = Path(os.getenv("VAULT_PATH", "./AI_Employee_Vault"))

NEEDS_ACTION     = VAULT_PATH / "Needs_Action"
IN_PROGRESS      = VAULT_PATH / "In_Progress"
PLANS            = VAULT_PATH / "Plans"
PENDING_APPROVAL = VAULT_PATH / "Pending_Approval"
UPDATES          = VAULT_PATH / "Updates"
LOGS             = VAULT_PATH / "Logs"
DONE             = VAULT_PATH / "Done"

AGENT_NAME       = "cloud"
POLL_INTERVAL    = 15          # seconds between folder scans
MAX_RETRIES      = 3
RETRY_BASE_DELAY = 2.0        # seconds, doubles each attempt

# Domains this agent is allowed to process
ALLOWED_DOMAINS  = ("email", "social")

# Domains this agent must NEVER touch
FORBIDDEN_DOMAINS = ("whatsapp", "payments", "banking", "files")

# DRY_RUN mode — default safe (dry-run). --live flag or env var switches off.
DRY_RUN = os.getenv("DRY_RUN", "true").lower() == "true"

# Path to vault_sync.py for git push after processing
VAULT_SYNC_SCRIPT = Path(os.getenv(
    "VAULT_SYNC_SCRIPT",
    str(Path(__file__).parent / "vault_sync.py")
))

# ---------------------------------------------------------------------------
# LOGGING SETUP
# ---------------------------------------------------------------------------
LOGS.mkdir(parents=True, exist_ok=True)
log_file = LOGS / f"cloud_{datetime.now().strftime('%Y-%m-%d')}.log"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(log_file, encoding="utf-8"),
        logging.StreamHandler(),
    ],
)
logger = logging.getLogger("CloudOrchestrator")

# ---------------------------------------------------------------------------
# GRACEFUL SHUTDOWN
# ---------------------------------------------------------------------------
_shutdown_requested = False


def _handle_signal(signum, frame):
    """Set shutdown flag on SIGTERM / SIGINT."""
    global _shutdown_requested
    sig_name = signal.Signals(signum).name if hasattr(signal, "Signals") else str(signum)
    logger.info(f"Received {sig_name} — shutting down after current cycle.")
    _shutdown_requested = True


signal.signal(signal.SIGINT, _handle_signal)
signal.signal(signal.SIGTERM, _handle_signal)

# ---------------------------------------------------------------------------
# FOLDER INITIALIZATION
# ---------------------------------------------------------------------------

def init_vault():
    """Create all required vault folders if they don't exist."""
    folders = [
        NEEDS_ACTION / "email",
        NEEDS_ACTION / "social",
        IN_PROGRESS / "cloud",
        PLANS / "email",
        PLANS / "social",
        PENDING_APPROVAL / "email",
        PENDING_APPROVAL / "social",
        UPDATES,
        LOGS,
        DONE,
    ]
    for folder in folders:
        folder.mkdir(parents=True, exist_ok=True)
    logger.info("Cloud agent vault folders initialized.")

# ---------------------------------------------------------------------------
# AUDIT LOGGING (mirrors orchestrator.py pattern)
# ---------------------------------------------------------------------------
import time as _time
_task_timers: dict = {}


def audit_log(action_type: str, target: str, parameters: dict,
              approval_status: str, result: str, duration_ms: int = None):
    """Write structured JSON audit log — routes to audit_logger.py if available."""
    if _AUDIT_LOGGER_AVAILABLE:
        if duration_ms is None:
            stem = str(target)
            if stem in _task_timers:
                duration_ms = int((_time.perf_counter() - _task_timers.pop(stem)) * 1000)
        _audit_logger_fn(
            action_type=action_type,
            target=target,
            parameters=parameters,
            approval_status=approval_status,
            result=result,
            actor=AGENT_NAME,
            dry_run=DRY_RUN,
            duration_ms=duration_ms,
        )
    else:
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "action_type": action_type,
            "actor": AGENT_NAME,
            "target": target,
            "parameters": parameters,
            "approval_status": approval_status,
            "approved_by": "system",
            "result": result,
            "dry_run": DRY_RUN,
        }
        log_path = LOGS / f"cloud_{datetime.now().strftime('%Y-%m-%d')}.json"
        entries = []
        if log_path.exists():
            try:
                entries = json.loads(log_path.read_text(encoding="utf-8"))
            except Exception:
                entries = []
        entries.append(entry)
        log_path.write_text(json.dumps(entries, indent=2), encoding="utf-8")
    logger.info(f"Audit: {action_type} -> {result}")

# ---------------------------------------------------------------------------
# HEARTBEAT
# ---------------------------------------------------------------------------

def write_heartbeat(cycle_count: int, tasks_processed: int, errors: int):
    """Write /Updates/cloud_heartbeat.json every cycle."""
    heartbeat = {
        "agent": AGENT_NAME,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "cycle": cycle_count,
        "tasks_processed_total": tasks_processed,
        "errors_total": errors,
        "dry_run": DRY_RUN,
        "poll_interval_s": POLL_INTERVAL,
        "pid": os.getpid(),
    }
    heartbeat_path = UPDATES / "cloud_heartbeat.json"
    try:
        heartbeat_path.write_text(json.dumps(heartbeat, indent=2), encoding="utf-8")
    except Exception as exc:
        logger.warning(f"Failed to write heartbeat: {exc}")

# ---------------------------------------------------------------------------
# UPDATE WRITER (writes to /Updates/, never Dashboard.md)
# ---------------------------------------------------------------------------

def write_update(domain: str, task_stem: str, action: str, details: str):
    """
    Append an update entry to /Updates/cloud_<date>.md.
    Single-writer rule: only local agent writes Dashboard.md.
    """
    update_file = UPDATES / f"cloud_{datetime.now().strftime('%Y-%m-%d')}.md"
    ts = datetime.now(timezone.utc).strftime("%H:%M:%S UTC")
    entry = (
        f"\n### [{ts}] {domain}/{task_stem}\n"
        f"- **Action:** {action}\n"
        f"- **Details:** {details}\n"
        f"- **Agent:** {AGENT_NAME}\n"
        f"- **Mode:** {'DRY-RUN' if DRY_RUN else 'LIVE'}\n"
    )
    try:
        if not update_file.exists():
            header = (
                f"---\n"
                f"agent: {AGENT_NAME}\n"
                f"date: {datetime.now().strftime('%Y-%m-%d')}\n"
                f"type: daily_updates\n"
                f"---\n\n"
                f"# Cloud Agent Updates — {datetime.now().strftime('%Y-%m-%d')}\n"
            )
            update_file.write_text(header + entry, encoding="utf-8")
        else:
            with open(update_file, "a", encoding="utf-8") as f:
                f.write(entry)
    except Exception as exc:
        logger.warning(f"Failed to write update: {exc}")

# ---------------------------------------------------------------------------
# CLAIM-BY-MOVE
# ---------------------------------------------------------------------------

def claim_task(task_path: Path) -> Path | None:
    """
    Move a task file from Needs_Action/<domain>/ to In_Progress/cloud/.
    Returns the new path, or None if the move failed (another agent claimed it).
    """
    dest_dir = IN_PROGRESS / "cloud"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / task_path.name

    if dest.exists():
        # Another agent (or a previous cycle) already claimed a file with this name
        logger.warning(f"Claim conflict: {dest} already exists. Skipping.")
        return None

    try:
        if DRY_RUN:
            logger.info(f"[DRY-RUN] Would move {task_path} -> {dest}")
            return dest
        shutil.move(str(task_path), str(dest))
        logger.info(f"Claimed: {task_path.name} -> In_Progress/cloud/")
        audit_log("file_moved", str(task_path.name),
                  {"from": str(task_path.parent), "to": str(dest_dir)},
                  "auto", "success")
        return dest
    except Exception as exc:
        logger.error(f"Failed to claim {task_path}: {exc}")
        return None

# ---------------------------------------------------------------------------
# TASK PARSING
# ---------------------------------------------------------------------------

def parse_task_frontmatter(content: str) -> dict:
    """Extract YAML frontmatter fields from a task .md file."""
    meta = {}
    if content.startswith("---"):
        parts = content.split("---", 2)
        if len(parts) >= 3:
            for line in parts[1].strip().splitlines():
                if ":" in line:
                    key, _, val = line.partition(":")
                    meta[key.strip()] = val.strip()
    return meta


def parse_task_body(content: str) -> str:
    """Return the body (everything after frontmatter) of a task file."""
    if content.startswith("---"):
        parts = content.split("---", 2)
        if len(parts) >= 3:
            return parts[2].strip()
    return content.strip()

# ---------------------------------------------------------------------------
# PLAN CREATION
# ---------------------------------------------------------------------------

def create_plan(domain: str, task_stem: str, meta: dict, body: str) -> Path:
    """
    Create a plan file in /Plans/<domain>/.
    Returns the path to the created plan.
    """
    plan_dir = PLANS / domain
    plan_dir.mkdir(parents=True, exist_ok=True)

    uid = uuid4().hex[:8].upper()
    ts = datetime.now(timezone.utc).isoformat()
    plan_name = f"PLAN_{domain.upper()}_{uid}.md"
    plan_path = plan_dir / plan_name

    if domain == "email":
        plan_content = _build_email_plan(uid, ts, meta, body)
    elif domain == "social":
        plan_content = _build_social_plan(uid, ts, meta, body)
    else:
        plan_content = _build_generic_plan(uid, ts, domain, meta, body)

    if DRY_RUN:
        logger.info(f"[DRY-RUN] Would create plan: {plan_path}")
    else:
        plan_path.write_text(plan_content, encoding="utf-8")
        logger.info(f"Plan created: {plan_path.name}")
        audit_log("plan_created", plan_name,
                  {"domain": domain, "task": task_stem},
                  "auto", "success")

    return plan_path


def _build_email_plan(uid: str, ts: str, meta: dict, body: str) -> str:
    to = meta.get("to", meta.get("from", "unknown@example.com"))
    subject = meta.get("subject", "Re: (no subject)")
    if not subject.startswith("Re:"):
        subject = f"Re: {subject}"

    # Build a draft reply body from the task body
    draft_body = _generate_email_draft(meta, body)
    body_indented = "\n".join(f"    {line}" for line in draft_body.splitlines())

    return (
        f"---\n"
        f"type: plan\n"
        f"agent: {AGENT_NAME}\n"
        f"domain: email\n"
        f"action: email_draft\n"
        f"plan_id: {uid}\n"
        f"created: {ts}\n"
        f"status: draft\n"
        f"---\n\n"
        f"# Email Draft Plan — {uid}\n\n"
        f"## Summary\n"
        f"Draft reply to {to} regarding: {subject}\n\n"
        f"## Draft Content\n"
        f"```email\n"
        f"to: {to}\n"
        f"subject: {subject}\n"
        f"body: |\n{body_indented}\n"
        f"```\n\n"
        f"## Next Steps\n"
        f"1. Human reviews draft in Pending_Approval/email/\n"
        f"2. Move to /Approved to send, or /Rejected to discard\n"
        f"3. Cloud agent NEVER sends — local agent or human executes\n"
    )


def _build_social_plan(uid: str, ts: str, meta: dict, body: str) -> str:
    platform = meta.get("platform", "linkedin")
    scheduled = meta.get("scheduled_time", "")
    draft_post = _generate_social_draft(meta, body)
    content_indented = "\n".join(f"    {line}" for line in draft_post.splitlines())

    return (
        f"---\n"
        f"type: plan\n"
        f"agent: {AGENT_NAME}\n"
        f"domain: social\n"
        f"action: {platform}_draft\n"
        f"plan_id: {uid}\n"
        f"created: {ts}\n"
        f"status: draft\n"
        f"---\n\n"
        f"# Social Media Draft Plan — {uid}\n\n"
        f"## Summary\n"
        f"Draft {platform} post\n\n"
        f"## Draft Content\n"
        f"```post\n"
        f"platform: {platform}\n"
        f"content: |\n{content_indented}\n"
        f"scheduled_time: {scheduled}\n"
        f"```\n\n"
        f"## Next Steps\n"
        f"1. Human reviews draft in Pending_Approval/social/\n"
        f"2. Move to /Approved to post, or /Rejected to discard\n"
        f"3. Cloud agent NEVER posts — local agent or human executes\n"
    )


def _build_generic_plan(uid: str, ts: str, domain: str, meta: dict, body: str) -> str:
    return (
        f"---\n"
        f"type: plan\n"
        f"agent: {AGENT_NAME}\n"
        f"domain: {domain}\n"
        f"plan_id: {uid}\n"
        f"created: {ts}\n"
        f"status: draft\n"
        f"---\n\n"
        f"# Plan — {uid}\n\n"
        f"## Task Details\n{body}\n\n"
        f"## Next Steps\n"
        f"Requires human review.\n"
    )

# ---------------------------------------------------------------------------
# DRAFT GENERATORS
# ---------------------------------------------------------------------------

def _generate_email_draft(meta: dict, body: str) -> str:
    """Generate a draft email reply from task metadata and body."""
    sender = meta.get("from", "the sender")
    subject = meta.get("subject", "your message")
    # Produce a safe, professional placeholder reply
    return (
        f"Hello,\n\n"
        f"Thank you for your message regarding \"{subject}\".\n\n"
        f"[DRAFT — Please review and edit before sending]\n\n"
        f"I've reviewed your request and here is my response:\n\n"
        f"[TODO: Cloud agent drafted this reply based on the incoming message. "
        f"Please edit as needed.]\n\n"
        f"Best regards"
    )


def _generate_social_draft(meta: dict, body: str) -> str:
    """Generate a draft social media post from task metadata and body."""
    topic = meta.get("topic", meta.get("subject", ""))
    platform = meta.get("platform", "linkedin")
    return (
        f"[DRAFT — {platform.upper()} POST]\n\n"
        f"{body[:500] if body else '[TODO: Add post content]'}\n\n"
        f"[Cloud agent drafted this post. Please review and edit before publishing.]"
    )

# ---------------------------------------------------------------------------
# APPROVAL REQUEST CREATION
# ---------------------------------------------------------------------------

def create_approval_request(domain: str, plan_path: Path,
                            meta: dict, body: str) -> Path:
    """
    Create an approval request in /Pending_Approval/<domain>/.
    Returns path to the created approval file.
    """
    approval_dir = PENDING_APPROVAL / domain
    approval_dir.mkdir(parents=True, exist_ok=True)

    uid = uuid4().hex[:8].upper()
    ts = datetime.now(timezone.utc).isoformat()
    exp = (datetime.now(timezone.utc) + timedelta(hours=24)).isoformat()

    if domain == "email":
        to = meta.get("to", meta.get("from", "unknown"))
        subject = meta.get("subject", "No Subject")
        filename = f"APPROVAL_EMAIL_{uid}.md"
        content = (
            f"---\n"
            f"type: approval_request\n"
            f"agent: {AGENT_NAME}\n"
            f"domain: email\n"
            f"action: email_draft\n"
            f"to: {to}\n"
            f"subject: {subject}\n"
            f"plan_ref: {plan_path.name}\n"
            f"created: {ts}\n"
            f"expires: {exp}\n"
            f"status: pending\n"
            f"---\n\n"
            f"## Email Approval Request\n"
            f"- **To:** {to}\n"
            f"- **Subject:** {subject}\n"
            f"- **Plan:** {plan_path.name}\n"
            f"- **Agent:** {AGENT_NAME}\n\n"
            f"## To Approve\n"
            f"Move this file to /Approved folder.\n\n"
            f"## To Reject\n"
            f"Move this file to /Rejected folder.\n\n"
            f"Rejection reason: [write reason here if rejecting]\n"
        )
    elif domain == "social":
        platform = meta.get("platform", "linkedin")
        filename = f"APPROVAL_SOCIAL_{uid}.md"
        content = (
            f"---\n"
            f"type: approval_request\n"
            f"agent: {AGENT_NAME}\n"
            f"domain: social\n"
            f"action: {platform}_draft\n"
            f"platform: {platform}\n"
            f"plan_ref: {plan_path.name}\n"
            f"created: {ts}\n"
            f"expires: {exp}\n"
            f"status: pending\n"
            f"---\n\n"
            f"## Social Media Approval Request\n"
            f"- **Platform:** {platform}\n"
            f"- **Plan:** {plan_path.name}\n"
            f"- **Agent:** {AGENT_NAME}\n\n"
            f"## To Approve\n"
            f"Move this file to /Approved folder.\n\n"
            f"## To Reject\n"
            f"Move this file to /Rejected folder.\n\n"
            f"Rejection reason: [write reason here if rejecting]\n"
        )
    else:
        filename = f"APPROVAL_{domain.upper()}_{uid}.md"
        content = (
            f"---\n"
            f"type: approval_request\n"
            f"agent: {AGENT_NAME}\n"
            f"domain: {domain}\n"
            f"plan_ref: {plan_path.name}\n"
            f"created: {ts}\n"
            f"expires: {exp}\n"
            f"status: pending\n"
            f"---\n\n"
            f"## Approval Request\n"
            f"Review the plan: {plan_path.name}\n\n"
            f"Move to /Approved or /Rejected.\n"
        )

    approval_path = approval_dir / filename

    if DRY_RUN:
        logger.info(f"[DRY-RUN] Would create approval: {approval_path}")
    else:
        approval_path.write_text(content, encoding="utf-8")
        logger.info(f"Approval request created: {approval_path.name}")
        audit_log("approval_requested", filename,
                  {"domain": domain, "plan": plan_path.name},
                  "pending", "success")

    return approval_path

# ---------------------------------------------------------------------------
# DOMAIN GUARD
# ---------------------------------------------------------------------------

def is_allowed_domain(domain: str) -> bool:
    """Check that the domain is within this agent's scope."""
    if domain in FORBIDDEN_DOMAINS:
        logger.warning(f"BLOCKED: domain '{domain}' is forbidden for cloud agent.")
        return False
    return domain in ALLOWED_DOMAINS

# ---------------------------------------------------------------------------
# TASK PROCESSING
# ---------------------------------------------------------------------------

def _retry_with_backoff(func, *args, max_retries=MAX_RETRIES, **kwargs):
    """Simple retry wrapper with exponential backoff (used when error_handler unavailable)."""
    last_exc = None
    for attempt in range(max_retries):
        try:
            return func(*args, **kwargs)
        except Exception as exc:
            last_exc = exc
            delay = RETRY_BASE_DELAY * (2 ** attempt)
            logger.warning(f"Retry {attempt + 1}/{max_retries} after {delay}s: {exc}")
            time.sleep(delay)
    raise last_exc


@with_retry(max_attempts=3, base_delay=2.0, component="cloud_process_task")
def process_task(task_path: Path, domain: str) -> bool:
    """
    Process a single task file: read -> plan -> approval request.
    Returns True on success, False on failure.
    """
    task_stem = task_path.stem
    logger.info(f"Processing task: {domain}/{task_path.name}")
    _task_timers[task_stem] = _time.perf_counter()

    try:
        # 1. Read task content
        if DRY_RUN:
            # In dry-run, the file is still in Needs_Action (not moved)
            content = task_path.read_text(encoding="utf-8")
        else:
            # File has been moved to In_Progress/cloud/
            content = task_path.read_text(encoding="utf-8")

        meta = parse_task_frontmatter(content)
        body = parse_task_body(content)

        # 2. Create plan
        plan_path = create_plan(domain, task_stem, meta, body)

        # 3. Create approval request
        create_approval_request(domain, plan_path, meta, body)

        # 4. Write update
        action_desc = "email_draft" if domain == "email" else f"{meta.get('platform', 'social')}_draft"
        write_update(domain, task_stem, action_desc,
                     f"Created draft plan {plan_path.name} and approval request.")

        audit_log("task_completed", task_stem,
                  {"domain": domain, "plan": plan_path.name, "action": "draft_only"},
                  "auto", "success")

        logger.info(f"Task completed (draft): {domain}/{task_stem}")
        return True

    except Exception as exc:
        logger.error(f"Failed to process {domain}/{task_stem}: {exc}", exc_info=True)
        audit_log("error", task_stem,
                  {"domain": domain, "error": str(exc)},
                  "auto", "failure")

        if _ERROR_RECOVERY_AVAILABLE:
            try:
                category = classify_error(exc)
                apply_recovery(category, AGENT_NAME, exc, task_file=task_path)
            except Exception:
                pass

        return False

# ---------------------------------------------------------------------------
# SCAN & PROCESS LOOP
# ---------------------------------------------------------------------------

def scan_domain(domain: str) -> tuple[int, int]:
    """
    Scan /Needs_Action/<domain>/ for .md files, claim and process each.
    Returns (processed_count, error_count).
    """
    source_dir = NEEDS_ACTION / domain
    if not source_dir.exists():
        return 0, 0

    processed = 0
    errors = 0

    task_files = sorted(source_dir.glob("*.md"))
    for task_path in task_files:
        if _shutdown_requested:
            logger.info("Shutdown requested — stopping domain scan.")
            break

        # Claim-by-move
        claimed_path = claim_task(task_path)
        if claimed_path is None:
            continue

        # In dry-run mode, process from original location since we didn't move
        process_path = task_path if DRY_RUN else claimed_path
        success = process_task(process_path, domain)

        if success:
            processed += 1
        else:
            errors += 1

    return processed, errors

# ---------------------------------------------------------------------------
# GIT SYNC TRIGGER
# ---------------------------------------------------------------------------

def trigger_git_sync():
    """Call vault_sync.py --push if available."""
    if not VAULT_SYNC_SCRIPT.exists():
        return

    if DRY_RUN:
        logger.info("[DRY-RUN] Would trigger git sync.")
        return

    try:
        result = subprocess.run(
            [sys.executable, str(VAULT_SYNC_SCRIPT), "--push"],
            capture_output=True,
            text=True,
            timeout=60,
        )
        if result.returncode == 0:
            logger.info("Git sync completed successfully.")
        else:
            logger.warning(f"Git sync exited with code {result.returncode}: {result.stderr[:300]}")
    except subprocess.TimeoutExpired:
        logger.warning("Git sync timed out (60s).")
    except Exception as exc:
        logger.warning(f"Git sync failed: {exc}")

# ---------------------------------------------------------------------------
# MAIN LOOP
# ---------------------------------------------------------------------------

def run_loop():
    """Main polling loop. Runs until shutdown signal received."""
    logger.info("=" * 60)
    logger.info(f"Cloud Orchestrator starting  (PID {os.getpid()})")
    logger.info(f"  Vault:     {VAULT_PATH.resolve()}")
    logger.info(f"  Mode:      {'DRY-RUN' if DRY_RUN else 'LIVE'}")
    logger.info(f"  Poll:      {POLL_INTERVAL}s")
    logger.info(f"  Domains:   {', '.join(ALLOWED_DOMAINS)}")
    logger.info(f"  Agent:     {AGENT_NAME}")
    logger.info("=" * 60)

    init_vault()

    cycle_count = 0
    total_processed = 0
    total_errors = 0

    while not _shutdown_requested:
        cycle_count += 1
        cycle_processed = 0
        cycle_errors = 0

        for domain in ALLOWED_DOMAINS:
            if _shutdown_requested:
                break
            if not is_allowed_domain(domain):
                continue

            try:
                p, e = scan_domain(domain)
                cycle_processed += p
                cycle_errors += e
            except Exception as exc:
                logger.error(f"Error scanning domain '{domain}': {exc}", exc_info=True)
                cycle_errors += 1

        total_processed += cycle_processed
        total_errors += cycle_errors

        # Write heartbeat every cycle
        write_heartbeat(cycle_count, total_processed, total_errors)

        # Trigger git sync if we processed anything
        if cycle_processed > 0:
            trigger_git_sync()

        if cycle_processed > 0 or cycle_errors > 0:
            logger.info(
                f"Cycle {cycle_count}: processed={cycle_processed}, "
                f"errors={cycle_errors}, total={total_processed}"
            )

        # Sleep in small increments so we can respond to shutdown quickly
        for _ in range(POLL_INTERVAL):
            if _shutdown_requested:
                break
            time.sleep(1)

    # Final heartbeat on shutdown
    write_heartbeat(cycle_count, total_processed, total_errors)
    logger.info(
        f"Cloud Orchestrator stopped. "
        f"Cycles={cycle_count}, processed={total_processed}, errors={total_errors}"
    )

# ---------------------------------------------------------------------------
# CLI ENTRY POINT
# ---------------------------------------------------------------------------

def main():
    global DRY_RUN

    parser = argparse.ArgumentParser(
        description="Cloud Agent Orchestrator — draft-only operations for email & social."
    )
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--live", action="store_true",
        help="Run in LIVE mode (moves files, creates plans)."
    )
    mode_group.add_argument(
        "--dry-run", action="store_true", dest="dry_run",
        help="Run in DRY-RUN mode (logs actions but changes nothing). This is the default."
    )
    parser.add_argument(
        "--once", action="store_true",
        help="Run a single scan cycle then exit (useful for cron/testing)."
    )
    parser.add_argument(
        "--vault", type=str, default=None,
        help="Override VAULT_PATH (default: env var or ./AI_Employee_Vault)."
    )

    args = parser.parse_args()

    if args.live:
        DRY_RUN = False
    elif args.dry_run:
        DRY_RUN = True
    # else: keep the env-var default (true)

    if args.vault:
        global VAULT_PATH, NEEDS_ACTION, IN_PROGRESS, PLANS, PENDING_APPROVAL
        global UPDATES, LOGS, DONE
        VAULT_PATH       = Path(args.vault)
        NEEDS_ACTION     = VAULT_PATH / "Needs_Action"
        IN_PROGRESS      = VAULT_PATH / "In_Progress"
        PLANS            = VAULT_PATH / "Plans"
        PENDING_APPROVAL = VAULT_PATH / "Pending_Approval"
        UPDATES          = VAULT_PATH / "Updates"
        LOGS             = VAULT_PATH / "Logs"
        DONE             = VAULT_PATH / "Done"

    if args.once:
        logger.info("Single-cycle mode.")
        init_vault()
        total_p, total_e = 0, 0
        for domain in ALLOWED_DOMAINS:
            p, e = scan_domain(domain)
            total_p += p
            total_e += e
        write_heartbeat(1, total_p, total_e)
        if total_p > 0:
            trigger_git_sync()
        logger.info(f"Single cycle done: processed={total_p}, errors={total_e}")
    else:
        run_loop()


if __name__ == "__main__":
    main()
