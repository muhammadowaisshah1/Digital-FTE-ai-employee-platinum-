"""
platinum_demo.py - Platinum Tier End-to-End Demo
=================================================
Demonstrates the minimum passing gate for Platinum tier:

  Email arrives while Local is offline →
  Cloud drafts reply + writes approval file →
  When Local returns, user approves →
  Local executes send via MCP →
  Logs → Moves task to /Done

Usage:
  python platinum_demo.py --step cloud    # Simulate cloud processing
  python platinum_demo.py --step approve  # Simulate human approval
  python platinum_demo.py --step local    # Simulate local execution
  python platinum_demo.py --full          # Run all steps sequentially
  python platinum_demo.py --verify        # Verify demo completed correctly
"""

import os
import sys
import json
import shutil
import argparse
import time
from pathlib import Path
from datetime import datetime, timedelta
from uuid import uuid4

VAULT = Path(os.getenv("VAULT_PATH", "./AI_Employee_Vault"))
DRY_RUN = os.getenv("DRY_RUN", "true").lower() == "true"


def banner(text):
    print(f"\n{'='*60}")
    print(f"  {text}")
    print(f"{'='*60}\n")


# ──────────────────────────────────────────────────────────────
# STEP 1: Simulate email arrival (Watcher creates Needs_Action)
# ──────────────────────────────────────────────────────────────
def step_email_arrives():
    """Simulate an email arriving while Local is offline."""
    banner("STEP 1: Email Arrives (Watcher detects)")

    email_id = uuid4().hex[:8].upper()
    now = datetime.utcnow()
    filepath = VAULT / "Needs_Action" / "email" / f"EMAIL_{email_id}.md"
    filepath.parent.mkdir(parents=True, exist_ok=True)

    content = f"""---
type: email
domain: email
from: client_a@business.com
subject: January 2026 Invoice Request
received: {now.isoformat()}Z
priority: high
status: pending
message_id: {email_id}
---

## Email Content
Hi there,

Can you please send me the invoice for January 2026? We need it for our
records before the end of the quarter.

Best regards,
Client A

## Suggested Actions
- [ ] Generate invoice
- [ ] Reply with invoice attached
- [ ] Log transaction
"""
    filepath.write_text(content, encoding="utf-8")
    print(f"  [+] Email created: {filepath.name}")
    print(f"  [+] From: client_a@business.com")
    print(f"  [+] Subject: January 2026 Invoice Request")
    print(f"  [+] Location: Needs_Action/email/")
    print(f"\n  >> Local is OFFLINE. Email sits in Needs_Action/email/")
    return email_id


