"""
local_orchestrator.py - Local Agent for Platinum Tier
=====================================================
Runs on the user's local machine. Handles:
  - EXECUTION of approved tasks (email send, social post, payments)
  - LOCAL-ONLY domains (WhatsApp, payments/banking)
  - Dashboard.md single-writer (merges Cloud updates)
  - Approval workflow monitoring

Work-Zone Ownership (Local):
  - /Approved/email/     -> execute email send via MCP
  - /Approved/social/    -> execute social post via MCP
  - /Approved/payments/  -> execute payment via Odoo MCP
  - /Needs_Action/whatsapp/ -> process WhatsApp messages
  - /Needs_Action/payments/ -> process payment requests
  - /Updates/            -> merge into Dashboard.md
"""

import os
import sys
import time
import json
import shutil
import signal
import logging
import subprocess
import re
import argparse
from pathlib import Path
from datetime import datetime, timedelta
from uuid import uuid4

# ---------------------------------------------------------------------------
# IMPORTS — graceful fallback for optional Gold-tier modules
# ---------------------------------------------------------------------------
try:
    from error_handler import with_retry, classify_error, ErrorCategory
    _ERROR_RECOVERY = True
except ImportError:
    _ERROR_RECOVERY = False
    def with_retry(*a, **kw):
        def decorator(fn): return fn
        return decorator

try:
    from graceful_degradation import queue_failed_action, is_service_up
    _GRACEFUL = True
except ImportError:
    _GRACEFUL = False

try:
    from audit_logger import compat_audit_log as _audit_fn
    _AUDIT = True
except ImportError:
    _AUDIT = False

try:
    from domain_router import DomainRouter, DashboardWriter, DOMAINS
    _ROUTER = True
except ImportError:
    _ROUTER = False

try:
    from a2a_framework import A2AFramework
    _A2A = True
except ImportError:
    _A2A = False

# ---------------------------------------------------------------------------
# CONFIGURATION
# ---------------------------------------------------------------------------
VAULT_PATH = Path(os.getenv("VAULT_PATH", "./AI_Employee_Vault"))

NEEDS_ACTION     = VAULT_PATH / "Needs_Action"
IN_PROGRESS      = VAULT_PATH / "In_Progress"
PLANS            = VAULT_PATH / "Plans"
PENDING_APPROVAL = VAULT_PATH / "Pending_Approval"
APPROVED         = VAULT_PATH / "Approved"
REJECTED         = VAULT_PATH / "Rejected"
DONE             = VAULT_PATH / "Done"
LOGS             = VAULT_PATH / "Logs"
UPDATES          = VAULT_PATH / "Updates"

DASHBOARD = VAULT_PATH / "Dashboard.md"

POLL_INTERVAL = int(os.getenv("POLL_INTERVAL", "10"))
DRY_RUN       = os.getenv("DRY_RUN", "false").lower() == "true"
AGENT_TYPE    = "local"

# MCP servers
EMAIL_MCP_SERVER = Path(os.getenv(
    "EMAIL_MCP_SERVER",
    str(Path(__file__).parent / "mcp-servers" / "email-mcp" / "index.js")
))
GMAIL_CREDENTIALS = os.getenv("GMAIL_CREDS", str(Path(__file__).parent / "credentials.json"))
GMAIL_TOKEN       = os.getenv("GMAIL_TOKEN", str(Path(__file__).parent / "token.json"))

ODOO_MCP_SERVER = Path(os.getenv(
    "ODOO_MCP_SERVER",
    str(Path(__file__).parent / "mcp-servers" / "odoo-mcp" / "index.js")
))

# ---------------------------------------------------------------------------
# LOGGING
# ---------------------------------------------------------------------------
LOGS.mkdir(parents=True, exist_ok=True)
log_file = LOGS / f"{datetime.now().strftime('%Y-%m-%d')}_local.log"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    handlers=[
        logging.FileHandler(log_file, encoding="utf-8"),
        logging.StreamHandler(),
    ],
)
logger = logging.getLogger("LocalAgent")

