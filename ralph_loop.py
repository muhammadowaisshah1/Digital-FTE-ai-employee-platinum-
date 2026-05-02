"""
ralph_loop.py
=============
Simple wrapper to run the Ralph Wiggum autonomous loop from the command line.
Accepts a plain-English task description and runs it end-to-end.

Usage:
    python ralph_loop.py "Send a payment reminder email to client@example.com"
    python ralph_loop.py "Draft LinkedIn post about our new AI product" --auto-approve
    python ralph_loop.py --task 20260304_181247_email_task --max-iter 5

Under the hood this calls ralph_wiggum_hook.py which monitors the task through
the full pipeline: Needs_Action → In_Progress → Pending_Approval → Done.
"""

import sys
import argparse
from pathlib import Path

# Ensure project root is on path
sys.path.insert(0, str(Path(__file__).parent))

from ralph_wiggum_hook import (
    run_ralph_loop,
    create_task_file,
    locate_task,
    MAX_ITERATIONS,
    POLL_INTERVAL,
    APPROVAL_TIMEOUT,
)


def main():
    parser = argparse.ArgumentParser(
        description="Ralph Loop — autonomous task completion wrapper",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Run on a plain-English description (creates task + loops until Done)
  python ralph_loop.py "Send invoice reminder to ali@example.com"

  # Auto-approve for testing (skips human approval step)
  python ralph_loop.py "Post weekly update to LinkedIn" --auto-approve

  # Run on an existing task file (by stem or filename)
  python ralph_loop.py --task 20260304_181247_email_task

  # Limit to 5 iterations
  python ralph_loop.py "Process refund request from sara@example.com" --max-iter 5
        """,
    )

    parser.add_argument(
        "description",
        nargs="?",
        default="",
        help="Plain-English task description (creates a new task if provided)",
    )
    parser.add_argument(
        "--task",
        default="",
        help="Existing task stem or filename to monitor (alternative to description)",
    )
    parser.add_argument(
        "--to",
        default="",
        help="Email recipient (if task involves sending email)",
    )
    parser.add_argument(
        "--subject",
        default="",
        help="Email/task subject",
    )
    parser.add_argument(
        "--auto-approve",
        action="store_true",
        help="Automatically approve pending items (use for demos/testing)",
    )
    parser.add_argument(
        "--max-iter",
        type=int,
        default=MAX_ITERATIONS,
        help=f"Max loop iterations before giving up (default: {MAX_ITERATIONS})",
    )
    parser.add_argument(
        "--poll",
        type=int,
        default=POLL_INTERVAL,
        help=f"Seconds between state polls (default: {POLL_INTERVAL})",
    )
    parser.add_argument(
        "--approval-timeout",
        type=int,
        default=APPROVAL_TIMEOUT,
        help=f"Seconds to wait for human approval (default: {APPROVAL_TIMEOUT})",
    )

    args = parser.parse_args()

    # Determine task stem
    if args.task:
        # Monitor an existing task
        raw = args.task
        task_stem = raw[:-3] if raw.endswith(".md") else raw
        state, task_path = locate_task(task_stem)
        if state == "not_found":
            print(f"[ERROR] Task not found in any vault folder: {task_stem}")
            sys.exit(1)
        print(f"[Ralph] Found task in /{state}/: {task_path.name}")
        prompt = args.description or args.subject or task_stem

    elif args.description:
        # Create a new task from the description
        subject = args.subject or args.description[:60]
        body    = args.description
        to      = args.to

        print(f"[Ralph] Creating task: {subject}")
        task_file, task_stem = create_task_file(
            subject=subject,
            body=body,
            to=to,
            task_type="email" if to else "general",
            source="ralph_loop",
        )
        print(f"[Ralph] Task file: {task_file.name}")
        prompt = args.description

    else:
        parser.print_help()
        sys.exit(1)

    # Run the loop
    print(f"[Ralph] Starting loop (max {args.max_iter} iterations)...")
    if args.auto_approve:
        print("[Ralph] Auto-approve mode enabled.")
    print()

    result = run_ralph_loop(
        task_stem        = task_stem,
        prompt           = prompt,
        max_iterations   = args.max_iter,
        auto_approve     = args.auto_approve,
        poll_interval    = args.poll,
        approval_timeout = args.approval_timeout,
    )

    # Summary
    print()
    print("=" * 60)
    if result["success"]:
        print("  SUCCESS — Task completed!")
        print(f"  Iterations : {result['iterations']}")
        print(f"  Duration   : {result.get('duration_ms', '?')}ms")
        print(f"  Final file : {result.get('task_file', 'see /Done/')}")
    else:
        print(f"  INCOMPLETE — Final state: {result['final_state']}")
        print(f"  Iterations : {result['iterations']}")
        if result["final_state"] == "pending_approval":
            print("  Tip: move the approval file to /Approved/ to unblock, or use --auto-approve")
        elif result["final_state"] == "approval_timeout":
            print("  Tip: use --approval-timeout 300 for more wait time, or --auto-approve")
    print("=" * 60)
    print()

    sys.exit(0 if result["success"] else 1)


if __name__ == "__main__":
    main()
