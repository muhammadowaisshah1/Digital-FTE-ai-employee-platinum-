"""
ceo_briefing_generator.py
==========================
Generates a comprehensive weekly CEO briefing by aggregating data from:
  - AI_Employee_Vault/Done/         — completed tasks
  - AI_Employee_Vault/Logs/         — audit logs, approvals, health, ralph loops
  - AI_Employee_Vault/Analytics/    — daily summaries
  - AI_Employee_Vault/Business_Goals.md — targets & KPI thresholds
  - Odoo XML-RPC API                — financial data (invoices, expenses, P&L)

Output: CEO_Briefings/YYYY-MM-DD_Briefing.md

Usage:
    python CEO_Briefings/ceo_briefing_generator.py
    python CEO_Briefings/ceo_briefing_generator.py --week-offset 1   # last week
    python CEO_Briefings/ceo_briefing_generator.py --dry-run         # print only
"""

import os
import sys
import re
import json
import gzip
import argparse
import xmlrpc.client
from pathlib import Path
from datetime import datetime, timedelta, timezone
from collections import defaultdict

# Fix Windows console encoding
if sys.platform == "win32":
    sys.stdout = open(sys.stdout.fileno(), "w", encoding="utf-8", closefd=False, errors="replace")
    sys.stderr = open(sys.stderr.fileno(), "w", encoding="utf-8", closefd=False, errors="replace")

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
BASE_DIR    = Path(__file__).parent.parent
VAULT       = BASE_DIR / "AI_Employee_Vault"
OUTPUT_DIR  = BASE_DIR / "CEO_Briefings"
GOALS_FILE  = VAULT / "Business_Goals.md"
DONE_DIR    = VAULT / "Done"
LOGS_DIR    = VAULT / "Logs"
ANALYTICS   = VAULT / "Analytics"
ENV_FILE    = BASE_DIR / ".env"

def _load_env():
    env = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, _, v = line.partition("=")
                env[k.strip()] = v.strip().strip('"')
    return env

_ENV = _load_env()

ODOO_URL      = _ENV.get("ODOO_URL",      "http://localhost:8069")
ODOO_DB       = _ENV.get("ODOO_DB",       "ai_employee_accounting")
ODOO_USERNAME = _ENV.get("ODOO_USERNAME", "")
ODOO_PASSWORD = _ENV.get("ODOO_PASSWORD", "")

# ---------------------------------------------------------------------------
# Date range helpers
# ---------------------------------------------------------------------------
def get_week_range(week_offset=0):
    """Return (monday, sunday) for the target week (0=this week, 1=last week)."""
    today = datetime.now(timezone.utc).date()
    monday = today - timedelta(days=today.weekday()) - timedelta(weeks=week_offset)
    sunday = monday + timedelta(days=6)
    return monday, sunday

def ts_in_range(ts_str, date_from, date_to):
    """Check if an ISO timestamp string falls within [date_from, date_to]."""
    try:
        dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00")).date()
        return date_from <= dt <= date_to
    except Exception:
        return False

# ---------------------------------------------------------------------------
# 1. COMPLETED TASKS  (from /Done)
# ---------------------------------------------------------------------------
def collect_done_tasks(date_from, date_to):
    tasks = []
    if not DONE_DIR.exists():
        return tasks
    for f in DONE_DIR.glob("*.md"):
        try:
            stat = f.stat()
            mtime = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).date()
            if not (date_from <= mtime <= date_to):
                continue
            content = f.read_text(encoding="utf-8", errors="replace")
            task = {
                "file":     f.name,
                "modified": mtime.isoformat(),
                "type":     "unknown",
                "subject":  f.stem,
                "priority": "medium",
                "size_kb":  round(stat.st_size / 1024, 1),
            }
            # Parse YAML front matter
            fm = re.match(r"^---\s*\n(.*?)\n---", content, re.DOTALL)
            if fm:
                for line in fm.group(1).splitlines():
                    for key in ("type", "priority", "subject", "source"):
                        m = re.match(rf"^{key}:\s*(.+)", line)
                        if m:
                            task[key] = m.group(1).strip()
            tasks.append(task)
        except Exception:
            pass
    return tasks