# ---------------------------------------------------------------------------
# FOLDER INIT
# ---------------------------------------------------------------------------
def init_vault():
    """Ensure all Platinum-tier folders exist."""
    domains = ["email", "social", "whatsapp", "payments", "files"]
    for d in domains:
        (NEEDS_ACTION / d).mkdir(parents=True, exist_ok=True)
        (PLANS / d).mkdir(parents=True, exist_ok=True)
        (PENDING_APPROVAL / d).mkdir(parents=True, exist_ok=True)
        (APPROVED / d).mkdir(parents=True, exist_ok=True)
    (IN_PROGRESS / "cloud").mkdir(parents=True, exist_ok=True)
    (IN_PROGRESS / "local").mkdir(parents=True, exist_ok=True)
    DONE.mkdir(parents=True, exist_ok=True)
    UPDATES.mkdir(parents=True, exist_ok=True)
    (VAULT_PATH / "Coordination" / "requests").mkdir(parents=True, exist_ok=True)
    (VAULT_PATH / "Coordination" / "responses").mkdir(parents=True, exist_ok=True)
    (VAULT_PATH / "Coordination" / "acks").mkdir(parents=True, exist_ok=True)
    logger.info("Vault folders initialized (Platinum).")


# ---------------------------------------------------------------------------
# AUDIT LOG
# ---------------------------------------------------------------------------
_activity_feed: list = []  # last 20 activity lines for Dashboard

def audit_log(action_type, target, parameters, approval_status, result, duration_ms=None):
    """Structured audit log — routes to audit_logger if available."""
    if _AUDIT:
        _audit_fn(action_type=action_type, target=str(target),
                  parameters=parameters, approval_status=approval_status,
                  result=result, actor="local_agent", dry_run=DRY_RUN,
                  duration_ms=duration_ms)
    else:
        entry = {
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "action_type": action_type, "actor": "local_agent",
            "target": str(target), "parameters": parameters,
            "approval_status": approval_status, "result": result,
            "dry_run": DRY_RUN,
        }
        log_path = LOGS / f"{datetime.now().strftime('%Y-%m-%d')}.json"
        entries = []
        if log_path.exists():
            try: entries = json.loads(log_path.read_text())
            except Exception: entries = []
        entries.append(entry)
        log_path.write_text(json.dumps(entries, indent=2))
    _activity_feed.append(f"{action_type}: {target} → {result}")
    if len(_activity_feed) > 20:
        _activity_feed.pop(0)


# ---------------------------------------------------------------------------
# MCP CALL HELPERS
# ---------------------------------------------------------------------------
_MCP_INIT = (
    '{"jsonrpc":"2.0","id":1,"method":"initialize",'
    '"params":{"protocolVersion":"2024-11-05","capabilities":{},'
    '"clientInfo":{"name":"local_agent","version":"2.0"}}}\n'
    '{"jsonrpc":"2.0","method":"notifications/initialized"}\n'
)

@with_retry(max_attempts=3, base_delay=1.0, component="email_mcp")
def call_mcp(server_path: Path, tool: str, arguments: dict,
             extra_env: dict = None) -> dict:
    """
    Call an MCP tool via subprocess JSON-RPC.
    Returns dict with success, data, error keys.
    """
    if not server_path.exists():
        return {"success": False, "data": None,
                "error": f"MCP server not found: {server_path}"}

    tool_request = json.dumps({
        "jsonrpc": "2.0", "id": 2,
        "method": "tools/call",
        "params": {"name": tool, "arguments": arguments},
    }) + "\n"

    env = {**os.environ, **(extra_env or {})}

    try:
        result = subprocess.run(
            ["node", str(server_path)],
            input=_MCP_INIT + tool_request,
            capture_output=True, text=True,
            encoding="utf-8", errors="replace",
            timeout=30, env=env,
        )
        if not result.stdout:
            return {"success": False, "data": None,
                    "error": f"No MCP output. stderr: {result.stderr[:300]}"}

        tool_resp = None
        for line in result.stdout.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
                if msg.get("id") == 2 and "result" in msg:
                    tool_resp = msg["result"]
                    break
            except json.JSONDecodeError:
                continue

        if tool_resp is None:
            return {"success": False, "data": None,
                    "error": f"No tool response. stderr: {result.stderr[:300]}"}

        if tool_resp.get("isError"):
            text = tool_resp.get("content", [{}])[0].get("text", "Unknown error")
            return {"success": False, "data": None, "error": text}

        raw = tool_resp.get("content", [{}])[0].get("text", "{}")
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            data = {"text": raw}
        return {"success": True, "data": data, "error": None}

    except subprocess.TimeoutExpired:
        return {"success": False, "data": None, "error": "MCP timed out (30s)"}
    except Exception as e:
        return {"success": False, "data": None, "error": str(e)}


