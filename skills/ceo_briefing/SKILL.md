# CEO Weekly Briefing Skill

**Automated every Sunday 11 PM PKT (6 PM UTC)**
**Output:** `CEO_Briefings/YYYY-MM-DD_Briefing.md`

---

## What It Does

Aggregates data from all AI Employee systems into a single executive briefing document covering:

1. Executive Summary (1-paragraph overview)
2. Financial Overview (from Odoo 19)
3. AI Employee Performance (success rate, task count, speed)
4. Tasks Completed This Week (from /Done)
5. Ralph Wiggum Loop Summary (autonomous task runs)
6. System Health (watchers, disk, memory, CPU)
7. Bottlenecks & Issues (auto-detected problems)
8. Cost Optimization Opportunities
9. Next Week's Priorities (AI-suggested)
10. Alerts & Action Items

---

## Data Sources

| Source | What It Provides |
|--------|-----------------|
| `AI_Employee_Vault/Done/` | Completed tasks (type, priority, date) |
| `AI_Employee_Vault/Logs/*.json` | Audit trail — actions, results, durations |
| `AI_Employee_Vault/Logs/health.json` | System health snapshot |
| `AI_Employee_Vault/Logs/approvals.json` | Approval workflow history |
| `AI_Employee_Vault/Logs/ralph_loops.json` | Autonomous loop run stats |
| `AI_Employee_Vault/Analytics/` | Daily analytics summaries |
| `AI_Employee_Vault/Business_Goals.md` | KPI targets & alert thresholds |
| Odoo 19 XML-RPC | Revenue, expenses, invoices, cash flow |

---

## Running Manually

```bash
# Generate this week's briefing
python CEO_Briefings/ceo_briefing_generator.py

# Preview only (don't save)
python CEO_Briefings/ceo_briefing_generator.py --dry-run

# Generate last week's briefing
python CEO_Briefings/ceo_briefing_generator.py --week-offset 1
```

---

## Briefing Format (Page 14-15 Gold Tier PDF)

```markdown
# Weekly CEO Briefing — Mar 3 – Mar 9, 2026
Generated: 2026-03-09 by AI Employee (Gold Tier)

## Executive Summary
[1-paragraph summary with key numbers]

## Financial Overview
| Revenue | Expenses | Net Income | Margin |
[vs targets with ✅ ⚠️ 🔴 status icons]

## AI Employee Performance
[Success rate, task count, error count vs targets]

## Tasks Completed
[List of all /Done tasks with type & priority]

## System Health
[Watcher status, disk, memory, CPU]

## Bottlenecks & Issues
[Auto-detected problems with severity levels]

## Cost Optimization Opportunities
[1-5 actionable suggestions]

## Next Week's Priorities
[AI-suggested action items]

## Alerts & Action Items
[Critical items requiring immediate attention]
```

---

## Metrics Tracked

### Financial KPIs
| Metric | Target | Alert |
|--------|--------|-------|
| Monthly Revenue | PKR 500,000 | < PKR 350,000 |
| Monthly Expenses | ≤ PKR 200,000 | > PKR 280,000 |
| Net Profit Margin | 40% | < 25% |
| Overdue Invoices | 0 | > 2 |

### AI Performance KPIs
| Metric | Target | Alert |
|--------|--------|-------|
| Task Success Rate | > 95% | < 85% |
| Tasks/Week | > 20 | < 10 |
| Avg Action Duration | < 5s | > 30s |
| Pending Approvals | 0 | > 5 |

### System Health KPIs
| Metric | Target | Alert |
|--------|--------|-------|
| Watchers Running | 5/5 | < 4/5 |
| Disk Usage | < 70% | > 90% |
| Memory Usage | < 70% | > 85% |
| Error Rate | < 5% | > 15% |

---

## Alert Thresholds

Defined in `CEO_Briefings/briefing_schedule.json` and `AI_Employee_Vault/Business_Goals.md`:

```json
{
  "error_rate_warning_pct":    5,
  "error_rate_critical_pct":   15,
  "success_rate_warning_pct":  90,
  "slow_action_ms":            5000,
  "pending_approvals_warn":    5,
  "overdue_invoices_warn":     2,
  "revenue_warn_pct":          70
}
```

**Alert levels:**
- 🔴 **CRITICAL** — Requires same-day action
- ⚠️ **WARNING** — Review this week
- ✅ **OK** — Within acceptable range

---

## Bottleneck Detection Logic

The generator automatically detects:

1. **Slow actions** — any action taking > 5000ms
2. **High error rate** — > 5% warning, > 15% critical
3. **Success rate below target** — vs `Business_Goals.md`
4. **Ralph loop failures** — loops that didn't reach /Done
5. **Approval queue backlog** — pending items > threshold
6. **Overdue invoices** — from Odoo, vs target
7. **Revenue below 70% of target** — cash flow risk

---

## PM2 Automation

Add to `ecosystem.config.js` (runs every Sunday 6 PM UTC = 11 PM PKT):

```javascript
{
  name:         "ceo-briefing",
  script:       "python",
  args:         "CEO_Briefings/ceo_briefing_generator.py",
  cron_restart: "0 18 * * 0",
  autorestart:  false,
  watch:        false,
  env: { VAULT_PATH: "./AI_Employee_Vault" }
}
```

---

## Files

| File | Purpose |
|------|---------|
| `CEO_Briefings/ceo_briefing_generator.py` | Main generator script |
| `CEO_Briefings/briefing_schedule.json` | Scheduler config & thresholds |
| `CEO_Briefings/YYYY-MM-DD_Briefing.md` | Generated briefings |
| `AI_Employee_Vault/Business_Goals.md` | KPI targets (edit to adjust thresholds) |
| `skills/ceo_briefing/SKILL.md` | This documentation |

---

## Customisation

**Change financial targets:** Edit `AI_Employee_Vault/Business_Goals.md`

**Change schedule:** Edit `cron` in `briefing_schedule.json` and `ecosystem.config.js`

**Add new data source:** Add a `collect_*()` function in `ceo_briefing_generator.py` and call it in `main()`