# ---------------------------------------------------------------------------
# 2. AUDIT LOG STATS  (from Logs/YYYY-MM-DD.json or .jsonl)
# ---------------------------------------------------------------------------
def collect_audit_stats(date_from, date_to):
    stats = {
        "total_actions": 0,
        "successes":     0,
        "errors":        0,
        "action_counts": defaultdict(int),
        "component_counts": defaultdict(int),
        "slow_actions":  [],     # duration_ms > 5000
        "error_list":    [],
        "duration_total_ms": 0,
        "duration_count":    0,
    }

    def process_entry(entry):
        if not isinstance(entry, dict):
            return
        ts = entry.get("timestamp", "")
        if ts and not ts_in_range(ts, date_from, date_to):
            return
        stats["total_actions"] += 1
        result = entry.get("result", "")
        if result == "success":
            stats["successes"] += 1
        elif result == "error":
            stats["errors"] += 1
            stats["error_list"].append({
                "action": entry.get("action_type", "?"),
                "target": entry.get("target", "?"),
                "trace":  (entry.get("error_trace") or "")[:200],
            })
        action = entry.get("action_type", "unknown")
        stats["action_counts"][action] += 1
        actor = entry.get("actor", "unknown")
        stats["component_counts"][actor] += 1
        dur = entry.get("duration_ms")
        if dur and isinstance(dur, (int, float)):
            stats["duration_total_ms"] += dur
            stats["duration_count"] += 1
            if dur > 5000:
                stats["slow_actions"].append({
                    "action": action,
                    "target": entry.get("target", "?"),
                    "duration_ms": dur,
                })

    # Read .json and .jsonl audit files
    for log_file in LOGS_DIR.glob("*.json*"):
        if "health" in log_file.name or "approvals" in log_file.name or "ralph" in log_file.name:
            continue
        try:
            raw = log_file.read_bytes()
            if log_file.suffix == ".gz":
                raw = gzip.decompress(raw)
            text = raw.decode("utf-8", errors="replace")
            # Try JSON array first
            try:
                data = json.loads(text)
                if isinstance(data, list):
                    for e in data:
                        process_entry(e)
                elif isinstance(data, dict):
                    process_entry(data)
            except json.JSONDecodeError:
                # Try JSONL
                for line in text.splitlines():
                    line = line.strip()
                    if line:
                        try:
                            process_entry(json.loads(line))
                        except Exception:
                            pass
        except Exception:
            pass

    # Sort slow actions
    stats["slow_actions"].sort(key=lambda x: x["duration_ms"], reverse=True)
    stats["avg_duration_ms"] = (
        round(stats["duration_total_ms"] / stats["duration_count"])
        if stats["duration_count"] > 0 else 0
    )
    return stats

# ---------------------------------------------------------------------------
# 3. RALPH LOOP STATS  (from Logs/ralph_loops.json)
# ---------------------------------------------------------------------------
def collect_ralph_stats(date_from, date_to):
    stats = {"total_runs": 0, "successful": 0, "failed": 0, "avg_iterations": 0, "runs": []}
    ralph_file = LOGS_DIR / "ralph_loops.json"
    if not ralph_file.exists():
        return stats
    try:
        data = json.loads(ralph_file.read_text(encoding="utf-8"))
        runs = data if isinstance(data, list) else []
        week_runs = [r for r in runs if ts_in_range(r.get("timestamp", ""), date_from, date_to)]
        stats["total_runs"]   = len(week_runs)
        stats["successful"]   = sum(1 for r in week_runs if r.get("success"))
        stats["failed"]       = sum(1 for r in week_runs if not r.get("success"))
        if week_runs:
            stats["avg_iterations"] = round(
                sum(r.get("iterations", 0) for r in week_runs) / len(week_runs), 1
            )
        stats["runs"] = [
            {
                "task": r.get("task_stem", "?"),
                "success": r.get("success"),
                "iterations": r.get("iterations"),
                "final_state": r.get("final_state"),
                "duration_ms": r.get("duration_ms"),
            }
            for r in week_runs
        ]
    except Exception:
        pass
    return stats

# ---------------------------------------------------------------------------
# 4. APPROVAL STATS  (from Logs/approvals.json)
# ---------------------------------------------------------------------------
def collect_approval_stats(date_from, date_to):
    stats = {"total": 0, "approved": 0, "rejected": 0, "pending": 0, "avg_turnaround_hrs": None}
    ap_file = LOGS_DIR / "approvals.json"
    if not ap_file.exists():
        return stats
    try:
        data = json.loads(ap_file.read_text(encoding="utf-8"))
        entries = data if isinstance(data, list) else []
        week = [e for e in entries if ts_in_range(e.get("timestamp", ""), date_from, date_to)]
        stats["total"] = len(week)
        for e in week:
            s = e.get("status", "pending")
            if s == "approved":
                stats["approved"] += 1
            elif s == "rejected":
                stats["rejected"] += 1
            else:
                stats["pending"] += 1
    except Exception:
        pass
    return stats

