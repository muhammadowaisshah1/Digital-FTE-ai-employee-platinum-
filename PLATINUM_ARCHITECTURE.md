# Platinum Tier Architecture — Always-On Cloud + Local Executive

## Overview

The Platinum tier transforms the Gold-tier local AI Employee into a **dual-agent system**: a Cloud Agent running 24/7 on a remote VM handles draft-only operations, while the Local Agent on the user's machine handles execution, approvals, and sensitive operations.

```
┌─────────────────────────────────────────────────────────┐
│                    CLOUD VM (24/7)                       │
│  ┌────────────────┐  ┌──────────────┐  ┌─────────────┐ │
│  │ Cloud Agent     │  │ Gmail Watcher│  │ LinkedIn    │ │
│  │ (draft-only)   │  │              │  │ Watcher     │ │
│  └───────┬────────┘  └──────┬───────┘  └──────┬──────┘ │
│          │                  │                  │        │
│  ┌───────▼──────────────────▼──────────────────▼──────┐ │
│  │           OBSIDIAN VAULT (Git-synced)              │ │
│  │  Needs_Action/<domain>/  Plans/<domain>/           │ │
│  │  Pending_Approval/<domain>/  Updates/              │ │
│  └───────────────────────┬───────────────────────────┘ │
│                          │                              │
│  ┌───────────────────────▼───────────────────────────┐ │
│  │  Odoo 19 (HTTPS) │ Nginx │ PostgreSQL │ Backups  │ │
│  └───────────────────────────────────────────────────┘ │
└──────────────────────────┬──────────────────────────────┘
                           │  Git Push/Pull (60s)
                           │
┌──────────────────────────▼──────────────────────────────┐
│                  LOCAL MACHINE                           │
│  ┌────────────────┐  ┌──────────────┐  ┌─────────────┐ │
│  │ Local Agent    │  │ WhatsApp     │  │ Approval    │ │
│  │ (execute)      │  │ Watcher      │  │ Handler     │ │
│  └───────┬────────┘  └──────┬───────┘  └──────┬──────┘ │
│          │                  │                  │        │
│  ┌───────▼──────────────────▼──────────────────▼──────┐ │
│  │           OBSIDIAN VAULT (Git-synced)              │ │
│  │  Approved/<domain>/  Done/  Dashboard.md           │ │
│  └───────────────────────────────────────────────────┘ │
│                                                         │
│  ┌───────────────────────────────────────────────────┐ │
│  │  MCP Servers: Email │ Odoo │ Social Media         │ │
│  └───────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────┘
```

## Work-Zone Specialization

| Domain | Cloud Agent | Local Agent |
|--------|------------|-------------|
| Email | Triage inbox, draft replies | Execute approved sends |
| Social Media | Draft posts, schedule content | Execute approved posts |
| WhatsApp | _(never touches)_ | Full ownership |
| Payments/Banking | _(never touches)_ | Full ownership |
| Files | _(never touches)_ | Full ownership |

## Key Components

### New Platinum Files
| File | Purpose |
|------|---------|
| `cloud_orchestrator.py` | Cloud Agent — draft-only orchestration |
| `local_orchestrator.py` | Local Agent — execution + approvals |
| `vault_sync.py` | Git-based vault sync between agents |
| `domain_router.py` | Domain routing + claim-by-move + Dashboard writer |
| `a2a_framework.py` | Agent-to-Agent communication (Phase 2) |
| `platinum_demo.py` | End-to-end demo script |

### Cloud Deployment
| File | Purpose |
|------|---------|
| `Cloud/Dockerfile` | Cloud agent container |
| `Cloud/docker-compose.yml` | Full cloud stack (agent + Odoo + Nginx + Postgres) |
| `Cloud/ecosystem.cloud.config.js` | PM2 config for cloud processes |
| `Cloud/nginx.conf` | HTTPS reverse proxy for Odoo |
| `Cloud/deploy.sh` | One-click cloud deployment |
| `Cloud/backup.sh` | Daily backup automation |

### Agent Skills (Platinum)
| Skill | Location |
|-------|----------|
| Cloud Agent | `skills/cloud_agent/SKILL.md` |
| Local Agent | `skills/local_agent/SKILL.md` |
| Vault Sync | `skills/vault_sync/SKILL.md` |
| Domain Router | `skills/domain_router/SKILL.md` |

## Vault Structure (Platinum)

