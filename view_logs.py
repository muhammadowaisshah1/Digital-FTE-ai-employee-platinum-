"""
view_logs.py
============
CLI tool for viewing and querying Silver Tier audit logs.
Gold Tier PDF Section 6.3 — Log Viewer.

Usage:
  python view_logs.py                          # today's logs
  python view_logs.py --date 2026-02-22        # specific date
  python view_logs.py --action email_send      # filter by action type
  python view_logs.py --result error           # filter by result
  python view_logs.py --actor orchestrator     # filter by actor
  python view_logs.py --last 7                 # last N days
  python view_logs.py --tail 20                # last 20 entries
  python view_logs.py --export logs.csv        # export to CSV
  python view_logs.py --security               # show security alerts
  python view_logs.py --summary                # show stats summary
"""

import os
import csv
import sys
import json
import argparse
from pathlib import Path
from datetime import datetime, date, timedelta

BASE_DIR   = Path(os.getenv("BASE_DIR",   "D:/Digital_FTEs/Silver Tier"))
VAULT_PATH = Path(os.getenv("VAULT_PATH", "D:/Digital_FTEs/Silver Tier/AI_Employee_Vault"))
LOGS_DIR   = VAULT_PATH / "Logs"

# Fix Windows console encoding
if sys.platform == "win32":
    sys.stdout = open(sys.stdout.fileno(), "w", encoding="utf-8", closefd=False, errors="replace")


# ---------------------------------------------------------------------------
# Log reading
# ---------------------------------------------------------------------------
def _read_log_file(path: Path) -> list[dict]:
    if not path.exists():
        return []
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []


def load_entries(
    log_date: date = None,
    last_days: int = None,
    action_type: str = None,
    result: str = None,
    actor: str = None,
    tail: int = None,
) -> list[dict]:
    """Load and filter audit log entries."""
    entries = []

    if last_days:
        today = datetime.utcnow().date()
        for i in range(last_days):
            d = today - timedelta(days=i)
            entries.extend(_read_log_file(LOGS_DIR / f"{d.isoformat()}.json"))
    else:
        d = log_date or datetime.utcnow().date()
        entries = _read_log_file(LOGS_DIR / f"{d.isoformat()}.json")

    # Apply filters
    if action_type:
        entries = [e for e in entries if action_type.lower() in e.get("action_type", "").lower()]
    if result:
        entries = [e for e in entries if result.lower() in e.get("result", "").lower()]
    if actor:
        entries = [e for e in entries if actor.lower() in e.get("actor", "").lower()]

    # Sort by timestamp
    entries.sort(key=lambda e: e.get("timestamp", ""))

    if tail:
        entries = entries[-tail:]

    return entries


# ---------------------------------------------------------------------------
# Summary stats
# ---------------------------------------------------------------------------
def compute_summary(entries: list[dict]) -> dict:
    if not entries:
        return {}

    total     = len(entries)
    successes = sum(1 for e in entries if e.get("result") not in ("error", "failed"))
    errors    = total - successes
    rate      = round(successes / total * 100, 1)

    # Action type breakdown
    action_counts: dict[str, int] = {}
    for e in entries:
        at = e.get("action_type", "unknown")
        action_counts[at] = action_counts.get(at, 0) + 1

    top_actions = sorted(action_counts.items(), key=lambda x: -x[1])[:5]

    # Average duration
    durations = [e["duration_ms"] for e in entries if e.get("duration_ms") is not None]
    avg_ms = round(sum(durations) / len(durations)) if durations else None

    # By actor
    actor_counts: dict[str, int] = {}
    for e in entries:
        ac = e.get("actor", "unknown")
        actor_counts[ac] = actor_counts.get(ac, 0) + 1

    return {
        "total":         total,
        "success":       successes,
        "error":         errors,
        "success_rate":  rate,
        "top_actions":   top_actions,
        "avg_duration_ms": avg_ms,
        "by_actor":      sorted(actor_counts.items(), key=lambda x: -x[1]),
    }