# ---------------------------------------------------------------------------
# 5. HEALTH STATS  (from Logs/health.json)
# ---------------------------------------------------------------------------
def collect_health_stats():
    hf = LOGS_DIR / "health.json"
    if not hf.exists():
        return {}
    try:
        data = json.loads(hf.read_text(encoding="utf-8"))
        entries = data if isinstance(data, list) else [data]
        if not entries:
            return {}
        latest = entries[-1]
        watchers = latest.get("watchers", {})
        resources = latest.get("resources", {})
        return {
            "as_of":           latest.get("timestamp", "?"),
            "summary":         latest.get("summary", "unknown"),
            "watchers_up":     sum(1 for w in watchers.values() if w.get("status") == "running"),
            "watchers_total":  len(watchers),
            "disk_pct":        resources.get("disk_percent"),
            "disk_free_gb":    resources.get("disk_free_gb"),
            "memory_pct":      resources.get("memory_percent"),
            "cpu_pct":         resources.get("cpu_percent"),
            "services":        latest.get("services", {}),
        }
    except Exception:
        return {}

# ---------------------------------------------------------------------------
# 6. ODOO FINANCIAL DATA  (XML-RPC)
# ---------------------------------------------------------------------------
def collect_odoo_financials(date_from, date_to):
    data = {
        "available": False,
        "revenue": 0, "expenses": 0, "net_income": 0,
        "invoice_count": 0, "bill_count": 0,
        "overdue_invoices": 0, "cash_received": 0,
        "tax_collected": 0, "margin_pct": 0,
        "top_customers": [], "top_expenses": [],
    }
    if not ODOO_URL or not ODOO_USERNAME:
        return data
    try:
        common = xmlrpc.client.ServerProxy(f"{ODOO_URL}/xmlrpc/2/common", allow_none=True)
        uid = common.authenticate(ODOO_DB, ODOO_USERNAME, ODOO_PASSWORD, {})
        if not uid:
            return data
        models = xmlrpc.client.ServerProxy(f"{ODOO_URL}/xmlrpc/2/object", allow_none=True)

        def call(model, method, args, kwargs=None):
            return models.execute_kw(ODOO_DB, uid, ODOO_PASSWORD, model, method, args, kwargs or {})

        df = date_from.isoformat()
        dt = date_to.isoformat()
        domain_posted = [["state", "=", "posted"], ["date", ">=", df], ["date", "<=", dt]]

        # Revenue (customer invoices)
        invoices = call("account.move", "search_read",
            [[*domain_posted, ["move_type", "=", "out_invoice"]]],
            {"fields": ["amount_total", "amount_tax", "partner_id", "invoice_date_due", "payment_state"]})
        data["invoice_count"] = len(invoices)
        data["revenue"]       = round(sum(i["amount_total"] for i in invoices), 2)
        data["tax_collected"] = round(sum(i["amount_tax"]   for i in invoices), 2)
        data["overdue_invoices"] = sum(
            1 for i in invoices
            if i.get("payment_state") not in ("paid", "in_payment")
            and i.get("invoice_date_due")
            and i["invoice_date_due"] < date_to.isoformat()
        )

        # Top customers by revenue
        customer_rev = defaultdict(float)
        for i in invoices:
            name = i["partner_id"][1] if i.get("partner_id") else "Unknown"
            customer_rev[name] += i["amount_total"]
        data["top_customers"] = sorted(
            [{"name": k, "amount": round(v, 2)} for k, v in customer_rev.items()],
            key=lambda x: x["amount"], reverse=True
        )[:5]

        # Expenses (vendor bills)
        bills = call("account.move", "search_read",
            [[*domain_posted, ["move_type", "=", "in_invoice"]]],
            {"fields": ["amount_total", "partner_id"]})
        data["bill_count"] = len(bills)
        data["expenses"]   = round(sum(b["amount_total"] for b in bills), 2)

        # Top expense vendors
        vendor_exp = defaultdict(float)
        for b in bills:
            name = b["partner_id"][1] if b.get("partner_id") else "Unknown"
            vendor_exp[name] += b["amount_total"]
        data["top_expenses"] = sorted(
            [{"name": k, "amount": round(v, 2)} for k, v in vendor_exp.items()],
            key=lambda x: x["amount"], reverse=True
        )[:5]

        # Cash received (inbound payments)
        payments = call("account.payment", "search_read",
            [[["state", "=", "posted"], ["date", ">=", df], ["date", "<=", dt],
              ["payment_type", "=", "inbound"]]],
            {"fields": ["amount"]})
        data["cash_received"] = round(sum(p["amount"] for p in payments), 2)

        # Net income & margin
        data["net_income"]  = round(data["revenue"] - data["expenses"], 2)
        data["margin_pct"]  = round((data["net_income"] / data["revenue"] * 100), 1) if data["revenue"] > 0 else 0
        data["available"]   = True
    except Exception as e:
        data["error"] = str(e)
    return data

