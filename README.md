# Platinum Tier AI Employee — Always-On Cloud + Local Executive
**Owner:** Syed Owais Shah | **Version:** Platinum Tier | **Updated:** 2026-04-04

A production-grade autonomous AI Employee with **dual-agent architecture**: a Cloud Agent runs 24/7 on a remote VM handling drafts and triage, while a Local Agent on your machine handles execution, approvals, and sensitive operations. Built with Claude Code, Obsidian, MCP servers, and Git-synced vault.

---

## What It Does

| Capability | How |
|------------|-----|
| **Cloud Agent (24/7)** | Drafts email replies, triages inbox, schedules social posts |
| **Local Agent (on-demand)** | Executes approved sends, handles WhatsApp & payments |
| Domain-based task routing | `domain_router.py` → `Needs_Action/<domain>/` |
| Git-synced vault | `vault_sync.py` — Cloud ↔ Local every 60s |
| Claim-by-move pattern | First agent to move task owns it |
| Single-writer Dashboard | Only Local writes `Dashboard.md` |
| Plans every task | `plan_builder.py` → `Plans/<domain>/PLAN_*.md` |
| Human-in-the-loop | Approval files in `Pending_Approval/<domain>/` |
| Multi-step autonomous tasks | Ralph Wiggum loop (max 10 iterations) |
| Odoo accounting (Cloud-deployed) | Docker + HTTPS + daily backups |
| Social media (LinkedIn, Facebook, Twitter) | Social MCPs (draft on Cloud, post on Local) |
| Weekly CEO briefing | Sunday 11 PM PKT |
| A2A communication | Agent-to-Agent via vault messages |
| Error recovery | 5-category error handling + graceful degradation |

### Platinum Demo (Minimum Passing Gate)
```
Email arrives while Local offline →
Cloud drafts reply + writes approval →
Local returns, user approves →
Local executes send via MCP →
Logs + moves to /Done
```

Run: `python platinum_demo.py --full`

---

## Quick Start

### Prerequisites

| Requirement | Version | Check |
|-------------|---------|-------|
| Python | 3.13+ | `python --version` |
| Node.js | v24+ LTS | `node --version` |
| PM2 | Latest | `pm2 --version` |
| Git | Latest | `git --version` |
| Docker (for Cloud) | Latest | `docker --version` |

### 1. Install Dependencies

```bash
cd "D:/Digital_FTEs/Platinum"

# Python dependencies
pip install -r requirements.txt

# Node MCP servers
cd mcp-servers/email-mcp       && npm install && cd ../..
cd mcp-servers/odoo-mcp        && npm install && cd ../..
cd Social_Media/facebook_instagram_mcp && npm install && cd ../..
cd Social_Media/twitter_mcp    && npm install && cd ../..
```

### 2. Configure Credentials

Copy and fill in the `.env` file:

```bash
# D:/Digital_FTEs/Silver Tier/.env

# Gmail OAuth
GMAIL_CREDS=D:/Digital_FTEs/Silver Tier/credentials.json
GMAIL_TOKEN=D:/Digital_FTEs/Silver Tier/token.json

# Odoo 19 (local WSL2 instance)
ODOO_URL=http://localhost:8069
ODOO_DB=ai_employee_accounting
ODOO_USERNAME=syedowaisshahshah@gmail.com
ODOO_PASSWORD=SilverAdmin2024
ODOO_ADMIN_PASSWORD=SilverTierAdmin2024!

# Meta (Facebook/Instagram) — add when ready
META_ACCESS_TOKEN=
META_PAGE_ID=
META_IG_ACCOUNT_ID=

# Twitter/X — add when ready
TWITTER_API_KEY=
TWITTER_API_SECRET=
TWITTER_ACCESS_TOKEN=
TWITTER_ACCESS_TOKEN_SECRET=
TWITTER_BEARER_TOKEN=
```

### 3. Set Up Gmail OAuth