# ---------------------------------------------------------------------------
# Rich table display
# ---------------------------------------------------------------------------
def print_table(entries: list[dict], show_traceback: bool = False) -> None:
    try:
        from rich.console import Console
        from rich.table import Table
        from rich import box
        from rich.text import Text

        console = Console()
        if not entries:
            console.print("[yellow]No log entries found.[/]")
            return

        table = Table(
            box=box.ROUNDED, show_header=True,
            header_style="bold cyan",
            title=f"Audit Log ({len(entries)} entries)",
        )
        table.add_column("Timestamp",   style="dim",    min_width=19, max_width=19)
        table.add_column("Action",      style="cyan",   min_width=18, max_width=22)
        table.add_column("Actor",       style="blue",   min_width=14, max_width=18)
        table.add_column("Target",      style="white",  min_width=20, max_width=30)
        table.add_column("Result",      min_width=10,   max_width=20)
        table.add_column("Duration",    min_width=8,    max_width=10)
        table.add_column("Approval",    style="dim",    min_width=10, max_width=12)

        RESULT_STYLE = {
            "success":           "green",
            "email_success":     "green",
            "dry_run_success":   "dim green",
            "queued_for_retry":  "yellow",
            "error":             "bold red",
            "failed":            "red",
            "queued":            "yellow",
        }

        for e in entries:
            ts        = e.get("timestamp", "")[:19].replace("T", " ")
            action    = e.get("action_type", "?")[:22]
            actor     = e.get("actor", "?")[:18]
            target    = e.get("target", "?")[:30]
            result    = e.get("result", "?")
            dur_ms    = e.get("duration_ms")
            dur_str   = f"{dur_ms}ms" if dur_ms is not None else "—"
            approval  = e.get("approval_status", "?")[:12]

            result_style = RESULT_STYLE.get(result, "white")
            table.add_row(
                ts, action, actor, target,
                Text(result[:20], style=result_style),
                dur_str, approval,
            )

        console.print(table)

        if show_traceback:
            for e in entries:
                if e.get("error_trace"):
                    console.print(f"\n[bold red]Error trace for {e['id'][:8]}:[/]")
                    console.print(f"[red]{e['error_trace'][:500]}[/]")

    except ImportError:
        # Plain fallback
        print(f"\n{'='*90}")
        print(f"{'Timestamp':<20} {'Action':<22} {'Actor':<18} {'Target':<28} {'Result':<20}")
        print(f"{'-'*90}")
        for e in entries:
            ts     = e.get("timestamp", "")[:19].replace("T", " ")
            action = e.get("action_type", "?")[:22]
            actor  = e.get("actor", "?")[:18]
            target = e.get("target", "?")[:28]
            result = e.get("result", "?")[:20]
            print(f"{ts:<20} {action:<22} {actor:<18} {target:<28} {result:<20}")
        print()


def print_summary_table(summary: dict) -> None:
    try:
        from rich.console import Console
        from rich.table import Table
        from rich import box

        console = Console()
        rate_color = "green" if summary["success_rate"] >= 95 else "yellow" if summary["success_rate"] >= 80 else "red"

        console.print(f"\n[bold]Overall:[/] {summary['total']} actions — "
                      f"[{rate_color}]{summary['success_rate']}% success[/] "
                      f"({summary['success']} ok, {summary['error']} errors)")

        # Top actions table
        if summary.get("top_actions"):
            at = Table(title="Top Actions", box=box.SIMPLE, header_style="bold magenta")
            at.add_column("Action",  style="cyan", min_width=25)
            at.add_column("Count",   justify="right", min_width=6)
            for action, count in summary["top_actions"]:
                at.add_row(action, str(count))
            console.print(at)

        if summary.get("avg_duration_ms"):
            console.print(f"  Avg duration: {summary['avg_duration_ms']}ms\n")

    except ImportError:
        print(f"\nTotal: {summary['total']}  |  Success rate: {summary['success_rate']}%")
        print(f"Errors: {summary['error']}  |  Successes: {summary['success']}")
        if summary.get("top_actions"):
            print("\nTop actions:")
            for action, count in summary["top_actions"]:
                print(f"  {action}: {count}")