```
AI_Employee_Vault/
├── Needs_Action/
│   ├── email/          ← Cloud watches
│   ├── social/         ← Cloud watches
│   ├── whatsapp/       ← Local watches
│   ├── payments/       ← Local watches
│   └── files/          ← Local watches
├── In_Progress/
│   ├── cloud/          ← Tasks claimed by Cloud
│   └── local/          ← Tasks claimed by Local
├── Plans/
│   ├── email/
│   ├── social/
│   ├── whatsapp/
│   └── payments/
├── Pending_Approval/
│   ├── email/
│   ├── social/
│   ├── whatsapp/
│   └── payments/
├── Approved/
│   ├── email/          ← Local executes
│   ├── social/         ← Local executes
│   └── payments/       ← Local executes
├── Rejected/
├── Done/
├── Updates/            ← Cloud writes here (NOT Dashboard.md)
│   └── cloud_heartbeat.json
├── Coordination/       ← A2A messages
│   ├── requests/
│   ├── responses/
│   └── acks/
├── Logs/
├── Dashboard.md        ← Single-writer: LOCAL ONLY
├── Company_Handbook.md
└── Business_Goals.md
```

## Delegation Rules

### Claim-by-Move
1. Task appears in `/Needs_Action/<domain>/`
2. First agent to move it to `/In_Progress/<agent>/` owns it
3. Other agent must ignore claimed tasks
4. Claim metadata stored as `.claim.json`

### Single-Writer Dashboard.md
- **Only Local Agent** writes to `Dashboard.md`
- Cloud Agent writes updates to `/Updates/` folder
- Local merges `/Updates/` into Dashboard.md each cycle
- Prevents race conditions and data loss

### Security Rule
- Vault sync includes ONLY markdown and state files
- Secrets NEVER sync: `.env`, `credentials.json`, `token.json`, WhatsApp sessions, banking creds
- Cloud never stores or uses WhatsApp sessions, banking credentials, or payment tokens

## Platinum Demo (Minimum Passing Gate)

```
1. Email arrives while Local is offline
2. Cloud Agent drafts reply + writes approval file
3. When Local returns, user approves (moves file)
4. Local Agent executes send via Email MCP
5. Logs action + moves task to /Done
```

Run the demo:
```bash
python platinum_demo.py --full
python platinum_demo.py --verify
```

## Deployment

### Local Setup
```bash
pm2 start ecosystem.config.js
pm2 save
pm2 startup
```

### Cloud Setup
```bash
cd Cloud/
cp .env.cloud.template .env
# Edit .env with your credentials
./deploy.sh
```

### Vault Sync Setup
```bash
# Initialize git repo in vault
python vault_sync.py --init --vault ./AI_Employee_Vault

# Start auto-sync (or let PM2 handle it)
python vault_sync.py --auto
```

## Process Management (PM2)

### Local Processes (ecosystem.config.js)
| Process | Script | Schedule |
|---------|--------|----------|
| local-agent | local_orchestrator.py | Always-on |
| orchestrator | orchestrator.py | Always-on (legacy) |
| whatsapp-watcher | whatsapp_watcher.py | Always-on |
| approval-handler | approval_handler.py | Always-on |
| vault-sync | vault_sync.py --auto | Always-on |
| health-check | health_check.py | Every 5 min |
| log-rotation | log_rotation.py | Daily midnight |
| log-analytics | log_analytics.py | Daily 00:05 |
| ceo-briefing | ceo_briefing_generator.py | Sunday 6 PM UTC |
| linkedin-poster | linkedin_poster.py | Every 2 hours |

### Cloud Processes (Cloud/ecosystem.cloud.config.js)
| Process | Script | Schedule |
|---------|--------|----------|
| cloud-agent | cloud_orchestrator.py | Always-on |
| gmail-watcher | gmail_watcher.py | Always-on |
| linkedin-watcher | linkedin_watcher.py | Always-on |
| vault-sync-cloud | vault_sync.py --auto | Always-on |
| health-check | health_check.py | Every 5 min |
| log-rotation | log_rotation.py | Daily midnight |

## A2A Communication (Phase 2 — Optional)

Agent-to-Agent communication via vault-based message passing:

```
/Coordination/
├── requests/    ← Agent sends task request
├── responses/   ← Target agent responds
└── acks/        ← Acknowledgment
```

Message format:
```json
{
  "id": "abc12345",
  "from_agent": "cloud",
  "to_agent": "local",
  "type": "task_request",
  "payload": {"domain": "email", "action": "send_email"},
  "timestamp": "2026-01-07T10:30:00Z",
  "ttl": 3600,
  "status": "pending"
}
```

## Lessons Learned (Platinum)

1. **Single-writer rule prevents data loss** — Multiple processes writing Dashboard.md caused silent overwrites in Gold tier
2. **Domain-based routing is essential** — Generic Needs_Action/ folder became a bottleneck with 2 agents
3. **Git sync every 60s is sufficient** — Faster sync increases merge conflicts without meaningful benefit
4. **Cloud should NEVER execute** — Draft-only mode prevents irreversible actions when user is offline
5. **Claim-by-move is simple and reliable** — File system atomicity (move) is the simplest distributed lock