```bash
cd "D:/Digital_FTEs/Silver Tier/mcp-servers/email-mcp"
node gmail_auth.js
# Follow the browser prompt to authorize Gmail access
# token.json will be created automatically
```

### 4. Start Odoo (WSL2)

```bash
# In WSL2 terminal
sudo service postgresql start
cd ~/odoo19
source venv/bin/activate
python odoo-bin -c ~/odoo19/odoo.conf &

# Verify: open http://localhost:8069 in browser
```

### 5. Start All Processes

```bash
cd "D:/Digital_FTEs/Silver Tier"
pm2 start ecosystem.config.js
pm2 status         # Should show 10 processes
pm2 logs --lines 20  # Watch startup logs
```

### 6. Verify Everything Is Running

```bash
# Check system health
python health_check.py --status

# Run Odoo connection test (7 tests)
python Odoo_Integration/test_odoo_connection.py

# Generate a test CEO briefing
python CEO_Briefings/ceo_briefing_generator.py --dry-run
```

---

## Required Credentials

### Gmail (Required from Day 1)

1. Go to [Google Cloud Console](https://console.cloud.google.com)
2. Create a project → Enable Gmail API
3. Create OAuth 2.0 credentials (Desktop app)
4. Download as `credentials.json` → place in project root
5. Run `node gmail_auth.js` to generate `token.json`

**Scopes needed:** `gmail.readonly` + `gmail.compose` + `gmail.send`

### Odoo 19 (Required for Accounting)

Odoo runs locally in WSL2. No external account needed.

```ini
URL:      http://localhost:8069
Database: ai_employee_accounting
User:     syedowaisshahshah@gmail.com
Password: SilverAdmin2024
```

### Meta (Facebook/Instagram) — Optional

1. Create app at [Meta Developer Portal](https://developers.facebook.com)
2. Add Facebook Login + Instagram Basic Display products
3. Generate Page Access Token (long-lived)
4. Add to `.env`: `META_ACCESS_TOKEN`, `META_PAGE_ID`, `META_IG_ACCOUNT_ID`

### Twitter/X — Optional

1. Apply at [developer.twitter.com](https://developer.twitter.com)
2. Create app → generate API Key + Secret + Access Token + Secret + Bearer Token
3. Add all 5 values to `.env`

---

## Running the System

### Daily Operations

The system runs 24/7 via PM2. No manual intervention needed for normal operation.

```bash
pm2 status                    # Check all 10 processes
pm2 logs orchestrator         # Watch task processing
pm2 logs gmail-watcher        # Watch email detection
```

### Handling Approvals

When the AI creates a task requiring approval, a file appears in `Pending_Approval/`.

```
Pending_Approval/
├── APPROVAL_EMAIL_A3F8C2D1.md       ← Email to approve
├── APPROVAL_odoo_create_invoice.md  ← Invoice to approve
└── social_media/
    └── APPROVAL_linkedin_post.md    ← Post to approve
```

**To approve:** Move the file to `Approved/`
```bash
mv "Pending_Approval/APPROVAL_EMAIL_A3F8C2D1.md" "Approved/"
```

**To reject:** Move the file to `Rejected/`
```bash
mv "Pending_Approval/APPROVAL_EMAIL_A3F8C2D1.md" "Rejected/"
```

The `approval_handler.py` detects the move and executes (or archives) within 5 seconds.

### Manual Task Creation

```bash
# Create a task and run autonomously
python ralph_loop.py "Send invoice reminder to client@example.com"

# Create email task
python create_email.py --to "client@example.com" \
  --subject "Invoice #1234 — Payment Due" \
  --body "Please process within 48 hours."

# Run test end-to-end (auto-approves for demo)
python ralph_loop.py "Test email flow" --auto-approve
```

### CEO Briefing

Auto-generates every Sunday at 11 PM PKT. To run manually:

```bash
# Generate this week's briefing
python CEO_Briefings/ceo_briefing_generator.py

# Preview without saving
python CEO_Briefings/ceo_briefing_generator.py --dry-run

# Generate last week's
python CEO_Briefings/ceo_briefing_generator.py --week-offset 1
```

---

## System Architecture

```
Gmail / WhatsApp / LinkedIn / Files
            │
            ▼
     Needs_Action/  (task files)
            │
     orchestrator.py (task router)
      │        │        │        │
    Email    Odoo   Social   Multi-step
    MCP      MCP    MCPs    Ralph Loop
      │        │        │
      └────────┴────────┘
            │
     Pending_Approval/  ← You review here
            │
     Approved/ → executes
     Rejected/ → archives
            │
         Done/ + Logs/
            │
     CEO Briefing (Sunday)
```

Full architecture: see [PLATINUM_ARCHITECTURE.md](PLATINUM_ARCHITECTURE.md) | Legacy: [GOLD_TIER_ARCHITECTURE.md](GOLD_TIER_ARCHITECTURE.md)

### Platinum Tier Components

```
D:/Digital_FTEs/Platinum/
├── cloud_orchestrator.py    ← Cloud Agent (draft-only, 24/7)
├── local_orchestrator.py    ← Local Agent (execute + approve)
├── domain_router.py         ← Domain routing + claim-by-move
├── vault_sync.py            ← Git-based vault sync
├── a2a_framework.py         ← Agent-to-Agent communication
├── platinum_demo.py         ← End-to-end demo script
├── orchestrator.py          ← Legacy orchestrator (backward compat)
├── Cloud/                   ← Cloud deployment configs
│   ├── Dockerfile
│   ├── docker-compose.yml
│   ├── ecosystem.cloud.config.js
│   ├── nginx.conf
│   ├── deploy.sh
│   └── backup.sh
├── skills/
│   ├── cloud_agent/SKILL.md
│   ├── local_agent/SKILL.md
│   ├── vault_sync/SKILL.md
│   ├── domain_router/SKILL.md
│   └── ... (14 more skills)
└── AI_Employee_Vault/       ← Domain-based folder structure
    ├── Needs_Action/<domain>/
    ├── Plans/<domain>/
    ├── Pending_Approval/<domain>/
    ├── Approved/<domain>/
    ├── In_Progress/cloud/ | local/
    ├── Updates/             ← Cloud writes here
    ├── Coordination/        ← A2A messages
    └── Dashboard.md         ← Single-writer: Local only
```

---

## Cloud Deployment

```bash
cd Cloud/
cp .env.cloud.template .env
# Edit .env with credentials
./deploy.sh
```

This deploys: Cloud Agent + Odoo 19 (HTTPS) + PostgreSQL + Nginx + daily backups.

---

## Vault Sync Setup

```bash
# Initialize git repo in vault
python vault_sync.py --init

# Start continuous sync (or let PM2 handle it)
python vault_sync.py --auto

# Check sync status
python vault_sync.py --status
```

---

## Troubleshooting

### PM2 Process Not Starting

```bash
pm2 logs <process-name> --lines 50  # Read the error
pm2 restart <process-name>
```

### Gmail Not Detecting Emails

```bash
# 1. Check watcher is running
pm2 status gmail-watcher

# 2. Check for auth errors
ls AI_Employee_Vault/Alerts/

# 3. Re-authenticate if AUTH error
cd mcp-servers/email-mcp
node gmail_auth.js
```

### Odoo Connection Failed

```bash
# 1. Check Odoo is running in WSL
wsl -- ps aux | grep odoo

# 2. Start Odoo if not running
wsl -- bash ~/odoo19/start_odoo.sh

# 3. Test connection
python Odoo_Integration/test_odoo_connection.py
```

### Task Stuck in In_Progress/

```bash
# Check what the orchestrator is doing
pm2 logs orchestrator --lines 30

# Check for errors
cat AI_Employee_Vault/Logs/errors.json | python -m json.tool | tail -20

# If stuck indefinitely, manually move to Needs_Action to reprocess
mv "AI_Employee_Vault/In_Progress/stuck_task.md" "AI_Employee_Vault/Needs_Action/"
```

### High Memory Usage

```bash
# Check PM2 memory
pm2 status

# Restart high-memory process
pm2 restart whatsapp-watcher  # Most memory-intensive (Playwright)

# Force log rotation
python log_rotation.py
```

### Success Rate Below 95%

```bash
# 1. Find failing actions
python view_logs.py --action error --last 10

# 2. Check error categories
python -c "
import json
data = json.load(open('AI_Employee_Vault/Logs/errors.json'))
from collections import Counter
print(Counter(e['category'] for e in data[-20:]))
"

# 3. Run error handler self-test
python error_handler.py
```

---

## File Reference

### Key Configuration Files

| File | Purpose |
|------|---------|
| `.env` | All credentials and API keys |
| `ecosystem.config.js` | PM2 process manager config |
| `AI_Employee_Vault/Business_Goals.md` | KPI targets for CEO briefing |
| `AI_Employee_Vault/Company_Handbook.md` | Approval rules |
| `CEO_Briefings/briefing_schedule.json` | CEO briefing thresholds |

### Key Python Scripts

| Script | Purpose |
|--------|---------|
| `orchestrator.py` | Master task router |
| `ralph_loop.py` | Autonomous task runner (simple wrapper) |
| `ralph_wiggum_hook.py` | Full Ralph Wiggum loop engine |
| `error_handler.py` | Error classification + retry |
| `audit_logger.py` | Thread-safe audit trail |
| `health_check.py` | System health monitoring |
| `plan_builder.py` | Task planning engine |

### MCP Servers (Node.js)

| Server | Path | Port/Mode |
|--------|------|-----------|
| Email MCP | `mcp-servers/email-mcp/index.js` | stdio |
| Odoo MCP | `mcp-servers/odoo-mcp/index.js` | stdio |
| Facebook/IG MCP | `Social_Media/facebook_instagram_mcp/index.js` | stdio |
| Twitter MCP | `Social_Media/twitter_mcp/index.js` | stdio |

### Key Vault Folders

| Folder | Purpose |
|--------|---------|
| `Needs_Action/` | New tasks waiting to be processed |
| `Pending_Approval/` | Waiting for your approval |
| `Approved/` | Move approval file here to execute |
| `Rejected/` | Move here to reject |
| `Done/` | Completed tasks + plans |
| `Logs/` | Audit trail (JSON) |
| `Alerts/` | Open issues requiring attention |

---

## PM2 Cheat Sheet

```bash
pm2 start ecosystem.config.js   # Start everything
pm2 stop all                    # Stop everything
pm2 restart all                 # Restart everything
pm2 status                      # See all processes
pm2 logs                        # Stream all logs
pm2 logs orchestrator           # Specific process logs
pm2 monit                       # Real-time CPU/memory monitor
pm2 save                        # Save process list (survives reboot)
pm2 startup                     # Auto-start on Windows boot
```

---

## Support

- **Issues / bugs:** Open issue at your internal tracking system
- **Architecture questions:** See [GOLD_TIER_ARCHITECTURE.md](GOLD_TIER_ARCHITECTURE.md)
- **Lessons learned:** See [LESSONS_LEARNED.md](LESSONS_LEARNED.md)
- **Error recovery guide:** See [Error_Recovery/ERROR_RECOVERY_GUIDE.md](Error_Recovery/ERROR_RECOVERY_GUIDE.md)
- **Audit logging:** See [skills/audit_logging/SKILL.md](skills/audit_logging/SKILL.md)

---

*Platinum Tier AI Employee — Cloud + Local Executive Architecture*
*Built with Claude Code + PM2 + Docker + Odoo 19 + Git Vault Sync + MCP Servers*
*Syed Owais Shah — April 2026*