# ---------------------------------------------------------------------------
# 7. BUSINESS GOALS  (parse from Business_Goals.md)
# ---------------------------------------------------------------------------
def load_business_goals():
    goals = {
        "revenue_target": 500000, "expense_limit": 200000,
        "margin_target": 40, "success_rate_target": 95,
        "weekly_tasks_target": 20, "overdue_alert": 2,
        "pending_approvals_alert": 5,
    }
    if not GOALS_FILE.exists():
        return goals
    text = GOALS_FILE.read_text(encoding="utf-8")
    patterns = {
        "revenue_target":          r"Monthly Revenue.*?PKR ([\d,]+)",
        "expense_limit":           r"Monthly Expenses.*?PKR ([\d,]+)",
        "margin_target":           r"Net Profit Margin.*?(\d+)%",
        "success_rate_target":     r"Task Success Rate.*?> (\d+)%",
        "weekly_tasks_target":     r"Tasks Completed / Week.*?> (\d+)",
        "overdue_alert":           r"overdue_invoices_gt: (\d+)",
        "pending_approvals_alert": r"pending_approvals_gt: (\d+)",
    }
    for key, pattern in patterns.items():
        m = re.search(pattern, text)
        if m:
            try:
                goals[key] = int(m.group(1).replace(",", ""))
            except ValueError:
                pass
    return goals

# ---------------------------------------------------------------------------
# 8. WEEKLY ANALYTICS SUMMARIES (from Analytics/)
# ---------------------------------------------------------------------------
def collect_weekly_analytics(date_from, date_to):
    summaries = []
    if not ANALYTICS.exists():
        return summaries
    for f in sorted(ANALYTICS.glob("daily_summary_*.md")):
        m = re.search(r"(\d{4}-\d{2}-\d{2})", f.name)
        if not m:
            continue
        try:
            d = datetime.strptime(m.group(1), "%Y-%m-%d").date()
            if date_from <= d <= date_to:
                summaries.append({"date": d.isoformat(), "file": f.name})
        except Exception:
            pass
    return summaries

# ---------------------------------------------------------------------------
# BOTTLENECK DETECTION
# ---------------------------------------------------------------------------
def detect_bottlenecks(audit_stats, ralph_stats, approval_stats, goals):
    issues = []

    # Slow actions
    for sa in audit_stats.get("slow_actions", [])[:5]:
        issues.append({
            "severity": "WARNING",
            "area":     "Performance",
            "issue":    f"Slow action: `{sa['action']}` on `{sa['target']}` took {sa['duration_ms']}ms",
        })

    # Error rate
    total = audit_stats.get("total_actions", 0)
    errors = audit_stats.get("errors", 0)
    if total > 0:
        error_rate = (errors / total) * 100
        if error_rate > 15:
            issues.append({"severity": "CRITICAL", "area": "Reliability",
                "issue": f"High error rate: {error_rate:.1f}% ({errors}/{total} actions)"})
        elif error_rate > 5:
            issues.append({"severity": "WARNING", "area": "Reliability",
                "issue": f"Elevated error rate: {error_rate:.1f}% ({errors}/{total} actions)"})

    # Success rate vs target
    successes = audit_stats.get("successes", 0)
    if total > 0:
        success_rate = (successes / total) * 100
        if success_rate < goals["success_rate_target"]:
            issues.append({"severity": "WARNING", "area": "AI Performance",
                "issue": f"Success rate {success_rate:.1f}% below target {goals['success_rate_target']}%"})

    # Ralph loop failures
    if ralph_stats.get("failed", 0) > 0:
        issues.append({"severity": "WARNING", "area": "Automation",
            "issue": f"{ralph_stats['failed']} Ralph loop(s) failed to reach /Done"})

    # Pending approvals
    if approval_stats.get("pending", 0) > goals["pending_approvals_alert"]:
        issues.append({"severity": "WARNING", "area": "Workflow",
            "issue": f"{approval_stats['pending']} items stuck in Pending_Approval (threshold: {goals['pending_approvals_alert']})"})

    return issues

