# Cloud Agent Skill — Platinum Tier

## Purpose
Cloud Agent runs 24/7 on a remote VM handling draft-only operations for email and social media domains. It monitors incoming tasks, creates draft replies/posts, and writes approval requests — but NEVER executes final send/post actions.

## Tier
Platinum

## Components
- `cloud_orchestrator.py` — Main cloud process
- `vault_sync.py` — Git-based vault sync with Local
- `domain_router.py` — Routes tasks to domain folders
- `a2a_framework.py` — Agent-to-Agent communication

## Work-Zone Ownership
| Domain | Owner | Action |
|--------|-------|--------|
| Email | CLOUD | Draft replies, triage inbox |
| Social | CLOUD | Draft posts, schedule content |
| WhatsApp | LOCAL | _(never touched by Cloud)_ |
| Payments | LOCAL | _(never touched by Cloud)_ |

## Configuration
```bash
# Environment variables
VAULT_PATH=./AI_Employee_Vault
VAULT_REMOTE=git@github.com:user/vault.git
AGENT_MODE=cloud
DRY_RUN=false
GMAIL_CREDS=/path/to/credentials.json
```

## Usage
```bash
# Start cloud agent
python cloud_orchestrator.py --live

# Or via PM2
pm2 start ecosystem.cloud.config.js
```

## How It Works
1. Pulls vault from Git every 60 seconds
2. Scans `/Needs_Action/email/` and `/Needs_Action/social/`
3. Claims task (moves to `/In_Progress/cloud/`)
4. Creates draft plan in `/Plans/<domain>/`
5. Creates approval request in `/Pending_Approval/<domain>/`
6. Writes status updates to `/Updates/` (NOT Dashboard.md)
7. Pushes vault changes via Git
8. Local Agent picks up approval files when user comes online

## Security Rules
- Cloud NEVER stores WhatsApp sessions, banking creds, or payment tokens
- Only markdown/state files are synced via Git
- `.env`, `credentials.json`, `token.json` are in `.gitignore`
- Cloud creates drafts only — Local executes final actions

## Testing
```bash
# Test in dry-run mode
python cloud_orchestrator.py --dry-run --once

# Simulate email arrival
echo "---\ntype: email\nfrom: test@example.com\nsubject: Test\n---\nTest email body" > AI_Employee_Vault/Needs_Action/email/EMAIL_test.md

# Verify draft was created
ls AI_Employee_Vault/Plans/email/
ls AI_Employee_Vault/Pending_Approval/email/
```

## Error Handling
- Retries on transient errors (network, API rate limits)
- Queues failed actions for later processing
- Writes heartbeat to `/Updates/cloud_heartbeat.json`
- Graceful shutdown on SIGTERM
