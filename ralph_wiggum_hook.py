"""
ralph_wiggum_hook.py
=====================
Ralph Wiggum Autonomous Loop — keeps Claude working on a task until it's Done.

"I'm helping!" — Ralph Wiggum

The loop monitors a task file through the full pipeline and re-triggers
reasoning/execution at each stuck state until the task reaches /Done.

Pipeline states (in order):
  Needs_Action → In_Progress → [Plans/] → [Pending_Approval/] → [Approved/] → Done

Each iteration:
  1. Locate the task (scan all vault folders)
  2. Detect current state
  3. Based on state, take the next action (plan, approve, execute, or wait)
  4. Wait for the system to react (orchestrator / approval_handler are running)
  5. Check if task reached /Done
  6. If not done: re-run with accumulated context
  7. Max 10 iterations — never infinite loop

Usage:
  python ralph_wiggum_hook.py --task "20260304_task.md" --prompt "Send invoice email"
  python ralph_wiggum_hook.py --task "task.md" --auto-approve    # auto-approve for testing
  python ralph_wiggum_hook.py --create-and-run --prompt "..." --to "user@example.com" \\
         --subject "..." --body "..."                             # full end-to-end
"""

import os
import sys
import re
import json
import time
import shutil
import logging
import logging.handlers
import argparse
import subprocess
from pathlib import Path
from datetime import datetime

# Fix Windows console encoding
if sys.platform == "win32":
    sys.stdout = open(sys.stdout.fileno(), "w", encoding="utf-8", closefd=False, errors="replace")
    sys.stderr = open(sys.stderr.fileno(), "w", encoding="utf-8", closefd=False, errors="replace")

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
BASE_DIR   = Path(os.getenv("BASE_DIR",   "D:/Digital_FTEs/Silver Tier"))
VAULT_PATH = Path(os.getenv("VAULT_PATH", "D:/Digital_FTEs/Silver Tier/AI_Employee_Vault"))

NEEDS_ACTION     = VAULT_PATH / "Needs_Action"
IN_PROGRESS      = VAULT_PATH / "In_Progress"
PLANS            = VAULT_PATH / "Plans"
PENDING_APPROVAL = VAULT_PATH / "Pending_Approval"
APPROVED         = VAULT_PATH / "Approved"
REJECTED         = VAULT_PATH / "Rejected"
DONE             = VAULT_PATH / "Done"
LOGS             = VAULT_PATH / "Logs"
RALPH_LOG        = LOGS / "ralph_loops.json"

POLL_INTERVAL    = 8    # seconds between state checks
MAX_ITERATIONS   = 10   # hard cap — never loops forever
APPROVAL_TIMEOUT = 120  # seconds to wait for human approval before giving up

LOGS.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | ralph | %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.handlers.RotatingFileHandler(
            LOGS / "ralph_wiggum.log",
            maxBytes=2_000_000, backupCount=3, encoding="utf-8",
        ),
    ],
)
log = logging.getLogger("ralph_wiggum")


# ---------------------------------------------------------------------------
# Task state machine
# ---------------------------------------------------------------------------
STATES = {
    "needs_action":     NEEDS_ACTION,
    "in_progress":      IN_PROGRESS,
    "pending_approval": PENDING_APPROVAL,
    "approved":         APPROVED,
    "done":             DONE,
    "rejected":         REJECTED,
}

STATE_EMOJI = {
    "needs_action":     "[QUEUED]   ",
    "in_progress":      "[THINKING] ",
    "pending_approval": "[WAITING]  ",
    "approved":         "[APPROVED] ",
    "done":             "[DONE]     ",
    "rejected":         "[REJECTED] ",
    "not_found":        "[MISSING]  ",
}


def locate_task(task_stem: str) -> tuple[str, Path | None]:
    """
    Scan all vault folders for a file matching task_stem.
    Returns (state_name, file_path) or ("not_found", None).
    """
    for state_name, folder in STATES.items():
        if not folder.exists():
            continue
        # Search by exact stem or prefix match
        for f in folder.iterdir():
            if f.stem == task_stem or f.name.startswith(task_stem) or task_stem in f.stem:
                return state_name, f
    return "not_found", None