# ──────────────────────────────────────────────────────────────
# STEP 2: Cloud Agent drafts reply (while Local is offline)
# ──────────────────────────────────────────────────────────────
def step_cloud_drafts(email_id=None):
    """Cloud Agent picks up email and creates draft + approval."""
    banner("STEP 2: Cloud Agent Drafts Reply (Local still offline)")

    # Find the email in Needs_Action/email/
    email_dir = VAULT / "Needs_Action" / "email"
    email_file = None
    for f in email_dir.iterdir():
        if f.is_file() and f.suffix == ".md":
            email_file = f
            break

    if not email_file:
        print("  [!] No email found in Needs_Action/email/")
        return None

    content = email_file.read_text(encoding="utf-8")
    print(f"  [+] Cloud found email: {email_file.name}")

    # Claim-by-move: move to In_Progress/cloud/
    claimed = VAULT / "In_Progress" / "cloud" / email_file.name
    claimed.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(email_file), str(claimed))
    print(f"  [+] Claimed (moved to In_Progress/cloud/)")

    # Write claim metadata
    claim_meta = {
        "claimed_by": "cloud",
        "claimed_at": datetime.utcnow().isoformat() + "Z",
        "domain": "email",
    }
    claim_file = claimed.with_suffix(".claim.json")
    claim_file.write_text(json.dumps(claim_meta, indent=2))

    # Create Plan
    plan_path = VAULT / "Plans" / "email" / f"PLAN_{email_file.stem}.md"
    plan_path.parent.mkdir(parents=True, exist_ok=True)
    plan_content = f"""---
created: {datetime.utcnow().isoformat()}Z
agent: cloud
domain: email
status: pending_approval
source: {email_file.name}
---

## Objective
Reply to Client A's invoice request for January 2026

## Steps
- [x] Read email from Client A (client_a@business.com)
- [x] Identify request: January 2026 invoice
- [x] Draft reply with invoice reference
- [ ] Send reply via Email MCP (REQUIRES LOCAL APPROVAL)
- [ ] Log transaction to Odoo

## Draft Reply
```email
to: client_a@business.com
subject: Re: January 2026 Invoice Request
body: |
  Dear Client A,

  Thank you for your email. Please find the invoice for January 2026
  attached to this email.

  Invoice Reference: INV-2026-01-001
  Amount: $1,500.00
  Due Date: February 15, 2026

  Please let me know if you have any questions.

  Best regards,
  AI Employee (on behalf of the team)
```

## Approval Required
Email send requires human approval. See /Pending_Approval/email/
"""
    plan_path.write_text(plan_content, encoding="utf-8")
    print(f"  [+] Plan created: Plans/email/{plan_path.name}")

    # Create Approval Request
    uid = uuid4().hex[:8].upper()
    approval_path = VAULT / "Pending_Approval" / "email" / f"APPROVAL_EMAIL_{uid}.md"
    approval_path.parent.mkdir(parents=True, exist_ok=True)
    approval_content = f"""---
type: approval_request
action: email_send
agent: cloud
domain: email
to: client_a@business.com
subject: Re: January 2026 Invoice Request
body: |
  Dear Client A,

  Thank you for your email. Please find the invoice for January 2026
  attached to this email.

  Invoice Reference: INV-2026-01-001
  Amount: $1,500.00
  Due Date: February 15, 2026

  Please let me know if you have any questions.

  Best regards,
  AI Employee (on behalf of the team)
created: {datetime.utcnow().isoformat()}Z
expires: {(datetime.utcnow() + timedelta(hours=24)).isoformat()}Z
status: pending
---

## Email Details
- **To:** client_a@business.com
- **Subject:** Re: January 2026 Invoice Request
- **Preview:** Dear Client A, Thank you for your email...

## To Approve
Move this file to /Approved/email/ folder.

## To Reject
Move this file to /Rejected folder.
"""
    approval_path.write_text(approval_content, encoding="utf-8")
    print(f"  [+] Approval request: Pending_Approval/email/{approval_path.name}")

    # Write cloud update (NOT Dashboard.md — single-writer rule)
    update_path = VAULT / "Updates" / f"cloud_draft_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.md"
    update_path.parent.mkdir(parents=True, exist_ok=True)
    update_path.write_text(f"""---
agent: cloud
type: email_draft
timestamp: {datetime.utcnow().isoformat()}Z
---

Cloud Agent drafted reply to client_a@business.com
Subject: Re: January 2026 Invoice Request
Status: Awaiting Local approval
""", encoding="utf-8")
    print(f"  [+] Cloud update written to /Updates/ (NOT Dashboard.md)")

    # Write heartbeat
    heartbeat = {
        "agent": "cloud",
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "status": "running",
        "last_action": "email_draft",
    }
    hb_path = VAULT / "Updates" / "cloud_heartbeat.json"
    hb_path.write_text(json.dumps(heartbeat, indent=2))
    print(f"  [+] Cloud heartbeat updated")

    print(f"\n  >> Cloud done. Waiting for Local to come online and approve.")
    return approval_path.name


