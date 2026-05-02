# Company Handbook — Rules of Engagement

> This document defines **exactly** how the AI Employee operates.
> No action is taken outside these rules.

**Owner:** Syed Owais Shah
**Last Reviewed:** 2026-03-05 (Gold Tier update)

---

## 1. Email Monitoring Rules

| Rule | Detail |
|------|--------|
| Check frequency | Every 120 seconds |
| Scope | All unread emails in Gmail inbox |
| Access level | **Read-only** — never sends, deletes, or modifies emails |
| Output | Creates `.md` file in `Needs_Action/` folder |

### Priority Keywords

Any email containing these keywords gets flagged with high priority:

| Keyword | Category |
|---------|----------|
| `urgent` / `URGENT` | Time-sensitive |
| `invoice` / `Invoice` | Financial |
| `payment` / `Payment` | Financial |
| `overdue` / `Overdue` | Financial |
| `action required` | Decision needed |
| `deadline` | Time-sensitive |
| `confidential` | Sensitive |

---

## 2. File Monitoring Rules

| Rule | Detail |
|------|--------|
| Watch folder | `AI_Employee_Vault/Inbox/` |
| Check frequency | Every 5 seconds |
| Output | Creates `.md` action file in `Needs_Action/` |
| Supported files | Any file type (PDF, DOCX, TXT, images, etc.) |

---

## 3. Approval Thresholds

> This section is the **authoritative reference** for `orchestrator.py`,
> `approval_handler.py`, and `plan_builder.py`.
> When in doubt, **require approval** — it is always safer to ask.

### 3A. Email Actions

| Condition | Decision | Reason |
|-----------|----------|--------|
| Email to a **known contact** (already in sent history or contacts) | **AUTO-APPROVE** | Low risk, routine communication |
| Email to a **new / unknown contact** | **REQUIRE APPROVAL** | Risk of sending to wrong person |
| Email **body > 500 words** | **REQUIRE APPROVAL** | Long messages may need human review |
| Email with **financial content** (invoice, payment, amount) | **REQUIRE APPROVAL** | Financial risk |
| Email **CC or BCC** to anyone | **REQUIRE APPROVAL** | Unintended recipients |
| **Bulk email** (>3 recipients) | **REQUIRE APPROVAL** | Spam / reputation risk |

**Rule for code:** Check `to:` field against known contacts list.
If no known contacts list exists, treat all email recipients as unknown → require approval.

### 3B. LinkedIn Actions

| Condition | Decision | Reason |
|-----------|----------|--------|
| **Any LinkedIn post** (draft or live) | **ALWAYS REQUIRE APPROVAL** | Public-facing, brand risk |
| LinkedIn **connection request** | **REQUIRE APPROVAL** | Identity / network vetting |
| LinkedIn **message reply** | **REQUIRE APPROVAL** | Relationship management |

**Rule for code:** `action: linkedin_post` → always write to `Pending_Approval/`.
No exceptions.

### 3C. WhatsApp Actions

| Condition | Decision | Reason |
|-----------|----------|--------|
| Reply **under 100 words** to a **known contact** | **AUTO-APPROVE** | Short, routine reply |
| Reply **100 words or more** | **REQUIRE APPROVAL** | Longer messages need review |
| Reply to an **unknown number** | **REQUIRE APPROVAL** | Unknown party risk |
| Any message containing **financial content** | **REQUIRE APPROVAL** | Financial risk |
| Any message containing a **link** | **REQUIRE APPROVAL** | Phishing / reputation risk |

**Rule for code:** Count words in `message:` field.
If `len(message.split()) >= 100` → require approval.

### 3D. Financial Actions (Odoo Accounting)

> **Gold Tier addition.** The AI Employee now integrates with Odoo 19 Community Edition
> for accounting operations. All financial write operations require explicit approval.

| Condition | Decision | Reason |
|-----------|----------|--------|
| **Any payment or transfer** (any amount) | **ALWAYS REQUIRE APPROVAL** | Zero tolerance — no auto-payments |
| **Invoice creation** (`create_invoice`) | **ALWAYS REQUIRE APPROVAL** | Financial document, legal liability |
| **Expense logging** (`log_expense`) | **ALWAYS REQUIRE APPROVAL** | Financial risk |
| **Reading account balances** (`get_account_balance`) | **AUTO-APPROVE** | Read-only, no financial risk |
| **Financial summary** (`get_financial_summary`) | **AUTO-APPROVE** | Read-only reporting |
| **Transaction history** (`get_transactions`) | **AUTO-APPROVE** | Read-only reporting |
| **New payee** (never paid before) | **ALWAYS REQUIRE APPROVAL** | Unknown recipient |