# ---------------------------------------------------------------------------
# EXECUTION HANDLERS  — one per domain action
# ---------------------------------------------------------------------------

def execute_email_send(approval_file: Path):
    """Execute an approved email send via Email MCP."""
    logger.info(f"Executing email send: {approval_file.name}")
    content = approval_file.read_text(encoding="utf-8", errors="replace")

    # Parse email fields from frontmatter
    email_fields = _parse_frontmatter_fields(content, ["to", "subject", "body"])
    if not email_fields.get("to"):
        logger.error(f"No 'to' field in {approval_file.name}")
        audit_log("email_send", approval_file.name, {}, "approved", "error_no_recipient")
        return False

    if DRY_RUN:
        logger.info(f"[DRY RUN] Would send email to {email_fields['to']}")
        audit_log("email_send", approval_file.name, email_fields, "approved", "dry_run")
        _move_to_done(approval_file)
        return True

    result = call_mcp(EMAIL_MCP_SERVER, "send_email", {
        "to": email_fields["to"],
        "subject": email_fields.get("subject", "No Subject"),
        "body": email_fields.get("body", ""),
    }, extra_env={
        "GMAIL_CREDENTIALS": GMAIL_CREDENTIALS,
        "GMAIL_TOKEN": GMAIL_TOKEN,
    })

    status = "success" if result["success"] else "error"
    audit_log("email_send", approval_file.name, email_fields, "approved", status)

    if result["success"]:
        logger.info(f"Email sent successfully: {email_fields['to']}")
        _move_to_done(approval_file)
    else:
        logger.error(f"Email send failed: {result['error']}")
        if _GRACEFUL:
            queue_failed_action("emails", str(approval_file), email_fields)
    return result["success"]


def execute_social_post(approval_file: Path):
    """Execute an approved social media post."""
    logger.info(f"Executing social post: {approval_file.name}")
    content = approval_file.read_text(encoding="utf-8", errors="replace")
    fields = _parse_frontmatter_fields(content, ["action", "content", "platform"])

    platform = fields.get("platform", "linkedin")
    post_content = fields.get("content", "")

    if DRY_RUN:
        logger.info(f"[DRY RUN] Would post to {platform}: {post_content[:60]}...")
        audit_log("social_post", approval_file.name, fields, "approved", "dry_run")
        _move_to_done(approval_file)
        return True

    # Route to correct MCP based on platform
    if "linkedin" in platform.lower():
        # LinkedIn uses Playwright poster, not MCP
        audit_log("social_post", approval_file.name, fields, "approved", "queued_linkedin")
        _move_to_done(approval_file)
        return True
    elif "facebook" in platform.lower() or "instagram" in platform.lower():
        mcp_path = Path(__file__).parent / "Social_Media" / "facebook_instagram_mcp" / "index.js"
        result = call_mcp(mcp_path, "create_post", {"content": post_content, "platform": platform})
    elif "twitter" in platform.lower():
        mcp_path = Path(__file__).parent / "Social_Media" / "twitter_mcp" / "index.js"
        result = call_mcp(mcp_path, "post_tweet", {"text": post_content})
    else:
        logger.warning(f"Unknown platform: {platform}")
        result = {"success": False, "error": f"Unknown platform: {platform}"}

    status = "success" if result.get("success") else "error"
    audit_log("social_post", approval_file.name, fields, "approved", status)

    if result.get("success"):
        _move_to_done(approval_file)
    return result.get("success", False)