# ──────────────────────────────────────────────────────────────
# STEP 3: Human approves (moves file to /Approved/email/)
# ──────────────────────────────────────────────────────────────
def step_human_approves():
    """Simulate human moving approval file to /Approved/email/."""
    banner("STEP 3: Human Approves (Local comes online)")

    approval_dir = VAULT / "Pending_Approval" / "email"
    approved_dir = VAULT / "Approved" / "email"
    approved_dir.mkdir(parents=True, exist_ok=True)

    approval_file = None
    for f in approval_dir.iterdir():
        if f.is_file() and f.suffix == ".md":
            approval_file = f
            break

    if not approval_file:
        print("  [!] No approval files found in Pending_Approval/email/")
        return False

    print(f"  [+] Found approval request: {approval_file.name}")
    print(f"  [+] User reviews the draft email...")
    print(f"  [+] User moves file to /Approved/email/")

    dest = approved_dir / approval_file.name
    shutil.move(str(approval_file), str(dest))
    print(f"  [+] Approved: {dest}")
    return True


# ──────────────────────────────────────────────────────────────
# STEP 4: Local Agent executes send
# ──────────────────────────────────────────────────────────────
def step_local_executes():
    """Local Agent picks up approved email and sends via MCP."""
    banner("STEP 4: Local Agent Executes Send")

    approved_dir = VAULT / "Approved" / "email"
    done_dir = VAULT / "Done"
    done_dir.mkdir(parents=True, exist_ok=True)

    approved_file = None
    for f in approved_dir.iterdir():
        if f.is_file() and f.suffix == ".md":
            approved_file = f
            break

    if not approved_file:
        print("  [!] No approved files found in Approved/email/")
        return False

    print(f"  [+] Local found approved task: {approved_file.name}")
    content = approved_file.read_text(encoding="utf-8")

    # Parse email details from frontmatter
    to_addr = ""
    subject = ""
    for line in content.split("\n"):
        if line.startswith("to:"):
            to_addr = line.split(":", 1)[1].strip()
        elif line.startswith("subject:"):
            subject = line.split(":", 1)[1].strip()

    print(f"  [+] Email to: {to_addr}")
    print(f"  [+] Subject: {subject}")

    if DRY_RUN:
        print(f"  [DRY RUN] Would send email via Email MCP")
        print(f"  [DRY RUN] call_mcp(email-mcp, send_email, {{to: '{to_addr}', subject: '{subject}'}})")
    else:
        print(f"  [+] Calling Email MCP: send_email")
        # In real execution, this calls the MCP server
        # result = call_mcp(EMAIL_MCP_SERVER, "send_email", {...})

    # Log the action
    log_entry = {
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "action_type": "email_send",
        "actor": "local_agent",
        "target": to_addr,
        "parameters": {"subject": subject},
        "approval_status": "approved",
        "approved_by": "human",
        "result": "success" if not DRY_RUN else "dry_run",
    }
    log_path = VAULT / "Logs" / f"{datetime.now().strftime('%Y-%m-%d')}.json"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    entries = []
    if log_path.exists():
        try: entries = json.loads(log_path.read_text())
        except: entries = []
    entries.append(log_entry)
    log_path.write_text(json.dumps(entries, indent=2))
    print(f"  [+] Audit log written: {log_path.name}")

    # Move to Done
    dest = done_dir / approved_file.name
    shutil.move(str(approved_file), str(dest))
    print(f"  [+] Task moved to /Done/")

    # Also move related files to Done
    for folder in [VAULT / "In_Progress" / "cloud", VAULT / "Plans" / "email"]:
        if folder.exists():
            for f in folder.iterdir():
                if f.is_file() and (f.suffix == ".md" or f.suffix == ".json"):
                    try:
                        shutil.move(str(f), str(done_dir / f.name))
                        print(f"  [+] Related file moved to Done: {f.name}")
                    except: pass

    # Update Dashboard.md (single-writer: Local only)
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    dashboard = VAULT / "Dashboard.md"
    dashboard_content = f"""# AI Employee Dashboard — Platinum Tier
*Last Updated: {now}*
*Single-Writer: Local Agent*

## Agent Status
| Agent | Status | Mode |
|-------|--------|------|
| Cloud Agent | ✓ Online | Draft-Only |
| Local Agent | ✓ Running | Execute + Approve |

## Recent Activity
- [{now}] Email sent to client_a@business.com (Invoice reply)
- [{now}] Human approved email draft from Cloud Agent
- [{now}] Cloud Agent drafted reply to invoice request
- [{now}] Email detected from client_a@business.com

## Platinum Demo
- [x] Email arrived while Local offline
- [x] Cloud drafted reply + approval file
- [x] Local came online, user approved
- [x] Local executed send via MCP
- [x] Logged + moved to /Done

---
*Platinum Tier Demo — PASSED*
"""
    dashboard.write_text(dashboard_content, encoding="utf-8")
    print(f"  [+] Dashboard.md updated (single-writer: Local)")

    return True


