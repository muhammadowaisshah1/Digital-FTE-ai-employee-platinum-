# Gold Tier AI Employee — System Architecture
**Owner:** Syed Owais Shah
**Version:** 1.0 (Gold Tier)
**Last Updated:** 2026-03-05

---

## System Architecture Overview

```
╔══════════════════════════════════════════════════════════════════════════╗
║                    GOLD TIER AI EMPLOYEE ARCHITECTURE                    ║
╚══════════════════════════════════════════════════════════════════════════╝

┌─────────────────────────────────────────────────────────────────────────┐
│  INPUT LAYER (Watchers — always running via PM2)                        │
│                                                                          │
│  ┌──────────────┐  ┌─────────────────┐  ┌───────────────────────────┐  │
│  │ Gmail Watcher│  │WhatsApp Watcher │  │   LinkedIn Watcher        │  │
│  │ (120s poll)  │  │ (Playwright)    │  │   (Playwright)            │  │
│  └──────┬───────┘  └────────┬────────┘  └────────────┬──────────────┘  │
│         │                   │                         │                  │
│         └───────────────────┴─────────────────────────┘                 │
│                             │                                            │
│                             ▼                                            │
│                    AI_Employee_Vault/Needs_Action/                       │
│                         (*.md task files)                                │
└─────────────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  REASONING LAYER (orchestrator.py — PDF Section 2B)                     │
│                                                                          │
│  READ → THINK → PLAN → APPROVE → EXECUTE → LOG                          │
│                                                                          │
│  ┌─────────────────────────────────────────────────────────────────┐    │
│  │                      TASK ROUTER                                 │    │
│  │                                                                  │    │
│  │  Is multi-step?  ──YES──► Ralph Wiggum Loop (max 10 iter)       │    │
│  │       │                   (ralph_wiggum_hook.py)                 │    │
│  │      NO                                                          │    │
│  │       │                                                          │    │
│  │       ▼                                                          │    │
│  │  Detect action type:                                             │    │
│  │    social_media?  ──► Social Media MCP  ──► Pending_Approval/   │    │
│  │    odoo_finance?  ──► Odoo MCP          ──► Pending_Approval/*  │    │
│  │    email?         ──► Email MCP         ──► Send / Draft        │    │
│  │    other?         ──► plan_builder      ──► Pending_Approval/   │    │
│  └─────────────────────────────────────────────────────────────────┘    │
│                                                                          │
│  * Read-only Odoo calls auto-execute; write operations need approval     │
└─────────────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  HUMAN-IN-THE-LOOP LAYER (HITL — always enforced)                       │
│                                                                          │
│   Pending_Approval/ ──► Human reviews ──► Approved/  or  Rejected/      │
│                                               │                          │
│                                               ▼                          │
│                              approval_handler.py executes action         │
└─────────────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  EXECUTION LAYER (MCP Servers + External APIs)                          │
│                                                                          │
│  ┌───────────────┐  ┌───────────────┐  ┌───────────────┐  ┌─────────┐  │
│  │  Email MCP    │  │   Odoo MCP    │  │ Facebook/IG   │  │Twitter  │  │
│  │  (Node.js)    │  │  (Node.js)    │  │   MCP (Node)  │  │  MCP    │  │
│  │  Gmail API    │  │ XML-RPC :8069 │  │ Meta Graph v19│  │ API v2  │  │
│  └───────┬───────┘  └───────┬───────┘  └───────┬───────┘  └────┬────┘  │
│          │                  │                   │               │       │
│          └──────────────────┴───────────────────┴───────────────┘       │
│                                     │                                    │
│                                     ▼                                    │
│                              AI_Employee_Vault/Done/                     │
└─────────────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  INTELLIGENCE LAYER (Autonomous + Reporting)                            │
│                                                                          │
│  ┌──────────────────────────┐    ┌───────────────────────────────────┐  │
│  │   Ralph Wiggum Loop      │    │      CEO Weekly Briefing          │  │
│  │  (Multi-step task runner) │   │   (ceo_briefing_generator.py)     │  │
│  │  Max 10 iterations        │   │   Runs Sunday 11 PM PKT           │  │
│  │  Auto-detects stuck state │   │   8 data sources → 1 report       │  │
│  └──────────────────────────┘    └───────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  INFRASTRUCTURE LAYER (Reliability + Observability)                     │
│                                                                          │
│  ┌──────────────┐  ┌──────────────┐  ┌────────────────┐  ┌──────────┐  │
│  │ Error Handler│  │ Health Check │  │  Audit Logger  │  │Log Rotat │  │
│  │5 categories  │  │  5 min loop  │  │JSON YYYY-MM-DD │  │midnight  │  │
│  │exp backoff   │  │PM2+disk+mem  │  │thread-safe     │  │gzip >7d  │  │
│  └──────────────┘  └──────────────┘  └────────────────┘  └──────────┘  │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## Component Descriptions

### Input Layer

| Component | File | Schedule | What It Does |
|-----------|------|----------|--------------|
| **Gmail Watcher** | `gmail_watcher.py` | Every 120s | Reads unread Gmail inbox, creates task `.md` files in `Needs_Action/` |
| **WhatsApp Watcher** | `whatsapp_watcher.py` | Continuous | Monitors WhatsApp Web via Playwright, creates action files |
| **LinkedIn Watcher** | `linkedin_watcher.py` | Continuous | Monitors LinkedIn notifications via Playwright |
| **File Watcher** | `file_watcher.py` | Every 5s | Monitors `Inbox/` folder for new files (PDF, DOCX, etc.) |

### Reasoning Layer

| Component | File | Purpose |
|-----------|------|---------|
| **Orchestrator** | `orchestrator.py` | Master process: detects task type, routes to Ralph or direct execution |
| **Plan Builder** | `plan_builder.py` | Generates `PLAN_*.md` and `APPROVAL_*.md` from task content |
| **Ralph Wiggum** | `ralph_wiggum_hook.py` | Autonomous loop for multi-step tasks (max 10 iterations) |
| **Approval Handler** | `approval_handler.py` | Watches `Approved/` folder, executes approved tasks |

### Execution Layer — MCP Servers

| MCP Server | Path | Tools |
|------------|------|-------|
| **Email MCP** | `mcp-servers/email-mcp/index.js` | `send_email`, `draft_email`, `search_emails` |
| **Odoo MCP** | `mcp-servers/odoo-mcp/index.js` | `get_account_balance`, `create_invoice`, `log_expense`, `get_transactions`, `get_financial_summary` |
| **Facebook/Instagram MCP** | `Social_Media/facebook_instagram_mcp/index.js` | `post_to_facebook`, `post_to_instagram`, `get_fb_insights`, `get_ig_insights` |
| **Twitter/X MCP** | `Social_Media/twitter_mcp/index.js` | `post_tweet`, `get_mentions`, `get_analytics` |

### Intelligence Layer

| Component | File | Schedule | Output |
|-----------|------|----------|--------|
| **CEO Briefing** | `CEO_Briefings/ceo_briefing_generator.py` | Sunday 11 PM PKT | `CEO_Briefings/YYYY-MM-DD_Briefing.md` |
| **Log Analytics** | `log_analytics.py` | Daily 00:05 | `AI_Employee_Vault/Analytics/daily_summary_*.md` |
| **Daily Summary** | `daily_summary.py` | On demand | Human-readable daily report |

### Infrastructure Layer

| Component | File | Purpose |
|-----------|------|---------|
| **Error Handler** | `error_handler.py` | 5 error categories, exponential backoff retry, quarantine |
| **Graceful Degradation** | `graceful_degradation.py` | Queue system when services are down |
| **Health Check** | `health_check.py` | PM2 + disk + memory + CPU + external service checks |
| **Audit Logger** | `audit_logger.py` | Thread-safe JSON audit trail, security monitoring |
| **Log Rotation** | `log_rotation.py` | Compress logs >7 days, delete >90 days |
| **Alert Notifier** | `alert_notifier.py` | Desktop toast + alert `.md` files + email for critical issues |

---

## Data Flow Diagrams

### Email Processing Flow

```
Gmail → gmail_watcher.py → Needs_Action/task.md
                                    │
                              orchestrator.py
                                    │
                            plan_builder.py creates
                             PLAN_task.md + APPROVAL_EMAIL.md
                                    │
                           Human reviews APPROVAL file
                                    │
                    ┌──────────────┴──────────────┐
                   YES                            NO
                    │                              │
             moves to /Approved           moves to /Rejected
                    │                              │
          approval_handler.py            task archived to Done/
                    │
            _call_email_mcp()
            Gmail API sends email
                    │
                Done/ (archived)
                    │
              audit_logger.py (JSON)