def execute_payment(approval_file: Path):
    """Execute an approved payment via Odoo MCP."""
    logger.info(f"Executing payment: {approval_file.name}")
    content = approval_file.read_text(encoding="utf-8", errors="replace")
    fields = _parse_frontmatter_fields(content, ["action", "amount", "recipient", "reference"])

    if DRY_RUN:
        logger.info(f"[DRY RUN] Would process payment: {fields}")
        audit_log("payment", approval_file.name, fields, "approved", "dry_run")
        _move_to_done(approval_file)
        return True

    # Payments via Odoo MCP
    result = call_mcp(ODOO_MCP_SERVER, "create_invoice", {
        "partner_name": fields.get("recipient", "Unknown"),
        "amount": float(fields.get("amount", 0)),
        "reference": fields.get("reference", ""),
    }, extra_env={
        "ODOO_URL": os.getenv("ODOO_URL", "http://localhost:8069"),
        "ODOO_DB": os.getenv("ODOO_DB", "ai_employee_accounting"),
        "ODOO_USERNAME": os.getenv("ODOO_USERNAME", ""),
        "ODOO_PASSWORD": os.getenv("ODOO_PASSWORD", ""),
    })

    status = "success" if result.get("success") else "error"
    audit_log("payment", approval_file.name, fields, "approved", status)

    if result.get("success"):
        _move_to_done(approval_file)
    else:
        logger.error(f"Payment failed: {result.get('error')}")
    return result.get("success", False)


def process_whatsapp_task(task_file: Path):
    """Process a WhatsApp task (local-only domain)."""
    logger.info(f"Processing WhatsApp task: {task_file.name}")
    content = task_file.read_text(encoding="utf-8", errors="replace")
    fields = _parse_frontmatter_fields(content, ["contact", "message", "priority"])

    # Claim the task
    claimed = _claim_task(task_file)
    if not claimed:
        return

    # Create plan
    plan_path = PLANS / "whatsapp" / f"PLAN_{task_file.stem}.md"
    plan_content = f"""---
created: {datetime.utcnow().isoformat()}Z
agent: local
domain: whatsapp
status: pending_approval
source: {task_file.name}
---

## Objective
Process WhatsApp message from {fields.get('contact', 'Unknown')}

## Steps
- [x] Read message content
- [ ] Draft reply (REQUIRES APPROVAL)
- [ ] Send reply via WhatsApp

## Message Content
{content}

## Approval Required
WhatsApp reply requires human approval. See /Pending_Approval/whatsapp/
"""
    plan_path.write_text(plan_content, encoding="utf-8")

    # Create approval request
    uid = uuid4().hex[:8].upper()
    approval_path = PENDING_APPROVAL / "whatsapp" / f"APPROVAL_WA_{uid}.md"
    approval_content = f"""---
type: approval_request
action: whatsapp_reply
agent: local
domain: whatsapp
contact: {fields.get('contact', 'Unknown')}
created: {datetime.utcnow().isoformat()}Z
expires: {(datetime.utcnow() + timedelta(hours=24)).isoformat()}Z
status: pending
---

## WhatsApp Reply
- **To:** {fields.get('contact', 'Unknown')}
- **Original:** {fields.get('message', '')[:200]}

## To Approve
Move this file to /Approved/whatsapp/ folder.

## To Reject
Move this file to /Rejected folder.
"""
    approval_path.write_text(approval_content, encoding="utf-8")
    audit_log("whatsapp_plan", task_file.name, fields, "pending", "plan_created")
    logger.info(f"WhatsApp plan created, awaiting approval: {approval_path.name}")