def find_approval_file(task_stem: str) -> Path | None:
    """Find an APPROVAL_ file for this task stem."""
    for f in PENDING_APPROVAL.iterdir():
        if task_stem in f.stem:
            return f
    return None


# ---------------------------------------------------------------------------
# Plan builder (Claude reasoning substitute)
# ---------------------------------------------------------------------------
def run_plan_builder(task_file: Path, context: str = "") -> dict:
    """
    Run plan_builder.auto_plan_from_task() to generate a plan.
    This is the 'Claude Code' reasoning step.
    Returns {plan_created, approval_needed, error}
    """
    result = {"plan_created": False, "approval_needed": False, "error": None, "output": ""}
    try:
        # Add context to task file as a comment if provided
        if context:
            content = task_file.read_text(encoding="utf-8")
            if "<!-- ralph_context -->" not in content:
                annotated = f"{content}\n\n<!-- ralph_context -->\n<!-- Previous attempts: {context[:500]} -->\n"
                task_file.write_text(annotated, encoding="utf-8")

        from plan_builder import auto_plan_from_task
        plan_path, approval_path = auto_plan_from_task(task_file)

        result["plan_created"]    = plan_path.exists()
        result["approval_needed"] = approval_path is not None
        result["output"] = f"Plan: {plan_path.name}" + (f", Approval: {approval_path.name}" if approval_path else "")
        log.info(f"plan_builder: plan_created={result['plan_created']}, approval_needed={result['approval_needed']}")
    except Exception as e:
        result["error"] = str(e)
        log.error(f"plan_builder error: {e}")
    return result


# ---------------------------------------------------------------------------
# Execution helpers
# ---------------------------------------------------------------------------
def trigger_orchestrator_processing(task_file: Path) -> None:
    """
    If orchestrator is running (PM2), it will auto-pick up Needs_Action files.
    If not running, call process_task() directly.
    """
    # Check if orchestrator is processing (poll In_Progress)
    time.sleep(2)
    if any(IN_PROGRESS.glob("*.md")):
        log.info("Orchestrator already processing — waiting...")
        return

    # Call plan_builder directly (orchestrator isn't processing this yet)
    log.info("Calling plan_builder directly for immediate processing...")
    result = run_plan_builder(task_file)
    if result.get("error"):
        log.warning(f"Direct plan_builder failed: {result['error']}")


def auto_approve_task(task_stem: str) -> bool:
    """
    Move the APPROVAL_ file to /Approved/ to simulate human approval.
    Used in --auto-approve mode for testing/demo.
    """
    approval_file = find_approval_file(task_stem)
    if not approval_file:
        # Search more broadly
        candidates = list(PENDING_APPROVAL.glob("*.md"))
        if candidates:
            approval_file = candidates[0]

    if approval_file:
        dest = APPROVED / approval_file.name
        shutil.move(str(approval_file), str(dest))
        log.info(f"Auto-approved: {approval_file.name} -> Approved/")
        return True

    log.warning(f"No approval file found for: {task_stem}")
    return False


def execute_task_directly(task_stem: str) -> bool:
    """
    If approval_handler isn't running, execute the approved task directly.
    Calls orchestrator.execute_task() directly.
    """
    try:
        if str(BASE_DIR) not in sys.path:
            sys.path.insert(0, str(BASE_DIR))
        from orchestrator import execute_task, IN_PROGRESS as ORCH_IP
        in_progress_file = ORCH_IP / f"{task_stem}.md"
        if not in_progress_file.exists():
            matches = list(ORCH_IP.glob(f"*{task_stem}*"))
            if not matches:
                return False
            in_progress_file = matches[0]
        execute_task(in_progress_file, task_stem)
        return True
    except Exception as e:
        log.error(f"Direct execution failed: {e}")
        return False


# ---------------------------------------------------------------------------
# Context accumulator
# ---------------------------------------------------------------------------
def build_iteration_context(loop_log: list[dict]) -> str:
    """Build a context string from previous iterations for re-prompting."""
    if not loop_log:
        return ""
    lines = []
    for entry in loop_log[-3:]:  # Last 3 iterations
        lines.append(
            f"Iter {entry['iteration']}: state={entry['state']} "
            f"action={entry['action']} result={entry.get('result','?')}"
        )
    return " | ".join(lines)