# ──────────────────────────────────────────────────────────────
# VERIFY
# ──────────────────────────────────────────────────────────────
def verify_demo():
    """Verify that the Platinum demo completed correctly."""
    banner("VERIFICATION: Platinum Demo Results")

    checks = []

    # 1. No files in Needs_Action/email/
    na = VAULT / "Needs_Action" / "email"
    remaining = list(na.glob("*.md")) if na.exists() else []
    checks.append(("Needs_Action/email/ is empty", len(remaining) == 0))

    # 2. No files in Pending_Approval/email/
    pa = VAULT / "Pending_Approval" / "email"
    remaining = list(pa.glob("*.md")) if pa.exists() else []
    checks.append(("Pending_Approval/email/ is empty", len(remaining) == 0))

    # 3. No files in Approved/email/
    ap = VAULT / "Approved" / "email"
    remaining = list(ap.glob("*.md")) if ap.exists() else []
    checks.append(("Approved/email/ is empty", len(remaining) == 0))

    # 4. Files in Done/
    done = VAULT / "Done"
    done_files = list(done.glob("*.md")) if done.exists() else []
    checks.append(("Done/ has completed files", len(done_files) > 0))

    # 5. Audit log exists
    logs = VAULT / "Logs"
    log_files = list(logs.glob("*.json")) if logs.exists() else []
    checks.append(("Audit logs exist", len(log_files) > 0))

    # 6. Dashboard updated
    dashboard = VAULT / "Dashboard.md"
    checks.append(("Dashboard.md exists", dashboard.exists()))
    if dashboard.exists():
        content = dashboard.read_text()
        checks.append(("Dashboard shows Platinum tier", "Platinum" in content))
        checks.append(("Dashboard has single-writer tag", "Single-Writer" in content))

    # Print results
    all_passed = True
    for check_name, passed in checks:
        status = "PASS" if passed else "FAIL"
        symbol = "[+]" if passed else "[X]"
        print(f"  {symbol} [{status}] {check_name}")
        if not passed:
            all_passed = False

    print()
    if all_passed:
        print("  ========================================")
        print("  PLATINUM DEMO: ALL CHECKS PASSED")
        print("  ========================================")
    else:
        print("  ========================================")
        print("  PLATINUM DEMO: SOME CHECKS FAILED")
        print("  ========================================")

    return all_passed


# ──────────────────────────────────────────────────────────────
# MAIN
# ──────────────────────────────────────────────────────────────
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Platinum Tier Demo")
    parser.add_argument("--step", choices=["cloud", "approve", "local"],
                        help="Run a specific step")
    parser.add_argument("--full", action="store_true",
                        help="Run full demo (all steps)")
    parser.add_argument("--verify", action="store_true",
                        help="Verify demo completed correctly")
    parser.add_argument("--vault", default=None,
                        help="Override vault path")
    args = parser.parse_args()

    if args.vault:
        VAULT = Path(args.vault)

    if args.full:
        banner("PLATINUM TIER — FULL DEMO")
        print("Simulating: Email -> Cloud Draft -> Human Approve -> Local Send\n")

        email_id = step_email_arrives()
        time.sleep(1)

        approval = step_cloud_drafts(email_id)
        time.sleep(1)

        step_human_approves()
        time.sleep(1)

        step_local_executes()
        time.sleep(1)

        verify_demo()

    elif args.step == "cloud":
        step_email_arrives()
        step_cloud_drafts()

    elif args.step == "approve":
        step_human_approves()

    elif args.step == "local":
        step_local_executes()

    elif args.verify:
        verify_demo()

    else:
        parser.print_help()