**Rule for code:** Actions `create_invoice` and `log_expense` → always write `APPROVAL_odoo_*.md` to `Pending_Approval/`.
Read-only Odoo tools → auto-execute.

### 3E. Social Media Actions (Gold Tier)

> **Gold Tier addition.** All social media posting requires explicit human approval
> before publishing. There are no auto-post exceptions.

| Condition | Decision | Reason |
|-----------|----------|--------|
| **Any Facebook post** | **ALWAYS REQUIRE APPROVAL** | Public-facing, brand/legal risk |
| **Any Instagram post** | **ALWAYS REQUIRE APPROVAL** | Public-facing, brand/legal risk |
| **Any tweet / X post** | **ALWAYS REQUIRE APPROVAL** | Public-facing, viral risk |
| **Any LinkedIn post** | **ALWAYS REQUIRE APPROVAL** | Public-facing, brand risk |
| **Reading social analytics** | **AUTO-APPROVE** | Read-only data |

**Rule for code:** All `post_to_*` and `post_tweet` MCP tool calls → write to `Pending_Approval/social_media/`.
No social post tool should call the live API without an approved file in `Approved/` first.

**Approval file location:** `Pending_Approval/social_media/APPROVAL_<PLATFORM>_*.md`

### 3F. File & System Actions

| Condition | Decision | Reason |
|-----------|----------|--------|
| **File deletion** (any file) | **ALWAYS REQUIRE APPROVAL** | Irreversible |
| Moving files **outside the vault** | **REQUIRE APPROVAL** | Data leaving controlled zone |
| Modifying **credentials or tokens** | **REQUIRE APPROVAL** | Security-critical |
| Creating files **inside the vault** | **AUTO-APPROVE** | Safe, reversible |
| Updating `Dashboard.md` or `Logs/` | **AUTO-APPROVE** | Internal tracking only |

---

## 4. Actions That NEED Approval (Summary Checklist)

> The AI creates an approval file in `Pending_Approval/` and **waits**.
> Nothing happens until you move the file to `Approved/` or `Rejected/`.

- [ ] Any payment, transfer, or financial transaction
- [ ] Email to a new or unknown contact
- [ ] Email with financial content (invoice, payment, amount)
- [ ] Bulk email (more than 3 recipients)
- [ ] Any LinkedIn post, message, or connection request
- [ ] **Any Facebook or Instagram post** *(Gold Tier)*
- [ ] **Any tweet or X post** *(Gold Tier)*
- [ ] **Invoice creation in Odoo** *(Gold Tier)*
- [ ] **Expense logging in Odoo** *(Gold Tier)*
- [ ] WhatsApp message of 100 words or more
- [ ] WhatsApp message to an unknown number
- [ ] Any message containing a link
- [ ] Deleting or moving files outside the vault
- [ ] Changing account settings or credentials
- [ ] Sharing or forwarding sensitive documents

---

## 5. Auto-Approved Actions (No Approval Needed)

> These happen automatically — safe, reversible, internal only.

- [x] Reading emails (read-only Gmail access)
- [x] Drafting emails to known contacts (under 500 words, no financial content)
- [x] WhatsApp replies under 100 words to known contacts
- [x] Creating `.md` files inside the vault
- [x] Updating `Dashboard.md`
- [x] Writing log entries to `Logs/`
- [x] Tracking processed items in JSON logs
- [x] Detecting new files in `Inbox/`
- [x] Building plan files in `Plans/`
- [x] **Reading Odoo financial data** (balances, summaries, transactions) *(Gold Tier)*
- [x] **Reading social media analytics** (insights, mentions) *(Gold Tier)*
- [x] **Generating CEO weekly briefing** *(Gold Tier)*

---

## 6. Error Handling Procedures (Gold Tier)

> The AI Employee automatically handles most errors. This section explains what
> each error type means and what action you need to take, if any.

### Error Categories

| Category | What It Means | What AI Does | Your Action |
|----------|---------------|--------------|-------------|
| **TRANSIENT** | Network timeout, rate limit, 503 error | Auto-retries 4× with exponential backoff (1s→2s→4s→8s) | None required |
| **AUTH** | OAuth token expired, 401/403 error | Creates alert file + moves task to `Needs_Review/` | Re-run auth script; re-process task |
| **LOGIC** | Missing fields, invalid task format | Moves task to `Needs_Review/` | Fix task file + re-add to `Needs_Action/` |
| **DATA** | Corrupt/malformed file, JSON error | Quarantines file to `Quarantine/` | Inspect, fix, re-add to `Needs_Action/` |
| **SYSTEM** | Disk full, out of memory, process crash | Creates CRITICAL alert file | Check disk space; restart PM2 |