```

### Social Media Post Flow

```
LinkedIn Draft request → Needs_Action/post_task.md
                                  │
                          orchestrator.py detects
                          action: linkedin_post
                                  │
                    execute_social_media_from_plan()
                                  │
                    APPROVAL_linkedin_post_*.md created
                         in Pending_Approval/social_media/
                                  │
                          Human reviews content
                                  │
                    ┌────────────┴────────────┐
                   YES                        NO
                    │                          │
          Social MCP executes post      Archived to Rejected/
          (LinkedIn/Facebook/Twitter)
                    │
               audit_logger.py
```

### Odoo Financial Flow

```
Invoice request → Needs_Action/invoice_task.md
                           │
                   orchestrator.py detects
                   action: create_invoice
                           │
                execute_odoo_from_plan()
                 detects: write operation
                           │
                APPROVAL_odoo_create_invoice_*.md
                  written to Pending_Approval/
                           │
                   Human reviews + approves
                           │
             Odoo MCP → XML-RPC → Odoo 19 :8069
             Invoice created in ai_employee_accounting
                           │
                    audit_logger.py
```

### Ralph Wiggum Multi-Step Flow

```
Complex task arrives → Needs_Action/
                             │
              orchestrator.py detects multi-step signals
              (ralph_loop: true OR 2+ numbered steps)
                             │
              run_ralph_loop(task_stem, max_iter=10)
                             │
              ┌──────────────────────────────────────┐
              │  ITERATION LOOP (max 10)              │
              │                                       │
              │  1. Locate task in vault              │
              │  2. Detect current state              │
              │  3. Take action based on state:       │
              │     needs_action → plan_builder       │
              │     in_progress → wait/re-plan        │
              │     pending_approval → wait for human │
              │     approved → execute directly       │
              │     done → SUCCESS                    │
              │  4. Wait 8s, loop                     │
              │                                       │
              └──────────────────────────────────────┘
                             │
                      ralph_loops.json (log)