# ---------------------------------------------------------------------------
# Security alerts display
# ---------------------------------------------------------------------------
def print_security_alerts() -> None:
    sec_log = LOGS_DIR / "security_alerts.json"
    if not sec_log.exists():
        print("No security alerts found.")
        return

    try:
        alerts = json.loads(sec_log.read_text(encoding="utf-8"))
    except Exception:
        print("Could not read security_alerts.json")
        return

    if not alerts:
        print("No security alerts.")
        return

    try:
        from rich.console import Console
        from rich.table import Table
        from rich import box

        console = Console()
        table = Table(
            title=f"Security Alerts ({len(alerts)} total)",
            box=box.ROUNDED, header_style="bold red"
        )
        table.add_column("Timestamp",  style="dim",  min_width=19)
        table.add_column("Actor",      style="cyan", min_width=16)
        table.add_column("Action",     style="cyan", min_width=18)
        table.add_column("Alert Types", min_width=25)

        for a in alerts[-50:]:  # Show last 50
            ts     = a.get("timestamp", "")[:19].replace("T", " ")
            actor  = a.get("actor", "?")
            action = a.get("action_type", "?")
            types  = ", ".join(x.get("type", "?") for x in a.get("alerts", []))
            table.add_row(ts, actor, action, types)

        console.print(table)
    except ImportError:
        print(f"\nSecurity alerts ({len(alerts)}):")
        for a in alerts[-20:]:
            print(f"  {a.get('timestamp','')[:19]}  {a.get('actor','?')}  {[x.get('type') for x in a.get('alerts',[])]}")


# ---------------------------------------------------------------------------
# CSV export
# ---------------------------------------------------------------------------
def export_csv(entries: list[dict], output_path: str) -> None:
    if not entries:
        print("No entries to export.")
        return

    fields = ["id", "timestamp", "action_type", "actor", "target",
              "approval_status", "approved_by", "result", "duration_ms", "dry_run"]

    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for e in entries:
            row = {k: e.get(k, "") for k in fields}
            # Flatten parameters
            if e.get("parameters"):
                row["parameters"] = json.dumps(e["parameters"])
            writer.writerow(row)

    print(f"Exported {len(entries)} entries to {output_path}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(
        description="Silver Tier — Audit Log Viewer",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--date",     help="Date to view (YYYY-MM-DD, default: today)")
    parser.add_argument("--last",     type=int, help="View last N days")
    parser.add_argument("--action",   help="Filter by action type")
    parser.add_argument("--result",   help="Filter by result (success/error/...)")
    parser.add_argument("--actor",    help="Filter by actor (orchestrator/watcher/...)")
    parser.add_argument("--tail",     type=int, help="Show last N entries")
    parser.add_argument("--export",   help="Export to CSV file path")
    parser.add_argument("--security", action="store_true", help="Show security alerts")
    parser.add_argument("--summary",  action="store_true", help="Show summary stats only")
    parser.add_argument("--traceback", action="store_true", help="Show error tracebacks")
    args = parser.parse_args()

    if args.security:
        print_security_alerts()
        return

    # Parse date
    log_date = None
    if args.date:
        try:
            log_date = date.fromisoformat(args.date)
        except ValueError:
            print(f"Invalid date format: {args.date} (expected YYYY-MM-DD)")
            sys.exit(1)

    entries = load_entries(
        log_date=log_date,
        last_days=args.last,
        action_type=args.action,
        result=args.result,
        actor=args.actor,
        tail=args.tail,
    )

    if args.export:
        export_csv(entries, args.export)
        return

    if args.summary:
        summary = compute_summary(entries)
        if summary:
            print_summary_table(summary)
        else:
            print("No entries found.")
        return

    print_table(entries, show_traceback=args.traceback)
    if entries:
        summary = compute_summary(entries)
        print_summary_table(summary)


if __name__ == "__main__":
    main()