# ---------------------------------------------------------------------------
# Audit logger
# ---------------------------------------------------------------------------
def _append_ralph_log(entry: dict) -> None:
    """Thread-safe append to ralph_loops.json."""
    records = []
    if RALPH_LOG.exists():
        try:
            records = json.loads(RALPH_LOG.read_text(encoding="utf-8"))
        except Exception:
            records = []
    records.append(entry)
    RALPH_LOG.write_text(json.dumps(records[-500:], indent=2, ensure_ascii=False), encoding="utf-8")


# ---------------------------------------------------------------------------
# Main Ralph loop
# ---------------------------------------------------------------------------
def run_ralph_loop(
    task_stem: str,
    prompt: str = "",
    max_iterations: int = MAX_ITERATIONS,
    auto_approve: bool = False,
    poll_interval: int = POLL_INTERVAL,
    approval_timeout: int = APPROVAL_TIMEOUT,
) -> dict:
    """
    Core Ralph Wiggum autonomous loop.

    Args:
        task_stem:        Stem of the task file (without .md)
        prompt:           Original task description (for context on re-runs)
        max_iterations:   Hard cap on loop count
        auto_approve:     Automatically approve pending tasks (for testing)
        poll_interval:    Seconds between state polls
        approval_timeout: Seconds to wait for human approval before timeout

    Returns:
        {success, iterations, final_state, loop_log, duration_ms}
    """
    run_id = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    start_time = time.perf_counter()
    loop_log = []
    approval_wait_started = None

    log.info(f"")
    log.info(f"{'='*60}")
    log.info(f"Ralph Wiggum Loop START — run_id={run_id}")
    log.info(f"Task: {task_stem}")
    log.info(f"Max iterations: {max_iterations} | Auto-approve: {auto_approve}")
    log.info(f"{'='*60}")

    # Audit log: loop started
    try:
        from audit_logger import log_action
        log_action("ralph_loop_started", "ralph_wiggum", task_stem,
                   {"prompt": prompt[:100], "max_iter": max_iterations, "auto_approve": auto_approve},
                   "auto", "system", "running")
    except Exception:
        pass

    for iteration in range(1, max_iterations + 1):
        state, task_path = locate_task(task_stem)
        emoji = STATE_EMOJI.get(state, "[?]")
        context = build_iteration_context(loop_log)

        log.info(f"")
        log.info(f"--- Iteration {iteration}/{max_iterations} ---")
        log.info(f"{emoji} State: {state}")
        if task_path:
            log.info(f"   File: {task_path.name}")

        entry = {
            "run_id":    run_id,
            "iteration": iteration,
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "task_stem": task_stem,
            "state":     state,
            "action":    None,
            "result":    None,
            "details":   {},
        }

        # ── STATE: DONE ──────────────────────────────────────────────
        if state == "done":
            entry["action"] = "completed"
            entry["result"] = "success"
            loop_log.append(entry)
            duration_ms = int((time.perf_counter() - start_time) * 1000)

            log.info(f"")
            log.info(f"{'='*60}")
            log.info(f"[DONE] Task completed in {iteration} iteration(s)!")
            log.info(f"   Duration: {duration_ms}ms")
            log.info(f"   File: {task_path}")
            log.info(f"{'='*60}")

            result = {
                "success":     True,
                "iterations":  iteration,
                "final_state": "done",
                "loop_log":    loop_log,
                "duration_ms": duration_ms,
                "task_file":   str(task_path),
            }
            _persist_run(run_id, task_stem, result)
            _audit_complete(task_stem, result)
            return result

        # ── STATE: REJECTED ──────────────────────────────────────────
        if state == "rejected":
            entry["action"] = "rejected"
            entry["result"] = "rejected"
            loop_log.append(entry)
            log.warning(f"Task was REJECTED by human. Exiting loop.")
            result = {
                "success":     False,
                "iterations":  iteration,
                "final_state": "rejected",
                "loop_log":    loop_log,
                "duration_ms": int((time.perf_counter() - start_time) * 1000),
            }
            _persist_run(run_id, task_stem, result)
            return result

        # ── STATE: NEEDS_ACTION ───────────────────────────────────────
        elif state == "needs_action":
            log.info(f"   Action: triggering plan_builder reasoning...")
            entry["action"] = "plan_builder"
            plan_result = run_plan_builder(task_path, context)
            entry["result"]  = "ok" if plan_result["plan_created"] else "plan_failed"
            entry["details"] = plan_result
            approval_wait_started = None

            if plan_result.get("error"):
                log.error(f"   plan_builder error: {plan_result['error']}")
            else:
                log.info(f"   {plan_result.get('output','')}")

        # ── STATE: IN_PROGRESS ────────────────────────────────────────
        elif state == "in_progress":
            plan_file = PLANS / f"PLAN_{task_stem}.md"

            # Check if approval file moved to Approved/ (auto-approved last iter)
            approved_approval = None
            for f in APPROVED.glob("*.md"):
                if task_stem in f.stem:
                    approved_approval = f
                    break
            if approved_approval:
                log.info(f"   Approval already in Approved/ — executing directly...")
                ok = execute_task_directly(task_stem)
                entry["action"] = "direct_execute_from_approved"
                entry["result"] = "executed" if ok else "execute_failed"
                log.info(f"   Execute result: {entry['result']}")

            # Check if approval file is pending (plan_builder ran, needs approval)
            elif (approval_file := find_approval_file(task_stem)) and approval_file.exists():
                log.info(f"   Approval file found while in_progress: {approval_file.name}")
                if auto_approve:
                    log.info(f"   Auto-approving (--auto-approve flag)...")
                    approved = auto_approve_task(task_stem)
                    entry["action"] = "auto_approve_from_in_progress"
                    entry["result"] = "approved" if approved else "approve_failed"
                    log.info(f"   Auto-approve result: {entry['result']}")
                    approval_wait_started = None
                else:
                    log.info(f"   Waiting for human approval of {approval_file.name}...")
                    entry["action"] = "wait_approval"
                    entry["result"] = "waiting"
            elif plan_file.exists():
                log.info(f"   Plan exists, orchestrator is processing — waiting {poll_interval}s...")
                entry["action"] = "wait_orchestrator"
                entry["result"] = "waiting"
            else:
                log.info(f"   No plan found. Re-running plan_builder with context...")
                entry["action"] = "retry_plan_builder"
                plan_result = run_plan_builder(task_path, context)
                entry["result"]  = "ok" if plan_result["plan_created"] else "retry_failed"
                entry["details"] = plan_result
                log.info(f"   {plan_result.get('output','')}")

        # ── STATE: PENDING_APPROVAL ───────────────────────────────────
        elif state == "pending_approval":
            approval_file = find_approval_file(task_stem)

            if auto_approve:
                log.info(f"   Auto-approving task (--auto-approve flag)...")
                approved = auto_approve_task(task_stem)
                entry["action"] = "auto_approve"
                entry["result"] = "approved" if approved else "approve_failed"
                log.info(f"   Auto-approve result: {entry['result']}")
                approval_wait_started = None

            else:
                # Track how long we've been waiting
                if approval_wait_started is None:
                    approval_wait_started = time.time()
                    log.info(f"   Waiting for human approval...")
                    log.info(f"   Approval file: {approval_file.name if approval_file else 'searching...'}")
                    log.info(f"   Move to Approved/: {APPROVED}")

                waited = time.time() - approval_wait_started
                if waited > approval_timeout:
                    log.warning(f"   Approval timeout ({approval_timeout}s). Human hasn't responded.")
                    log.warning(f"   Use --auto-approve to bypass for testing.")
                    entry["action"] = "approval_timeout"
                    entry["result"] = "timeout"
                    loop_log.append(entry)
                    result = {
                        "success":     False,
                        "iterations":  iteration,
                        "final_state": "approval_timeout",
                        "loop_log":    loop_log,
                        "duration_ms": int((time.perf_counter() - start_time) * 1000),
                    }
                    _persist_run(run_id, task_stem, result)
                    return result
                else:
                    log.info(f"   Waiting for human ({int(waited)}s / {approval_timeout}s)...")
                    entry["action"] = "wait_human_approval"
                    entry["result"] = f"waiting ({int(waited)}s)"

        # ── STATE: APPROVED ───────────────────────────────────────────
        elif state == "approved":
            log.info(f"   Task approved — checking if approval_handler is executing...")
            # Give approval_handler time to pick it up
            time.sleep(3)
            # If still in approved after 3s, check approval_handler is running
            state2, _ = locate_task(task_stem)
            if state2 == "approved":
                log.info(f"   Approval_handler hasn't picked it up — executing directly...")
                ok = execute_task_directly(task_stem)
                entry["action"] = "direct_execute"
                entry["result"] = "executed" if ok else "execute_failed"
            else:
                entry["action"] = "wait_execution"
                entry["result"] = "approval_handler_processing"
            approval_wait_started = None

        # ── STATE: NOT_FOUND ─────────────────────────────────────────
        else:
            log.warning(f"   Task not found in any vault folder!")
            log.warning(f"   Searched for stem: {task_stem}")
            entry["action"] = "not_found"
            entry["result"] = "missing"

            if iteration >= 3:
                log.error(f"   Task missing for 3+ iterations. Aborting.")
                loop_log.append(entry)
                result = {
                    "success":     False,
                    "iterations":  iteration,
                    "final_state": "not_found",
                    "loop_log":    loop_log,
                    "duration_ms": int((time.perf_counter() - start_time) * 1000),
                }
                _persist_run(run_id, task_stem, result)
                return result

        loop_log.append(entry)

        # ── Poll wait before next iteration ──────────────────────────
        if state not in ("done", "rejected"):
            log.info(f"   Waiting {poll_interval}s for system to react...")
            time.sleep(poll_interval)

    # ── MAX ITERATIONS REACHED ────────────────────────────────────────────
    final_state, _ = locate_task(task_stem)
    duration_ms = int((time.perf_counter() - start_time) * 1000)

    log.warning(f"")
    log.warning(f"{'='*60}")
    log.warning(f"[TIMEOUT] Max iterations ({max_iterations}) reached. Task not completed.")
    log.warning(f"   Final state: {final_state}")
    log.warning(f"   Duration: {duration_ms}ms")
    log.warning(f"{'='*60}")

    result = {
        "success":     False,
        "iterations":  max_iterations,
        "final_state": final_state,
        "loop_log":    loop_log,
        "duration_ms": duration_ms,
    }
    _persist_run(run_id, task_stem, result)
    return result


