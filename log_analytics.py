"""
log_analytics.py
================
Daily analytics and summary generator for Silver Tier AI Employee.
Gold Tier PDF Section 6.3 — Log Analytics.

Generates:
  - /Vault/Analytics/daily_summary_YYYY-MM-DD.md
  - Security pattern analysis
  - Performance insights

Usage:
  python log_analytics.py                  # analyze today's logs
  python log_analytics.py --date 2026-02-22
  python log_analytics.py --last 7         # analyze last 7 days combined
  python log_analytics.py --print          # print to terminal only
"""

import os
import sys
import json
import argparse
from pathlib import Path
from datetime import datetime, date, timedelta
from collections import defaultdict

BASE_DIR   = Path(os.getenv("BASE_DIR",   "D:/Digital_FTEs/Silver Tier"))
VAULT_PATH = Path(os.getenv("VAULT_PATH", "D:/Digital_FTEs/Silver Tier/AI_Employee_Vault"))
LOGS_DIR   = VAULT_PATH / "Logs"
ANALYTICS_DIR = VAULT_PATH / "Analytics"

ANALYTICS_DIR.mkdir(parents=True, exist_ok=True)

# Fix Windows console encoding
if sys.platform == "win32":
    sys.stdout = open(sys.stdout.fileno(), "w", encoding="utf-8", closefd=False, errors="replace")


# ---------------------------------------------------------------------------
# Log reading
# ---------------------------------------------------------------------------
def _read_log(log_date: date) -> list[dict]:
    path = LOGS_DIR / f"{log_date.isoformat()}.json"
    if not path.exists():
        return []
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []


def load_entries(log_date: date = None, last_days: int = 1) -> list[dict]:
    today = log_date or datetime.utcnow().date()
    all_entries = []
    for i in range(last_days):
        d = today - timedelta(days=i)
        all_entries.extend(_read_log(d))
    return sorted(all_entries, key=lambda e: e.get("timestamp", ""))


# ---------------------------------------------------------------------------
# Analytics computation
# ---------------------------------------------------------------------------
def analyze(entries: list[dict], for_date: date = None) -> dict:
    """Compute comprehensive analytics from a list of audit entries."""
    if not entries:
        return {"total": 0}

    # Basic counts
    total = len(entries)
    results = defaultdict(int)
    for e in entries:
        results[e.get("result", "unknown")] += 1

    successes = sum(v for k, v in results.items() if k not in ("error", "failed"))
    errors    = results.get("error", 0) + results.get("failed", 0)
    success_rate = round(successes / total * 100, 1) if total > 0 else 100.0

    # By action type
    action_counts = defaultdict(int)
    action_durations = defaultdict(list)
    for e in entries:
        at = e.get("action_type", "unknown")
        action_counts[at] += 1
        if e.get("duration_ms") is not None:
            action_durations[at].append(e["duration_ms"])

    top_actions = sorted(action_counts.items(), key=lambda x: -x[1])[:10]

    # Performance (per action type)
    perf = {}
    for at, durations in action_durations.items():
        if durations:
            perf[at] = {
                "count": len(durations),
                "avg_ms": round(sum(durations) / len(durations)),
                "max_ms": max(durations),
                "min_ms": min(durations),
            }
    perf_top = sorted(perf.items(), key=lambda x: -x[1]["avg_ms"])[:5]

    # By actor
    actor_counts = defaultdict(int)
    actor_errors = defaultdict(int)
    for e in entries:
        ac = e.get("actor", "unknown")
        actor_counts[ac] += 1
        if e.get("result") in ("error", "failed"):
            actor_errors[ac] += 1

    # Error analysis
    error_entries = [e for e in entries if e.get("result") in ("error", "failed")]
    error_types = defaultdict(int)
    for e in error_entries:
        et = e.get("error_type", e.get("action_type", "unknown"))
        error_types[et] += 1

    # Timeline (by hour)
    hourly = defaultdict(int)
    for e in entries:
        ts = e.get("timestamp", "")
        if len(ts) >= 13:
            hour = ts[11:13]
            hourly[hour] += 1

    # Approval breakdown
    approval_counts = defaultdict(int)
    for e in entries:
        approval_counts[e.get("approval_status", "unknown")] += 1

    # Security checks
    security = _security_analysis(entries)

    return {
        "date":          (for_date or datetime.utcnow().date()).isoformat(),
        "total":         total,
        "success":       successes,
        "error":         errors,
        "success_rate":  success_rate,
        "results":       dict(results),
        "top_actions":   top_actions,
        "perf_top":      perf_top,
        "by_actor":      sorted(actor_counts.items(), key=lambda x: -x[1]),
        "actor_errors":  dict(actor_errors),
        "error_types":   dict(error_types),
        "hourly":        dict(sorted(hourly.items())),
        "approvals":     dict(approval_counts),
        "security":      security,
        "entries_sample": entries[-5:],  # last 5 for reference
    }