```

---

## Vault Folder Structure

```
AI_Employee_Vault/
├── Needs_Action/          ← New tasks from watchers
├── In_Progress/           ← Tasks being processed
├── Plans/                 ← PLAN_*.md files (reasoning output)
├── Pending_Approval/      ← APPROVAL_*.md waiting for human
│   └── social_media/      ← Social media post approvals
├── Approved/              ← Human-approved → gets executed
├── Rejected/              ← Human-rejected → archived
├── Done/                  ← Completed tasks + plans
│   ├── Approvals/         ← Approved approval files
│   └── Rejected/          ← Rejected approval files
├── Logs/
│   ├── YYYY-MM-DD.json    ← Daily audit logs
│   ├── errors.json        ← Classified errors
│   ├── approvals.json     ← Approval history
│   ├── ralph_loops.json   ← Loop run history
│   ├── health.json        ← Health check snapshots
│   └── security_alerts.json
├── Analytics/             ← Daily summary .md files
├── Reports/               ← CEO briefing copies
├── Alerts/                ← Open alert files (AUTH/SYSTEM errors)
├── Quarantine/            ← Corrupted/malformed files
├── Needs_Review/          ← Logic error tasks for human review
├── Queue/
│   ├── emails/            ← Queued email sends (retry on restore)
│   ├── invoices/          ← Queued Odoo operations
│   └── posts/             ← Queued social media posts
├── To_Post/
│   └── linkedin_drafts.md ← Scheduled LinkedIn posts
├── Inbox/                 ← Drop files here for processing
├── Dashboard.md           ← Live system status
├── Business_Goals.md      ← KPI targets for CEO briefing
└── Company_Handbook.md    ← Rules of engagement
```

---

## PM2 Process Map

```
pm2 status:

┌────┬───────────────────┬──────┬───────────────────────────┬──────────────────┐
│ ID │ Name              │ Mode │ Schedule / Trigger         │ Restarts         │
├────┼───────────────────┼──────┼───────────────────────────┼──────────────────┤
│  1 │ orchestrator      │ fork │ Continuous (10s poll)      │ Auto-restart     │
│  2 │ gmail-watcher     │ fork │ Continuous (120s poll)     │ Auto-restart     │
│  3 │ whatsapp-watcher  │ fork │ Continuous (Playwright)    │ Auto-restart     │
│  4 │ linkedin-watcher  │ fork │ Continuous (Playwright)    │ Auto-restart     │
│  5 │ linkedin-poster   │ fork │ Cron: */2 * * * *          │ No auto-restart  │
│  6 │ approval-handler  │ fork │ Continuous (5s poll)       │ Auto-restart     │
│  7 │ health-check      │ fork │ Every 5 minutes            │ Auto-restart     │
│  8 │ log-rotation      │ fork │ Cron: 0 0 * * * (midnight) │ No auto-restart  │
│  9 │ log-analytics     │ fork │ Cron: 5 0 * * * (00:05)   │ No auto-restart  │
│ 10 │ ceo-briefing      │ fork │ Cron: 0 18 * * 0 (Sun UTC) │ No auto-restart  │
└────┴───────────────────┴──────┴───────────────────────────┴──────────────────┘
```

---

## Security Architecture

### HITL Enforcement (Human-in-the-Loop)

Every consequential action is gated by human approval:

| Action | Gate | Where |
|--------|------|--------|
| Email to unknown contact | APPROVAL required | `Pending_Approval/APPROVAL_EMAIL_*.md` |
| Email with financial content | APPROVAL required | Same |
| Any LinkedIn post | ALWAYS APPROVAL | `Pending_Approval/social_media/` |
| Any Facebook/Instagram post | ALWAYS APPROVAL | Same |
| Any tweet | ALWAYS APPROVAL | Same |
| Invoice creation | ALWAYS APPROVAL | `Pending_Approval/APPROVAL_odoo_*.md` |
| Any payment | ALWAYS APPROVAL | Same — zero exceptions |
| File deletion | ALWAYS APPROVAL | Separate approval flow |

### Credential Security

```
Credentials stored in:
  D:/Digital_FTEs/Silver Tier/.env  ← Never committed to git
  D:/Digital_FTEs/Silver Tier/credentials.json   ← Gmail OAuth
  D:/Digital_FTEs/Silver Tier/token.json         ← Gmail access token

OAuth scopes: gmail.readonly + gmail.compose + gmail.send (minimal)
Odoo: Local XML-RPC only (http://localhost:8069) — never exposed externally
Social APIs: Empty strings until user adds keys — graceful degradation
```

### Error Isolation

```
Error category → Recovery action → Location
─────────────────────────────────────────────
TRANSIENT      → Retry 4× backoff → In memory
AUTH           → Alert + hold    → Alerts/ + Needs_Review/
LOGIC          → Hold for review → Needs_Review/
DATA           → Quarantine      → Quarantine/ + ERROR sidecar
SYSTEM         → Alert + queue   → Alerts/ + Queue/
```

---

## External Service Dependencies

| Service | Protocol | Endpoint | Required For |
|---------|----------|----------|-------------|
| Gmail API | OAuth2 REST | `gmail.googleapis.com` | Email send/receive |
| Odoo 19 | XML-RPC | `localhost:8069` | Accounting, invoices |
| Meta Graph API | REST | `graph.facebook.com/v19.0` | Facebook/Instagram posts |
| Twitter API v2 | REST + OAuth1 | `api.twitter.com/2` | Tweet posting |
| LinkedIn API | REST | Via Playwright session | Post publishing |
| PM2 | Local process | `localhost` | Process management |

---

*Architecture documented 2026-03-05. Gold Tier AI Employee — Syed Owais Shah*