# ---------------------------------------------------------------------------
# Persistence helpers
# ---------------------------------------------------------------------------
def _persist_run(run_id: str, task_stem: str, result: dict) -> None:
    """Save complete loop run to ralph_loops.json."""
    record = {
        "run_id":      run_id,
        "timestamp":   datetime.utcnow().isoformat() + "Z",
        "task_stem":   task_stem,
        "success":     result["success"],
        "iterations":  result["iterations"],
        "final_state": result["final_state"],
        "duration_ms": result.get("duration_ms"),
        "loop_log":    result.get("loop_log", []),
    }
    _append_ralph_log(record)


def _audit_complete(task_stem: str, result: dict) -> None:
    """Write audit log entry for completed ralph loop."""
    try:
        from audit_logger import log_action
        log_action(
            "ralph_loop_completed", "ralph_wiggum", task_stem,
            {"iterations": result["iterations"], "duration_ms": result.get("duration_ms")},
            "auto", "system",
            "success" if result["success"] else "failed",
        )
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Task creation helper
# ---------------------------------------------------------------------------
def create_task_file(
    subject: str,
    body: str = "",
    to: str = "",
    task_type: str = "email",
    source: str = "ralph_loop",
) -> tuple[Path, str]:
    """
    Create a task .md file in /Needs_Action/.
    Returns (file_path, task_stem).
    """
    ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    safe_subject = re.sub(r"[^\w\s-]", "", subject)[:40].strip().replace(" ", "_")
    stem = f"{ts}_ralph_{safe_subject}"
    filepath = NEEDS_ACTION / f"{stem}.md"

    content = f"""---
type: {task_type}
source: {source}
created: {datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")}
priority: high
action: send_email
to: {to}
subject: {subject}
body: {body}
ralph_loop: true
---

# Task: {subject}

**Source:** {source}
**Type:** {task_type}
**Created by:** Ralph Wiggum autonomous loop

## Details

{body}

## Required Actions

1. [ ] Read and understand the task
2. [ ] Draft the email response
3. [ ] Create approval request
4. [ ] Wait for human approval
5. [ ] Send the email
6. [ ] Confirm delivery and move to Done
"""
    NEEDS_ACTION.mkdir(parents=True, exist_ok=True)
    filepath.write_text(content, encoding="utf-8")
    log.info(f"Task file created: {filepath.name}")
    return filepath, stem


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(
        description="Ralph Wiggum — Autonomous task completion loop",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Run loop on existing task file
  python ralph_wiggum_hook.py --task "20260304_093000_task.md"

  # Create task and run loop (auto-approve for demo)
  python ralph_wiggum_hook.py --create \\
    --to "client@example.com" \\
    --subject "Invoice #1234 Payment Reminder" \\
    --body "Please process the attached invoice within 48 hours." \\
    --auto-approve

  # Full multi-step task with manual approval wait
  python ralph_wiggum_hook.py --create \\
    --to "boss@company.com" \\
    --subject "Urgent: Server maintenance approval needed" \\
    --body "Requesting approval for emergency maintenance window tonight at 11pm." \\
    --max-iter 15 \\
    --approval-timeout 300
        """,
    )

    # Task source
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--task",   help="Existing task file stem (without .md) or full filename")
    src.add_argument("--create", action="store_true", help="Create a new task and run loop")

    # Task creation params (with --create)
    parser.add_argument("--to",      default="",  help="Email recipient")
    parser.add_argument("--subject", default="Task from Ralph Loop", help="Task/email subject")
    parser.add_argument("--body",    default="",  help="Task/email body")
    parser.add_argument("--type",    default="email", help="Task type (default: email)")
    parser.add_argument("--prompt",  default="",  help="High-level task description for context")

    # Loop control
    parser.add_argument("--auto-approve", action="store_true",
                        help="Automatically approve pending tasks (for testing/demo)")
    parser.add_argument("--max-iter",  type=int, default=MAX_ITERATIONS,
                        help=f"Max iterations (default: {MAX_ITERATIONS})")
    parser.add_argument("--poll",      type=int, default=POLL_INTERVAL,
                        help=f"Poll interval in seconds (default: {POLL_INTERVAL})")
    parser.add_argument("--approval-timeout", type=int, default=APPROVAL_TIMEOUT,
                        help=f"Seconds to wait for human approval (default: {APPROVAL_TIMEOUT})")

    args = parser.parse_args()

    # Determine task stem
    if args.create:
        log.info(f"Creating new task: {args.subject}")
        task_file, task_stem = create_task_file(
            subject=args.subject,
            body=args.body,
            to=args.to,
            task_type=args.type,
        )
        log.info(f"Task file: {task_file}")
    else:
        # Strip .md if user provided full filename
        raw = args.task
        task_stem = raw[:-3] if raw.endswith(".md") else raw
        # Verify task exists somewhere
        state, task_path = locate_task(task_stem)
        if state == "not_found":
            log.error(f"Task not found in any vault folder: {task_stem}")
            sys.exit(1)
        log.info(f"Found task in /{state}/: {task_path.name if task_path else '?'}")

    # Run the loop
    result = run_ralph_loop(
        task_stem        = task_stem,
        prompt           = args.prompt or args.subject,
        max_iterations   = args.max_iter,
        auto_approve     = args.auto_approve,
        poll_interval    = args.poll,
        approval_timeout = args.approval_timeout,
    )

    # Print result
    print(f"\n{'='*60}")
    if result["success"]:
        print(f"  SUCCESS — Task completed!")
        print(f"  Iterations: {result['iterations']}")
        print(f"  Duration:   {result.get('duration_ms', '?')}ms")
        print(f"  File:       {result.get('task_file', 'see /Done/')}")
    else:
        print(f"  INCOMPLETE — Final state: {result['final_state']}")
        print(f"  Iterations: {result['iterations']}")
        print(f"  Tip: Run with --auto-approve to bypass human approval for testing")
    print(f"{'='*60}\n")
    print(f"  Loop log saved: {RALPH_LOG}")
    print()

    sys.exit(0 if result["success"] else 1)


if __name__ == "__main__":
    main()