def _security_analysis(entries: list[dict]) -> dict:
    """Detect suspicious patterns for security audit."""
    flags = []

    # Failed auth rate
    auth_errors = [e for e in entries if "auth" in e.get("action_type","") and e.get("result") == "error"]
    if len(auth_errors) >= 3:
        flags.append(f"High auth failures: {len(auth_errors)} failed auth attempts")

    # Error spike (>20% error rate)
    total = len(entries)
    errors = sum(1 for e in entries if e.get("result") in ("error", "failed"))
    if total > 10 and errors / total > 0.20:
        flags.append(f"High error rate: {round(errors/total*100)}% of actions failed")

    # Unusual actors (anything not in expected list)
    expected_actors = {"orchestrator", "gmail_watcher", "whatsapp_watcher",
                       "linkedin_watcher", "linkedin_poster", "approval_handler",
                       "email_mcp", "health_check", "system", "human"}
    actors = {e.get("actor","") for e in entries}
    unusual = actors - expected_actors - {""}
    if unusual:
        flags.append(f"Unexpected actors: {', '.join(unusual)}")

    return {
        "flags": flags,
        "auth_errors": len(auth_errors),
        "clean": len(flags) == 0,
    }


# ---------------------------------------------------------------------------
# Markdown report generator
# ---------------------------------------------------------------------------
def generate_markdown(data: dict) -> str:
    """Generate a daily_summary_YYYY-MM-DD.md from analytics data."""
    d = data.get("date", datetime.utcnow().date().isoformat())
    generated = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")

    # Header
    md = f"""# Daily Analytics Summary — {d}
*Generated: {generated}*
*Source: AI Employee Silver Tier*

---

## Overview

| Metric | Value |
|--------|-------|
| Total Actions | {data['total']} |
| Successes | {data.get('success', 0)} |
| Errors | {data.get('error', 0)} |
| **Success Rate** | **{data.get('success_rate', 100)}%** |

"""

    # Results breakdown
    if data.get("results"):
        md += "## Result Breakdown\n\n"
        md += "| Result | Count |\n|--------|-------|\n"
        for result, count in sorted(data["results"].items(), key=lambda x: -x[1]):
            md += f"| {result} | {count} |\n"
        md += "\n"

    # Top actions
    if data.get("top_actions"):
        md += "## Top Actions\n\n"
        md += "| Action Type | Count |\n|-------------|-------|\n"
        for action, count in data["top_actions"]:
            md += f"| {action} | {count} |\n"
        md += "\n"

    # By actor
    if data.get("by_actor"):
        md += "## Activity by Component\n\n"
        md += "| Component | Actions | Errors |\n|-----------|---------|--------|\n"
        for actor, count in data["by_actor"]:
            err = data.get("actor_errors", {}).get(actor, 0)
            md += f"| {actor} | {count} | {err} |\n"
        md += "\n"

    # Performance
    if data.get("perf_top"):
        md += "## Performance (Slowest Actions)\n\n"
        md += "| Action | Avg (ms) | Max (ms) | Count |\n|--------|----------|----------|-------|\n"
        for action, p in data["perf_top"]:
            md += f"| {action} | {p['avg_ms']} | {p['max_ms']} | {p['count']} |\n"
        md += "\n"

    # Hourly distribution
    if data.get("hourly"):
        md += "## Hourly Activity\n\n```\n"
        max_count = max(data["hourly"].values()) if data["hourly"] else 1
        for hour in sorted(data["hourly"].keys()):
            count = data["hourly"][hour]
            bar_len = int(count / max_count * 30)
            bar = "#" * bar_len
            md += f"  {hour}:00  {bar:<30}  {count}\n"
        md += "```\n\n"

    # Approvals
    if data.get("approvals"):
        md += "## Approval Summary\n\n"
        md += "| Status | Count |\n|--------|-------|\n"
        for status, count in sorted(data["approvals"].items(), key=lambda x: -x[1]):
            md += f"| {status} | {count} |\n"
        md += "\n"

    # Security
    security = data.get("security", {})
    md += "## Security Audit\n\n"
    if security.get("clean"):
        md += "No security flags detected.\n\n"
    else:
        md += "**Flags detected:**\n\n"
        for flag in security.get("flags", []):
            md += f"- {flag}\n"
        md += "\n"

    # Footer
    md += "---\n*Auto-generated by Silver Tier AI Employee — log_analytics.py*\n"
    return md