# ---------------------------------------------------------------------------
# COST OPTIMIZATION OPPORTUNITIES
# ---------------------------------------------------------------------------
def identify_optimizations(financial, audit_stats, done_tasks):
    opps = []

    # Expense vs revenue ratio
    if financial.get("available") and financial["revenue"] > 0:
        exp_ratio = (financial["expenses"] / financial["revenue"]) * 100
        if exp_ratio > 60:
            opps.append(f"Expense ratio {exp_ratio:.0f}% of revenue — review top vendors for savings")

    # Overdue invoices (cash flow risk)
    if financial.get("overdue_invoices", 0) > 0:
        opps.append(f"{financial['overdue_invoices']} overdue invoice(s) — automate follow-up emails to improve cash flow")

    # High avg task duration
    avg_dur = audit_stats.get("avg_duration_ms", 0)
    if avg_dur > 10000:
        opps.append(f"Average task duration {avg_dur/1000:.1f}s — consider caching or parallelising slow actions")

    # Repeated error types
    error_actions = defaultdict(int)
    for e in audit_stats.get("error_list", []):
        error_actions[e["action"]] += 1
    for action, count in sorted(error_actions.items(), key=lambda x: -x[1]):
        if count >= 2:
            opps.append(f"`{action}` failed {count}x this week — add retry logic or circuit breaker")

    # Manual tasks could be automated
    manual_types = defaultdict(int)
    for t in done_tasks:
        manual_types[t.get("type", "unknown")] += 1
    for t_type, count in sorted(manual_types.items(), key=lambda x: -x[1])[:3]:
        if count >= 3:
            opps.append(f"{count}x `{t_type}` tasks completed — template or batch these to save time")

    if not opps:
        opps.append("No significant optimisation opportunities identified this week.")

    return opps