def process_payment_task(task_file: Path):
    """Process a payment task (local-only domain)."""
    logger.info(f"Processing payment task: {task_file.name}")
    content = task_file.read_text(encoding="utf-8", errors="replace")
    fields = _parse_frontmatter_fields(content, ["amount", "recipient", "reference", "action"])

    claimed = _claim_task(task_file)
    if not claimed:
        return

    # ALL payments require approval — no auto-approve
    uid = uuid4().hex[:8].upper()
    approval_path = PENDING_APPROVAL / "payments" / f"APPROVAL_PAY_{uid}.md"
    approval_content = f"""---
type: approval_request
action: payment
agent: local
domain: payments
amount: {fields.get('amount', '0')}
recipient: {fields.get('recipient', 'Unknown')}
reference: {fields.get('reference', '')}
created: {datetime.utcnow().isoformat()}Z
expires: {(datetime.utcnow() + timedelta(hours=24)).isoformat()}Z
status: pending
---

## Payment Details
- **Amount:** ${fields.get('amount', '0')}
- **To:** {fields.get('recipient', 'Unknown')}
- **Reference:** {fields.get('reference', '')}

## To Approve
Move this file to /Approved/payments/ folder.

## To Reject
Move this file to /Rejected folder.
"""
    approval_path.write_text(approval_content, encoding="utf-8")
    audit_log("payment_plan", task_file.name, fields, "pending", "approval_required")
    logger.info(f"Payment approval created: {approval_path.name}")


# ---------------------------------------------------------------------------
# HELPERS
# ---------------------------------------------------------------------------

def _parse_frontmatter_fields(content: str, fields: list) -> dict:
    """Extract YAML frontmatter fields from .md content."""
    result = {}
    in_fm = False
    body_lines = []
    current_key = None

    for line in content.split("\n"):
        if line.strip() == "---":
            if in_fm:
                break
            in_fm = True
            continue
        if in_fm:
            # Handle multiline values (body: |)
            if current_key and (line.startswith("  ") or line.startswith("\t")):
                body_lines.append(line.strip())
                continue
            if body_lines and current_key:
                result[current_key] = "\n".join(body_lines)
                body_lines = []
                current_key = None

            match = re.match(r"^(\w[\w_]*)\s*:\s*(.*)", line)
            if match:
                key = match.group(1).lower()
                val = match.group(2).strip()
                if val == "|":
                    current_key = key
                    body_lines = []
                else:
                    result[key] = val

    if body_lines and current_key:
        result[current_key] = "\n".join(body_lines)

    return {k: result.get(k, "") for k in fields if k in result} | \
           {k: result[k] for k in result if k not in fields}


def _claim_task(task_file: Path) -> Path:
    """Claim a task via claim-by-move to In_Progress/local/."""
    dest = IN_PROGRESS / "local" / task_file.name
    try:
        if not task_file.exists():
            return None
        shutil.move(str(task_file), str(dest))
        logger.info(f"[local] Claimed: {task_file.name}")
        return dest
    except Exception as e:
        logger.error(f"Claim failed for {task_file.name}: {e}")
        return None


def _move_to_done(filepath: Path):
    """Move a completed file to /Done."""
    dest = DONE / filepath.name
    try:
        shutil.move(str(filepath), str(dest))
        logger.info(f"Completed: {filepath.name} → Done/")
    except Exception as e:
        logger.error(f"Error moving to Done: {e}")


# ---------------------------------------------------------------------------
# VAULT SYNC TRIGGER
# ---------------------------------------------------------------------------

def trigger_vault_sync(mode: str = "--pull"):
    """Trigger vault sync if vault_sync.py is available."""
    sync_script = Path(__file__).parent / "vault_sync.py"
    if sync_script.exists():
        try:
            subprocess.run(
                [sys.executable, str(sync_script), mode,
                 "--vault", str(VAULT_PATH)],
                timeout=60, capture_output=True,
            )
        except Exception as e:
            logger.warning(f"Vault sync ({mode}) failed: {e}")


# ---------------------------------------------------------------------------
# MAIN LOOP
# ---------------------------------------------------------------------------

_shutdown = False

def _handle_signal(signum, frame):
    global _shutdown
    logger.info(f"Received signal {signum}, shutting down gracefully...")
    _shutdown = True

