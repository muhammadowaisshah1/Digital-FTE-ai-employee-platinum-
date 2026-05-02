"""
log_rotation.py
===============
Daily log rotation and archival for Silver Tier AI Employee.
Gold Tier PDF Section 6.3 — Log Retention Policy.

Policy:
  - Logs older than 7 days  → compress with gzip and move to Logs/Archive/
  - Logs older than 90 days → delete permanently
  - Runs daily at midnight via PM2 cron

What it handles:
  - Daily audit JSON logs:    Logs/YYYY-MM-DD.json
  - Daily text logs:          Logs/YYYY-MM-DD.log
  - Approval handler logs:    Logs/approval_handler_*.log
  - Health check JSON:        Logs/health.json (keep last 500 entries, don't archive)
  - Errors JSON:              Logs/errors.json (keep last 1000 entries, don't archive)

Usage:
  python log_rotation.py            # run once (checks all log files)
  python log_rotation.py --dry-run  # preview what would happen
  python log_rotation.py --status   # show current disk usage and file counts
"""

import os
import sys
import json
import gzip
import shutil
import logging
import logging.handlers
import argparse
from pathlib import Path
from datetime import datetime, date, timedelta

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
BASE_DIR   = Path(os.getenv("BASE_DIR",   "D:/Digital_FTEs/Silver Tier"))
VAULT_PATH = Path(os.getenv("VAULT_PATH", "D:/Digital_FTEs/Silver Tier/AI_Employee_Vault"))
LOGS_DIR   = VAULT_PATH / "Logs"
ARCHIVE_DIR = LOGS_DIR / "Archive"

COMPRESS_AFTER_DAYS = 7    # gzip logs older than this many days
DELETE_AFTER_DAYS   = 90   # delete (even archives) older than this

LOGS_DIR.mkdir(parents=True, exist_ok=True)
ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)

# Rolling JSON logs — truncate instead of rotating (keep last N entries)
ROLLING_LOGS = {
    LOGS_DIR / "health.json":          500,
    LOGS_DIR / "errors.json":          1000,
    LOGS_DIR / "approvals.json":       5000,
    LOGS_DIR / "security_alerts.json": 500,
}

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
_stdout = (
    open(sys.stdout.fileno(), "w", encoding="utf-8", closefd=False, errors="replace")
    if sys.platform == "win32" else sys.stdout
)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | log_rotation | %(message)s",
    handlers=[
        logging.StreamHandler(_stdout),
        logging.handlers.RotatingFileHandler(
            LOGS_DIR / "log_rotation.log",
            maxBytes=500_000, backupCount=2, encoding="utf-8"
        ),
    ],
)
log = logging.getLogger("log_rotation")


# ---------------------------------------------------------------------------
# Date extraction from filename
# ---------------------------------------------------------------------------
def _extract_date(filename: str) -> date | None:
    """
    Try to extract a date from log filenames:
      2026-02-22.json              → 2026-02-22
      approval_handler_2026-02-22.log → 2026-02-22
    """
    import re
    m = re.search(r"(\d{4}-\d{2}-\d{2})", filename)
    if m:
        try:
            return date.fromisoformat(m.group(1))
        except ValueError:
            pass
    return None


# ---------------------------------------------------------------------------
# Gzip compression
# ---------------------------------------------------------------------------
def _gzip_file(src: Path, dest_dir: Path, dry_run: bool = False) -> Path | None:
    """Compress src to dest_dir/src.name.gz. Returns destination path."""
    dest = dest_dir / (src.name + ".gz")
    if dest.exists():
        log.debug(f"Already archived: {dest.name}")
        return dest
    if dry_run:
        log.info(f"[DRY RUN] Would compress: {src.name} → Archive/{dest.name}")
        return None
    try:
        with src.open("rb") as f_in, gzip.open(dest, "wb") as f_out:
            shutil.copyfileobj(f_in, f_out)
        src.unlink()
        log.info(f"Compressed: {src.name} → Archive/{dest.name}")
        return dest
    except Exception as e:
        log.error(f"Could not compress {src.name}: {e}")
        return None


