# Local Agent Skill — Platinum Tier

## Purpose
Local Agent runs on the user's machine handling task execution, approvals, and local-only domains (WhatsApp, payments). It is the ONLY process that writes to Dashboard.md (single-writer rule).

## Tier
Platinum

## Components
- `local_orchestrator.py` — Main local process
- `domain_router.py` — Routes tasks + claim-by-move
- `vault_sync.py` — Git sync with Cloud
- `a2a_framework.py` — Agent-to-Agent communication

## Work-Zone Ownership
| Domain | Owner | Action |
|--------|-------|--------|
| Email | LOCAL | Execute approved sends |
| Social | LOCAL | Execute approved posts |
| WhatsApp | LOCAL | Full ownership (process + execute) |
| Payments | LOCAL | Full ownership (process + execute) |

## Configuration
```bash
VAULT_PATH=./AI_Employee_Vault
AGENT_MODE=local
DRY_RUN=false
EMAIL_MCP_SERVER=./mcp-servers/email-mcp/index.js
ODOO_MCP_SERVER=./mcp-servers/odoo-mcp/index.js
```

## Usage
```bash
# Start local agent
python local_orchestrator.py --live

# Single cycle
python local_orchestrator.py --once

# Dry run
python local_orchestrator.py --dry-run
```

## Processing Flow
1. Pulls vault from Git (syncs Cloud changes)
2. Routes unclassified tasks to domain folders
3. Processes local-only domains (WhatsApp, payments)
4. Executes approved tasks from `/Approved/<domain>/`
5. Merges Cloud updates into Dashboard.md
6. Pushes changes back via Git

## Single-Writer Dashboard.md
- ONLY Local Agent writes to `Dashboard.md`
- Cloud Agent writes to `/Updates/` folder
- Local merges `/Updates/` into Dashboard.md each cycle
- Prevents race conditions and data loss

## Execution Handlers
- `execute_email_send()` — Calls Email MCP via JSON-RPC
- `execute_social_post()` — Routes to LinkedIn/Facebook/Twitter MCPs
- `execute_payment()` — Calls Odoo MCP for invoice/payment
- `process_whatsapp_task()` — Creates plan + approval for WhatsApp replies

## Testing
```bash
# Test email execution
echo "---\naction: email_send\nto: test@test.com\nsubject: Test\nbody: Hello\n---" > AI_Employee_Vault/Approved/email/test.md
python local_orchestrator.py --dry-run --once
```