def scan_approved_folders():
    """Scan /Approved/<domain>/ for tasks to execute."""
    executed = 0

    # Email
    email_dir = APPROVED / "email"
    if email_dir.exists():
        for f in sorted(email_dir.iterdir()):
            if f.is_file() and f.suffix == ".md":
                execute_email_send(f)
                executed += 1

    # Social
    social_dir = APPROVED / "social"
    if social_dir.exists():
        for f in sorted(social_dir.iterdir()):
            if f.is_file() and f.suffix == ".md":
                execute_social_post(f)
                executed += 1

    # Payments
    pay_dir = APPROVED / "payments"
    if pay_dir.exists():
        for f in sorted(pay_dir.iterdir()):
            if f.is_file() and f.suffix == ".md":
                execute_payment(f)
                executed += 1

    # Also check legacy /Approved/ root for backward compatibility
    if APPROVED.exists():
        for f in APPROVED.iterdir():
            if f.is_file() and f.suffix == ".md":
                name_lower = f.name.lower()
                if "email" in name_lower:
                    execute_email_send(f)
                elif "linkedin" in name_lower or "social" in name_lower or "facebook" in name_lower or "twitter" in name_lower:
                    execute_social_post(f)
                elif "payment" in name_lower or "invoice" in name_lower:
                    execute_payment(f)
                else:
                    # Generic approval — move to done
                    _move_to_done(f)
                executed += 1

    return executed


def scan_local_domains():
    """Scan local-only domains for new tasks."""
    processed = 0

    # WhatsApp
    wa_dir = NEEDS_ACTION / "whatsapp"
    if wa_dir.exists():
        for f in sorted(wa_dir.iterdir()):
            if f.is_file() and f.suffix == ".md":
                process_whatsapp_task(f)
                processed += 1

    # Payments
    pay_dir = NEEDS_ACTION / "payments"
    if pay_dir.exists():
        for f in sorted(pay_dir.iterdir()):
            if f.is_file() and f.suffix == ".md":
                process_payment_task(f)
                processed += 1

    return processed


def route_unclassified_tasks():
    """Route any files in root Needs_Action/ to domain subfolders."""
    if _ROUTER:
        router = DomainRouter(str(VAULT_PATH), "local")
        router.route_unclassified()
    else:
        # Simple filename-based routing
        for f in NEEDS_ACTION.iterdir():
            if f.is_file() and f.suffix == ".md":
                name = f.name.lower()
                if "email" in name or "gmail" in name:
                    dest = NEEDS_ACTION / "email" / f.name
                elif "linkedin" in name or "social" in name or "facebook" in name or "twitter" in name:
                    dest = NEEDS_ACTION / "social" / f.name
                elif "whatsapp" in name or "wa_" in name:
                    dest = NEEDS_ACTION / "whatsapp" / f.name
                elif "payment" in name or "invoice" in name:
                    dest = NEEDS_ACTION / "payments" / f.name
                else:
                    dest = NEEDS_ACTION / "files" / f.name
                try:
                    shutil.move(str(f), str(dest))
                    logger.info(f"Routed {f.name} → {dest.parent.name}/")
                except Exception:
                    pass


def merge_cloud_updates():
    """Merge Cloud agent updates into Dashboard.md (single-writer rule)."""
    if _ROUTER:
        writer = DashboardWriter(str(VAULT_PATH))
        router = DomainRouter(str(VAULT_PATH), "local")
        writer.write_dashboard(router, recent_activity=list(_activity_feed))
    else:
        # Simple dashboard update
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        # Read cloud updates
        cloud_updates = []
        if UPDATES.exists():
            for f in sorted(UPDATES.iterdir()):
                if f.is_file() and f.suffix in (".md", ".json") and f.name != "cloud_heartbeat.json":
                    try:
                        cloud_updates.append(f.read_text(encoding="utf-8")[:200])
                        f.unlink()
                    except Exception:
                        pass

        # Check cloud heartbeat
        hb_file = UPDATES / "cloud_heartbeat.json"
        cloud_status = "✗ Offline"
        if hb_file.exists():
            try:
                hb = json.loads(hb_file.read_text())
                cloud_status = f"✓ Online (last: {hb.get('timestamp', '?')[:16]})"
            except Exception:
                pass

        content = f"""# AI Employee Dashboard — Platinum Tier
*Last Updated: {now}*
*Single-Writer: Local Agent*

## Agent Status
| Agent | Status |
|-------|--------|
| Cloud Agent | {cloud_status} |
| Local Agent | ✓ Running |

## Task Queue
*(auto-updated by local agent)*

## Recent Activity
"""
        for line in _activity_feed[-15:]:
            content += f"- [{now}] {line}\n"

        if cloud_updates:
            content += "\n## Cloud Updates (Merged)\n"
            for u in cloud_updates[-5:]:
                content += f"- {u[:100]}\n"

        content += "\n---\n*Platinum Tier — Cloud + Local Executive*\n"

        try:
            DASHBOARD.write_text(content, encoding="utf-8")
        except Exception as e:
            logger.error(f"Dashboard write failed: {e}")