# ---------------------------------------------------------------------------
# Rolling JSON truncation (health.json, errors.json, etc.)
# ---------------------------------------------------------------------------
def _truncate_rolling_log(path: Path, keep_last: int, dry_run: bool = False) -> dict:
    """Truncate a rolling JSON array log to the last N entries."""
    if not path.exists():
        return {"file": path.name, "action": "skip", "reason": "not found"}
    try:
        entries = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"file": path.name, "action": "skip", "reason": "parse error"}

    original = len(entries)
    if original <= keep_last:
        return {"file": path.name, "action": "skip", "reason": f"only {original} entries (under limit)"}

    if dry_run:
        log.info(f"[DRY RUN] Would truncate {path.name}: {original} → {keep_last} entries")
        return {"file": path.name, "action": "would_truncate", "from": original, "to": keep_last}

    path.write_text(
        json.dumps(entries[-keep_last:], indent=2, ensure_ascii=False),
        encoding="utf-8"
    )
    log.info(f"Truncated {path.name}: {original} → {keep_last} entries")
    return {"file": path.name, "action": "truncated", "from": original, "to": keep_last}


# ---------------------------------------------------------------------------
# Main rotation logic
# ---------------------------------------------------------------------------
def run_rotation(dry_run: bool = False) -> dict:
    """
    Scan Logs/ and apply retention policy.
    Returns summary dict.
    """
    today = datetime.utcnow().date()
    compress_before  = today - timedelta(days=COMPRESS_AFTER_DAYS)
    delete_before    = today - timedelta(days=DELETE_AFTER_DAYS)

    summary = {
        "timestamp":    datetime.utcnow().isoformat() + "Z",
        "compressed":   [],
        "deleted":      [],
        "truncated":    [],
        "skipped":      [],
        "errors":       [],
        "disk_usage":   {},
    }

    # --- Step 1: Truncate rolling logs ---
    for rolling_path, keep_last in ROLLING_LOGS.items():
        result = _truncate_rolling_log(rolling_path, keep_last, dry_run)
        if result.get("action") in ("truncated", "would_truncate"):
            summary["truncated"].append(result)

    # --- Step 2: Rotate date-stamped logs in Logs/ ---
    rotatable_patterns = ["*.json", "*.log"]
    for pattern in rotatable_patterns:
        for log_file in sorted(LOGS_DIR.glob(pattern)):
            # Skip rolling logs (handled above) and system logs
            if log_file in ROLLING_LOGS:
                continue
            if log_file.name in ("log_rotation.log", "health_check.log"):
                continue

            file_date = _extract_date(log_file.name)
            if not file_date:
                summary["skipped"].append(log_file.name)
                continue

            # Check if within today's date — don't touch today's or active logs
            if file_date >= today:
                continue

            age_days = (today - file_date).days

            if age_days >= DELETE_AFTER_DAYS:
                # Delete (even from archive)
                if dry_run:
                    log.info(f"[DRY RUN] Would delete (age {age_days}d): {log_file.name}")
                    summary["deleted"].append({"file": log_file.name, "age_days": age_days})
                else:
                    try:
                        log_file.unlink()
                        log.info(f"Deleted (age {age_days}d): {log_file.name}")
                        summary["deleted"].append({"file": log_file.name, "age_days": age_days})
                    except Exception as e:
                        log.error(f"Could not delete {log_file.name}: {e}")
                        summary["errors"].append(str(e))

            elif age_days >= COMPRESS_AFTER_DAYS:
                # Compress to Archive/
                dest = _gzip_file(log_file, ARCHIVE_DIR, dry_run)
                if dest or dry_run:
                    summary["compressed"].append({
                        "file": log_file.name,
                        "age_days": age_days,
                        "archived_as": dest.name if dest else f"{log_file.name}.gz",
                    })

    # --- Step 3: Delete old archives (>90 days) ---
    for archive_file in sorted(ARCHIVE_DIR.glob("*.gz")):
        file_date = _extract_date(archive_file.name)
        if not file_date:
            continue
        age_days = (today - file_date).days
        if age_days >= DELETE_AFTER_DAYS:
            if dry_run:
                log.info(f"[DRY RUN] Would delete archive (age {age_days}d): {archive_file.name}")
                summary["deleted"].append({"file": archive_file.name, "age_days": age_days, "was_archive": True})
            else:
                try:
                    archive_file.unlink()
                    log.info(f"Deleted archive (age {age_days}d): {archive_file.name}")
                    summary["deleted"].append({"file": archive_file.name, "age_days": age_days, "was_archive": True})
                except Exception as e:
                    log.error(f"Could not delete archive {archive_file.name}: {e}")
                    summary["errors"].append(str(e))

    # --- Step 4: Disk usage report ---
    summary["disk_usage"] = _get_disk_usage()

    # Print summary
    _print_summary(summary, dry_run)
    return summary