# ---------------------------------------------------------------------------
# MARKDOWN GENERATION
# ---------------------------------------------------------------------------
def generate_briefing(
    date_from, date_to, done_tasks, audit_stats, ralph_stats,
    approval_stats, health, financial, goals, analytics_summaries,
    bottlenecks, optimizations,
):
    today = datetime.now().strftime("%Y-%m-%d")
    week_label = f"{date_from.strftime('%b %d')} – {date_to.strftime('%b %d, %Y')}"

    # Success rate
    total = audit_stats.get("total_actions", 0)
    successes = audit_stats.get("successes", 0)
    success_rate = round((successes / total * 100), 1) if total > 0 else 0.0

    # Status emoji helpers
    def ok_warn(val, good, bad, higher_is_better=True):
        if higher_is_better:
            return "✅" if val >= good else ("⚠️" if val >= bad else "🔴")
        else:
            return "✅" if val <= good else ("⚠️" if val <= bad else "🔴")

    lines = []
    lines += [
        f"# Weekly CEO Briefing — {week_label}",
        f"**Generated:** {today} by AI Employee (Gold Tier)",
        f"**Prepared for:** Syed Owais Shah, CEO — Gold Tier AI",
        "",
        "---",
        "",
        "## Executive Summary",
        "",
    ]

    # One-line summary
    critical_count = sum(1 for b in bottlenecks if b["severity"] == "CRITICAL")
    warning_count  = sum(1 for b in bottlenecks if b["severity"] == "WARNING")
    lines += [
        f"This week the AI Employee completed **{len(done_tasks)} tasks** "
        f"with a **{success_rate}% success rate** across {total} logged actions. ",
    ]
    if financial.get("available"):
        lines.append(
            f"Financially: Revenue **PKR {financial['revenue']:,.0f}** vs "
            f"Expenses **PKR {financial['expenses']:,.0f}** "
            f"→ Net **PKR {financial['net_income']:,.0f}** ({financial['margin_pct']}% margin)."
        )
    if critical_count > 0:
        lines.append(f"\n> **{critical_count} CRITICAL issue(s) require immediate attention.**")
    elif warning_count > 0:
        lines.append(f"\n> {warning_count} warning(s) noted — see Bottlenecks section.")
    else:
        lines.append("\n> No critical issues. System operating normally.")

    # ---------------------------------------------------------------------------
    lines += ["", "---", "", "## Financial Overview", ""]

    if financial.get("available"):
        rev_icon  = ok_warn(financial["revenue"],  goals["revenue_target"],  goals["revenue_target"]*0.7)
        exp_icon  = ok_warn(financial["expenses"], goals["expense_limit"],   goals["expense_limit"]*1.4, higher_is_better=False)
        mar_icon  = ok_warn(financial["margin_pct"], goals["margin_target"], goals["margin_target"]*0.6)
        od_icon   = "✅" if financial["overdue_invoices"] == 0 else ("⚠️" if financial["overdue_invoices"] <= goals["overdue_alert"] else "🔴")

        lines += [
            f"| Metric | Actual | Target | Status |",
            f"|--------|--------|--------|--------|",
            f"| Revenue (PKR) | {financial['revenue']:,.0f} | {goals['revenue_target']:,.0f} | {rev_icon} |",
            f"| Expenses (PKR) | {financial['expenses']:,.0f} | ≤{goals['expense_limit']:,.0f} | {exp_icon} |",
            f"| Net Income (PKR) | {financial['net_income']:,.0f} | — | {'✅' if financial['net_income']>0 else '🔴'} |",
            f"| Profit Margin | {financial['margin_pct']}% | {goals['margin_target']}% | {mar_icon} |",
            f"| Cash Received | {financial['cash_received']:,.0f} | — | — |",
            f"| Tax Collected | {financial['tax_collected']:,.0f} | — | — |",
            f"| Invoices Issued | {financial['invoice_count']} | — | — |",
            f"| Bills Recorded | {financial['bill_count']} | — | — |",
            f"| Overdue Invoices | {financial['overdue_invoices']} | 0 | {od_icon} |",
            "",
        ]

        if financial["top_customers"]:
            lines += ["### Top Customers by Revenue", ""]
            for c in financial["top_customers"]:
                lines.append(f"- **{c['name']}** — PKR {c['amount']:,.0f}")
            lines.append("")

        if financial["top_expenses"]:
            lines += ["### Top Expense Vendors", ""]
            for v in financial["top_expenses"]:
                lines.append(f"- **{v['name']}** — PKR {v['amount']:,.0f}")
            lines.append("")
    else:
        reason = financial.get("error", "Odoo not connected or no data for period")
        lines += [
            f"> Financial data unavailable: {reason}",
            f"> Ensure Odoo is running at {ODOO_URL} and `~/odoo19/start_odoo.sh` has been run.",
            "",
        ]

    # ---------------------------------------------------------------------------
    lines += ["---", "", "## AI Employee Performance", ""]

    sr_icon  = ok_warn(success_rate, goals["success_rate_target"], 85)
    task_icon = ok_warn(len(done_tasks), goals["weekly_tasks_target"], goals["weekly_tasks_target"]//2)

    lines += [
        f"| Metric | Value | Target | Status |",
        f"|--------|-------|--------|--------|",
        f"| Tasks Completed | {len(done_tasks)} | {goals['weekly_tasks_target']}+ | {task_icon} |",
        f"| Total Actions Logged | {total} | — | — |",
        f"| Success Rate | {success_rate}% | {goals['success_rate_target']}% | {sr_icon} |",
        f"| Errors | {audit_stats.get('errors',0)} | 0 | {'✅' if audit_stats.get('errors',0)==0 else '⚠️'} |",
        f"| Avg Action Duration | {audit_stats.get('avg_duration_ms',0)}ms | <5000ms | {'✅' if audit_stats.get('avg_duration_ms',0)<5000 else '⚠️'} |",
        f"| Approvals Processed | {approval_stats.get('total',0)} | — | — |",
        f"| Approvals Approved | {approval_stats.get('approved',0)} | — | — |",
        f"| Approvals Pending | {approval_stats.get('pending',0)} | 0 | {'✅' if approval_stats.get('pending',0)==0 else '⚠️'} |",
        "",
    ]

    # Top actions
    top_actions = sorted(audit_stats.get("action_counts", {}).items(), key=lambda x: -x[1])[:8]
    if top_actions:
        lines += ["### Top Actions This Week", ""]
        for action, count in top_actions:
            lines.append(f"| `{action}` | {count} |")
        lines.append("")

    # Component activity
    top_components = sorted(audit_stats.get("component_counts", {}).items(), key=lambda x: -x[1])[:6]
    if top_components:
        lines += ["### Activity by Component", ""]
        for comp, count in top_components:
            lines.append(f"- **{comp}**: {count} actions")
        lines.append("")

    # ---------------------------------------------------------------------------
    lines += ["---", "", "## Tasks Completed This Week", ""]

    if done_tasks:
        lines.append(f"**{len(done_tasks)} task(s) moved to /Done:**")
        lines.append("")
        for t in sorted(done_tasks, key=lambda x: x["modified"], reverse=True):
            priority_icon = {"high": "🔴", "medium": "🟡", "low": "🟢"}.get(t.get("priority","medium"), "⚪")
            lines.append(f"- {priority_icon} `{t['type']}` — **{t['subject']}** *(completed {t['modified']})*")
        lines.append("")
    else:
        lines += ["> No tasks moved to /Done this week.", ""]

    # ---------------------------------------------------------------------------
    # Ralph Wiggum
    if ralph_stats["total_runs"] > 0:
        lines += ["### Ralph Wiggum Loop Summary", ""]
        lines += [
            f"| Runs | Successful | Failed | Avg Iterations |",
            f"|------|-----------|--------|----------------|",
            f"| {ralph_stats['total_runs']} | {ralph_stats['successful']} | {ralph_stats['failed']} | {ralph_stats['avg_iterations']} |",
            "",
        ]
        for r in ralph_stats["runs"]:
            icon = "✅" if r["success"] else "❌"
            lines.append(
                f"- {icon} `{r['task']}` — {r['iterations']} iter, "
                f"state=`{r['final_state']}`, "
                f"duration={round((r.get('duration_ms') or 0)/1000, 1)}s"
            )
        lines.append("")

    # ---------------------------------------------------------------------------
    lines += ["---", "", "## System Health", ""]

    if health:
        status_icon = "✅" if health.get("summary") == "all_ok" else "⚠️"
        lines += [
            f"**Status:** {status_icon} `{health.get('summary','unknown')}` (as of {health.get('as_of','?')})",
            "",
            f"| Resource | Value |",
            f"|----------|-------|",
            f"| Watchers Running | {health.get('watchers_up','?')}/{health.get('watchers_total','?')} |",
            f"| Disk Usage | {health.get('disk_pct','?')}% ({health.get('disk_free_gb','?')} GB free) |",
            f"| Memory Usage | {health.get('memory_pct','?')}% |",
            f"| CPU Usage | {health.get('cpu_pct','?')}% |",
            "",
        ]
        services = health.get("services", {})
        if services:
            lines += ["**External Services:**", ""]
            for svc, info in services.items():
                svc_icon = "✅" if info.get("status") == "up" else "❌"
                lines.append(f"- {svc_icon} **{svc}**: {info.get('status','?')}")
            lines.append("")
    else:
        lines += ["> Health data unavailable.", ""]

    # ---------------------------------------------------------------------------
    lines += ["---", "", "## Bottlenecks & Issues", ""]

    if bottlenecks:
        for b in bottlenecks:
            icon = {"CRITICAL": "🔴", "WARNING": "⚠️", "INFO": "ℹ️"}.get(b["severity"], "•")
            lines.append(f"- {icon} **[{b['severity']}]** `{b['area']}` — {b['issue']}")
        lines.append("")
    else:
        lines += ["> No bottlenecks detected this week. System performing as expected.", ""]

    # Errors detail
    if audit_stats.get("error_list"):
        lines += ["### Error Details", ""]
        for e in audit_stats["error_list"][:5]:
            lines.append(f"- **{e['action']}** on `{e['target']}`")
            if e.get("trace"):
                lines.append(f"  ```\n  {e['trace'][:150]}\n  ```")
        lines.append("")

    # ---------------------------------------------------------------------------
    lines += ["---", "", "## Cost Optimization Opportunities", ""]
    for i, opp in enumerate(optimizations, 1):
        lines.append(f"{i}. {opp}")
    lines.append("")

    # ---------------------------------------------------------------------------
    lines += ["---", "", "## Next Week's Priorities", ""]
    lines += [
        "*(AI-suggested based on current state — modify as needed)*",
        "",
    ]

    priorities = []
    if financial.get("available") and financial["overdue_invoices"] > 0:
        priorities.append(f"**Finance:** Follow up on {financial['overdue_invoices']} overdue invoice(s) via automated email")
    if approval_stats.get("pending", 0) > 0:
        priorities.append(f"**Workflow:** Clear {approval_stats['pending']} pending approval(s) in /Pending_Approval")
    if success_rate < goals["success_rate_target"]:
        priorities.append(f"**Reliability:** Investigate and fix errors causing success rate below {goals['success_rate_target']}%")
    if not financial.get("available"):
        priorities.append("**Infrastructure:** Ensure Odoo is running and financial data flows into briefings")
    if len(done_tasks) < goals["weekly_tasks_target"]:
        priorities.append(f"**Productivity:** Increase task throughput — only {len(done_tasks)} completed vs target {goals['weekly_tasks_target']}")
    priorities.append("**Reporting:** Run next CEO briefing on Sunday 11 PM PKT")
    priorities.append("**Social Media:** Add Meta + Twitter API keys to enable social post automation")

    for p in priorities:
        lines.append(f"- {p}")
    lines.append("")

    # ---------------------------------------------------------------------------
    lines += ["---", "", "## Alerts & Action Items", ""]

    action_items = [b for b in bottlenecks if b["severity"] == "CRITICAL"]
    if financial.get("available"):
        if financial["revenue"] < goals["revenue_target"] * 0.7:
            action_items.append({"severity": "CRITICAL", "area": "Finance",
                "issue": f"Revenue PKR {financial['revenue']:,.0f} is below 70% of monthly target"})
        if financial["overdue_invoices"] > goals["overdue_alert"]:
            action_items.append({"severity": "WARNING", "area": "Cash Flow",
                "issue": f"{financial['overdue_invoices']} overdue invoice(s) — send follow-up today"})

    if action_items:
        lines.append("**Requires immediate attention:**")
        lines.append("")
        for a in action_items:
            icon = "🔴" if a["severity"] == "CRITICAL" else "⚠️"
            lines.append(f"- {icon} **{a['area']}**: {a['issue']}")
    else:
        lines.append("> No critical action items. Review warnings above if any.")
    lines.append("")

    # ---------------------------------------------------------------------------
    lines += [
        "---",
        "",
        f"*Briefing generated automatically by AI Employee on {today}.*",
        f"*Data sources: Vault /Done, Audit Logs, Odoo 19, Health Monitor.*",
        f"*Week: {date_from} → {date_to}*",
    ]

    return "\n".join(lines)

# ---------------------------------------------------------------------------
# MAIN
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Generate weekly CEO briefing")
    parser.add_argument("--week-offset", type=int, default=0,
        help="0=this week (default), 1=last week")
    parser.add_argument("--dry-run", action="store_true",
        help="Print briefing to stdout, don't save file")
    args = parser.parse_args()

    date_from, date_to = get_week_range(args.week_offset)
    print(f"[briefing] Generating briefing for {date_from} → {date_to}")

    print("[briefing] Collecting completed tasks...")
    done_tasks = collect_done_tasks(date_from, date_to)

    print("[briefing] Collecting audit log stats...")
    audit_stats = collect_audit_stats(date_from, date_to)

    print("[briefing] Collecting Ralph loop stats...")
    ralph_stats = collect_ralph_stats(date_from, date_to)

    print("[briefing] Collecting approval stats...")
    approval_stats = collect_approval_stats(date_from, date_to)

    print("[briefing] Collecting health stats...")
    health = collect_health_stats()

    print("[briefing] Connecting to Odoo for financials...")
    financial = collect_odoo_financials(date_from, date_to)
    if financial.get("available"):
        print(f"[briefing]   Revenue: PKR {financial['revenue']:,.0f} | Expenses: PKR {financial['expenses']:,.0f}")
    else:
        print(f"[briefing]   Odoo unavailable: {financial.get('error','not connected')}")

    print("[briefing] Loading business goals...")
    goals = load_business_goals()

    print("[briefing] Collecting analytics summaries...")
    analytics = collect_weekly_analytics(date_from, date_to)

    print("[briefing] Detecting bottlenecks...")
    bottlenecks = detect_bottlenecks(audit_stats, ralph_stats, approval_stats, goals)

    print("[briefing] Identifying optimizations...")
    optimizations = identify_optimizations(financial, audit_stats, done_tasks)

    print("[briefing] Generating briefing markdown...")
    briefing_md = generate_briefing(
        date_from, date_to, done_tasks, audit_stats, ralph_stats,
        approval_stats, health, financial, goals, analytics,
        bottlenecks, optimizations,
    )

    if args.dry_run:
        print("\n" + "="*70)
        print(briefing_md)
        print("="*70)
        return

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_file = OUTPUT_DIR / f"{date_from.isoformat()}_Briefing.md"
    out_file.write_text(briefing_md, encoding="utf-8")
    print(f"[briefing] Saved: {out_file}")
    print(f"[briefing] Done. {len(done_tasks)} tasks | {audit_stats['total_actions']} actions | {len(bottlenecks)} issues found.")


if __name__ == "__main__":
    main()