### Alert Files

When AUTH or SYSTEM errors occur, an alert file is created:
```
AI_Employee_Vault/Alerts/ALERT_<timestamp>_<component>_<category>.md
```

**When to action:** Check `Alerts/` daily. Fix the issue, then delete the file or change `status: open` to `status: resolved`.

### Gmail Auth Expires

1. Check `Alerts/` for `ALERT_*_gmail_watcher_auth.md`
2. Run: `node gmail_auth.js` (from `mcp-servers/email-mcp/`)
3. Move any tasks from `Needs_Review/` back to `Needs_Action/`

### Queue Drain After Outage

If Gmail, LinkedIn, or Odoo was down and then recovered:
```bash
python health_check.py --status   # Check what's queued
python graceful_degradation.py    # Drain queues automatically
```

---

## 7. Weekly CEO Briefing Schedule (Gold Tier)

| Rule | Detail |
|------|--------|
| When | Every Sunday at 11:00 PM PKT (18:00 UTC) |
| Who triggers it | PM2 cron — automatic |
| Output file | `CEO_Briefings/YYYY-MM-DD_Briefing.md` |
| Data sources | Audit logs, Odoo, health.json, Done/, ralph_loops.json |
| Alert threshold | Revenue < 70% of target, success rate < 95% |

**What to do with the briefing:**
1. Open the generated `.md` file every Monday morning
2. Review the **Alerts & Action Items** section first
3. Address any **CRITICAL** items the same day
4. Address **WARNING** items during the week
5. Adjust `Business_Goals.md` KPI targets as needed (quarterly)

---

## 8. Data Flow (Gold Tier)

```
INPUTS                    PROCESSING              OUTPUT
──────────                ──────────              ──────
Gmail inbox  ────┐
WhatsApp     ────┤
LinkedIn     ────┤──► Needs_Action/ ──► orchestrator.py
Inbox files  ────┘          │                 │
                            │           task router
                            │         /    |    |   \
                            │       email  odoo social multi
                            │         │    │     │    │
                            │         └────┴─────┴────┘
                            │                 │
                            │          Pending_Approval/
                            │                 │
                            │         Human review
                            │                 │
                            │         Approved/ ──► execute ──► Done/
                            │         Rejected/ ──► archive ──► Done/
                            │
                            └──► Logs/ ──► CEO Briefing (Sunday)
```

---

## 9. Security Rules

| Rule | Detail |
|------|--------|
| OAuth2 scopes | `gmail.readonly` + `gmail.compose` + `gmail.send` — minimal scopes |
| Credentials | Stored in `.env` locally, never committed to git |
| Token refresh | Automatic, no manual login after first time |
| Odoo access | Local XML-RPC only (localhost:8069) — never externally exposed |
| Social API keys | Stored in `.env` as empty strings until user adds them |
| Send gate | Every outbound action (email, post, invoice) requires HITL approval |
| Audit trail | Every action logged to `Logs/YYYY-MM-DD.json` with UUID, timestamp, result |

---

## 10. What This System Does (Gold Tier Capabilities)

| Capability | Status |
|------------|--------|
| Reads Gmail inbox every 2 minutes | ✅ Active |
| Creates task files for all new emails | ✅ Active |
| Routes tasks to right action (email/Odoo/social/general) | ✅ Active |
| Generates approval requests for all consequential actions | ✅ Active |
| Sends emails after human approval | ✅ Active |
| Creates Odoo invoices after human approval | ✅ Active (requires Odoo running) |
| Posts to LinkedIn after human approval | ✅ Active (requires LinkedIn session) |
| Posts to Facebook/Instagram after human approval | ✅ Ready (requires Meta API keys) |
| Posts to Twitter/X after human approval | ✅ Ready (requires Twitter API keys) |
| Runs multi-step tasks autonomously (Ralph Wiggum loop) | ✅ Active |
| Generates weekly CEO briefing | ✅ Active (Sundays 11 PM PKT) |
| Auto-retries failed network calls | ✅ Active |
| Queues actions when services are down | ✅ Active |
| Health monitoring every 5 minutes | ✅ Active |
| Audit log of all actions | ✅ Active |

---

> **Bottom line:** This AI Employee **watches, plans, and executes** — with human approval for every
> consequential action. You remain in full control. The AI handles the routine; you handle the decisions.