# ---------------------------------------------------------------------------
# Disk usage report
# ---------------------------------------------------------------------------
def _get_disk_usage() -> dict:
    """Return disk usage stats for the Logs directory."""
    result = {}
    try:
        import psutil
        disk = psutil.disk_usage(str(VAULT_PATH))
        result["disk_total_gb"]   = round(disk.total / (1024**3), 1)
        result["disk_free_gb"]    = round(disk.free  / (1024**3), 1)
        result["disk_used_pct"]   = disk.percent
    except Exception:
        pass

    # Log directory size
    total_bytes = sum(f.stat().st_size for f in LOGS_DIR.rglob("*") if f.is_file())
    result["logs_dir_mb"] = round(total_bytes / (1024**2), 2)

    # Archive size
    archive_bytes = sum(f.stat().st_size for f in ARCHIVE_DIR.rglob("*") if f.is_file())
    result["archive_dir_mb"] = round(archive_bytes / (1024**2), 2)

    # File counts
    result["log_files"]     = len(list(LOGS_DIR.glob("*.json"))) + len(list(LOGS_DIR.glob("*.log")))
    result["archive_files"] = len(list(ARCHIVE_DIR.glob("*.gz")))

    return result


# ---------------------------------------------------------------------------
# Pretty print
# ---------------------------------------------------------------------------
def _print_summary(summary: dict, dry_run: bool) -> None:
    prefix = "[DRY RUN] " if dry_run else ""
    print(f"\n{prefix}=== Log Rotation Summary ({summary['timestamp'][:10]}) ===")
    print(f"  Compressed: {len(summary['compressed'])} files")
    print(f"  Deleted:    {len(summary['deleted'])} files")
    print(f"  Truncated:  {len(summary['truncated'])} rolling logs")
    if summary.get("errors"):
        print(f"  Errors:     {len(summary['errors'])}")
        for e in summary["errors"]:
            print(f"    - {e}")
    du = summary.get("disk_usage", {})
    if du:
        print(f"\n  Disk:      {du.get('disk_used_pct','?')}% used ({du.get('disk_free_gb','?')} GB free)")
        print(f"  Logs dir:  {du.get('logs_dir_mb','?')} MB ({du.get('log_files','?')} files)")
        print(f"  Archive:   {du.get('archive_dir_mb','?')} MB ({du.get('archive_files','?')} files)")
    print()


def print_status() -> None:
    """Print current log file inventory without rotating."""
    today = datetime.utcnow().date()
    print(f"\n=== Log Files Status ({today}) ===\n")

    files = sorted(LOGS_DIR.iterdir(), key=lambda f: f.stat().st_mtime, reverse=True)
    print(f"  {'File':<45} {'Size':>8}  {'Age':>6}  Action")
    print(f"  {'-'*45} {'-'*8}  {'-'*6}  {'-'*15}")
    for f in files:
        if not f.is_file():
            continue
        size_kb = f.stat().st_size / 1024
        file_date = _extract_date(f.name)
        if file_date:
            age = (today - file_date).days
            age_str = f"{age}d"
            if age >= DELETE_AFTER_DAYS:
                action = "DELETE (>90d)"
            elif age >= COMPRESS_AFTER_DAYS:
                action = "COMPRESS (>7d)"
            else:
                action = "keep"
        else:
            age_str = "—"
            action = "rolling"
        print(f"  {f.name:<45} {size_kb:>7.1f}K  {age_str:>6}  {action}")

    archives = list(ARCHIVE_DIR.glob("*.gz"))
    if archives:
        print(f"\n  Archive ({len(archives)} files):")
        for f in sorted(archives):
            size_kb = f.stat().st_size / 1024
            print(f"    {f.name:<43} {size_kb:>7.1f}K")
    print()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Silver Tier Log Rotation")
    parser.add_argument("--dry-run", action="store_true", help="Preview without changes")
    parser.add_argument("--status",  action="store_true", help="Show log file inventory")
    args = parser.parse_args()

    if args.status:
        print_status()
    else:
        run_rotation(dry_run=args.dry_run)


if __name__ == "__main__":
    main()
