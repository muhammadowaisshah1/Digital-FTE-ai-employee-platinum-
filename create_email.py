#!/usr/bin/env python3
"""
Create and send email tasks via Silver Tier AI Employee system
Uses: Task File + Approval Workflow (Option 1)

Usage:
    python create_email.py --to recipient@example.com --subject "Title" --body "Content"
    python create_email.py --help
"""

import sys
import argparse
import io
from datetime import datetime
from pathlib import Path

# Fix Windows encoding
if sys.platform == "win32":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")


def create_email_task(to: str, subject: str, body: str, cc: str = None,
                      from_addr: str = "maviashah7654321@gmail.com"):
    """Create an email task file in Needs_Action/"""

    vault = Path("AI_Employee_Vault")
    needs_action = vault / "Needs_Action"

    # Verify vault exists
    if not vault.exists():
        print(f"❌ ERROR: {vault} not found")
        return False

    needs_action.mkdir(parents=True, exist_ok=True)

    # Generate filename
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_subject = subject.replace(" ", "_")[:40]
    filename = f"{ts}_gmail.com_{safe_subject}.md"

    # Build CC field
    cc_field = ""
    if cc:
        cc_field = f"cc: {cc}\n"

    # Create email task file
    content = f"""---
type: gmail
from: {from_addr}
to: {to}
{cc_field}subject: {subject}
body: {body}
action: email_send
---

{body}
"""

    # Write file
    file_path = needs_action / filename
    file_path.write_text(content, encoding="utf-8")

    print()
    print("=" * 70)
    print("📧 EMAIL TASK CREATED")
    print("=" * 70)
    print(f"File: {filename}")
    print(f"To: {to}")
    if cc:
        print(f"CC: {cc}")
    print(f"Subject: {subject}")
    print()
    print("WORKFLOW:")
    print("  1. ✓ Task created in: Needs_Action/")
    print("  2. ⏳ Orchestrator processes (10 seconds)")
    print("     • Creates PLAN_*.md (Claude reasoning)")
    print("     • Creates APPROVAL_*.md (approval request)")
    print("  3. 🔔 Desktop notification")
    print("  4. 👤 YOU APPROVE: Move APPROVAL_*.md to Approved/")
    print("  5. ✅ Email sends automatically via MCP")
    print("  6. 📋 Logged in: Logs/approvals.json")
    print()
    print("NEXT STEP: Check AI_Employee_Vault/Pending_Approval/ in 15 seconds")
    print("=" * 70)

    return True


def main():
    parser = argparse.ArgumentParser(
        description="Create email task for Silver Tier AI Employee",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python create_email.py \\
    --to client@example.com \\
    --subject "Project Update" \\
    --body "Here's the latest progress..."

  python create_email.py \\
    --to investor@fund.com \\
    --cc manager@company.com \\
    --subject "Quarterly Report" \\
    --body "Q1 Results..."
"""
    )

    parser.add_argument("--to", required=True, help="Recipient email address")
    parser.add_argument("--subject", required=True, help="Email subject line")
    parser.add_argument("--body", required=True, help="Email body content")
    parser.add_argument("--cc", help="CC recipient(s) (comma-separated)")
    parser.add_argument("--from", default="maviashah7654321@gmail.com",
                       dest="from_addr", help="Sender email (default: your email)")

    args = parser.parse_args()

    success = create_email_task(
        to=args.to,
        subject=args.subject,
        body=args.body,
        cc=args.cc,
        from_addr=args.from_addr
    )

    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