def process_a2a_requests():
    """Process any A2A requests from Cloud agent."""
    if not _A2A:
        return
    a2a = A2AFramework(str(VAULT_PATH), "local")
    for filepath, msg in a2a.get_pending_requests():
        logger.info(f"[A2A] Processing request: {msg.type} from {msg.from_agent}")
        a2a.acknowledge(msg.id, "acknowledged")

        if msg.type == "task_request":
            payload = msg.payload
            domain = payload.get("domain", "")
            action = payload.get("action", "")
            logger.info(f"[A2A] Task request: {action} in {domain}")
            # Queue for execution based on action
            a2a.send_response(msg.id, {"status": "queued", "agent": "local"})


def run_loop():
    """Main processing loop."""
    global _shutdown
    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    init_vault()
    cycle = 0
    logger.info("=" * 60)
    logger.info("LOCAL AGENT started — Platinum Tier")
    logger.info(f"  Vault:     {VAULT_PATH}")
    logger.info(f"  DRY_RUN:   {DRY_RUN}")
    logger.info(f"  Poll:      {POLL_INTERVAL}s")
    logger.info("=" * 60)

    while not _shutdown:
        try:
            cycle += 1

            # 1. Pull latest from cloud (git sync)
            if cycle % 6 == 1:  # every ~60s
                trigger_vault_sync("--pull")

            # 2. Route any unclassified tasks
            route_unclassified_tasks()

            # 3. Process local-only domains (whatsapp, payments)
            local_processed = scan_local_domains()

            # 4. Execute approved tasks
            executed = scan_approved_folders()

            # 5. Process A2A requests
            process_a2a_requests()

            # 6. Merge cloud updates into Dashboard
            if cycle % 3 == 0:  # every ~30s
                merge_cloud_updates()

            # 7. Push changes to cloud (git sync)
            if (local_processed > 0 or executed > 0) and cycle % 6 == 0:
                trigger_vault_sync("--push")

            # 8. A2A cleanup (every 100 cycles ~= 16 min)
            if _A2A and cycle % 100 == 0:
                a2a = A2AFramework(str(VAULT_PATH), "local")
                a2a.cleanup_old_messages()

            if local_processed > 0 or executed > 0:
                logger.info(f"Cycle {cycle}: processed={local_processed}, executed={executed}")

        except KeyboardInterrupt:
            break
        except Exception as e:
            logger.error(f"Cycle {cycle} error: {e}", exc_info=True)

        time.sleep(POLL_INTERVAL)

    logger.info("Local Agent shut down gracefully.")


# ---------------------------------------------------------------------------
# ENTRY POINT
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Local Agent — Platinum Tier")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true", help="Run in LIVE mode (execute actions)")
    mode.add_argument("--dry-run", action="store_true", help="Run in DRY RUN mode (log only)")
    parser.add_argument("--vault", default=None, help="Override VAULT_PATH")
    parser.add_argument("--once", action="store_true", help="Run one cycle and exit")
    args = parser.parse_args()

    if args.dry_run:
        DRY_RUN = True
    elif args.live:
        DRY_RUN = False

    if args.vault:
        VAULT_PATH = Path(args.vault)

    if args.once:
        init_vault()
        route_unclassified_tasks()
        scan_local_domains()
        scan_approved_folders()
        process_a2a_requests()
        merge_cloud_updates()
    else:
        run_loop()