# ---------------------------------------------------------------------------
# Save report
# ---------------------------------------------------------------------------
def save_report(data: dict) -> Path:
    """Save the analytics report to /Vault/Analytics/."""
    report_date = data.get("date", datetime.utcnow().date().isoformat())
    report_path = ANALYTICS_DIR / f"daily_summary_{report_date}.md"
    md = generate_markdown(data)
    report_path.write_text(md, encoding="utf-8")
    return report_path


# ---------------------------------------------------------------------------
# Terminal display
# ---------------------------------------------------------------------------
def print_analytics(data: dict) -> None:
    try:
        from rich.console import Console
        from rich.table import Table
        from rich import box
        from rich.panel import Panel

        console = Console()

        rate = data.get("success_rate", 100)
        rate_color = "green" if rate >= 95 else "yellow" if rate >= 80 else "red"

        console.print(Panel(
            f"[bold]{data['total']}[/] total actions  |  "
            f"[{rate_color}]{rate}% success[/]  |  "
            f"[red]{data.get('error', 0)} errors[/]  |  "
            f"[green]{data.get('success', 0)} successes[/]",
            title=f"[bold cyan]Daily Summary — {data.get('date')}[/]",
            border_style="cyan"
        ))

        # Top actions
        if data.get("top_actions"):
            at = Table(title="Top Actions", box=box.SIMPLE, header_style="bold magenta")
            at.add_column("Action Type", style="cyan", min_width=25)
            at.add_column("Count",  justify="right", min_width=6)
            for action, count in data["top_actions"][:7]:
                at.add_row(action, str(count))
            console.print(at)

        # Actors
        if data.get("by_actor"):
            act = Table(title="By Component", box=box.SIMPLE, header_style="bold magenta")
            act.add_column("Component", style="cyan", min_width=22)
            act.add_column("Actions",  justify="right", min_width=8)
            act.add_column("Errors",   justify="right", min_width=8)
            for actor, count in data["by_actor"]:
                err = data.get("actor_errors", {}).get(actor, 0)
                err_style = "red" if err > 0 else "green"
                from rich.text import Text
                act.add_row(actor, str(count), Text(str(err), style=err_style))
            console.print(act)

        # Security
        security = data.get("security", {})
        if not security.get("clean"):
            console.print("[bold red]Security flags:[/]")
            for flag in security.get("flags", []):
                console.print(f"  [red]- {flag}[/]")

    except ImportError:
        # Plain fallback
        print(f"\n=== Daily Summary — {data.get('date')} ===")
        print(f"Total: {data['total']}  |  Success: {data.get('success_rate')}%  |  Errors: {data.get('error', 0)}")
        if data.get("top_actions"):
            print("\nTop actions:")
            for action, count in data["top_actions"][:5]:
                print(f"  {action}: {count}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Silver Tier Log Analytics")
    parser.add_argument("--date",  help="Date to analyze (YYYY-MM-DD, default: today)")
    parser.add_argument("--last",  type=int, default=1, help="Analyze last N days combined")
    parser.add_argument("--print", action="store_true", dest="print_only",
                        help="Print to terminal only (don't save .md file)")
    args = parser.parse_args()

    log_date = None
    if args.date:
        try:
            log_date = date.fromisoformat(args.date)
        except ValueError:
            print(f"Invalid date: {args.date}")
            sys.exit(1)

    today = log_date or datetime.utcnow().date()
    entries = load_entries(log_date=today, last_days=args.last)

    if not entries:
        print(f"No audit log entries found for {today} (last {args.last} day(s)).")
        return

    data = analyze(entries, for_date=today)
    print_analytics(data)

    if not args.print_only:
        report_path = save_report(data)
        print(f"\n  Report saved: {report_path}")


if __name__ == "__main__":
    main()
