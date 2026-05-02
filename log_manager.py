"""
log_manager.py
--------------
Bronze Tier Skill: Log Manager

Purpose:
    Checks the size of 'system_logs.md'.
    If the file exceeds the size limit, it is archived by renaming it
    with a timestamp, and a fresh 'system_logs.md' is created.

When to run:
    Manually, or scheduled alongside the other skills.
"""

import os
from datetime import datetime

# ── Configuration ─────────────────────────────────────────────────────────────
BASE_DIR    = os.path.dirname(os.path.abspath(__file__))
LOG_FILE    = os.path.join(BASE_DIR, "system_logs.md")
LOGS_DIR    = os.path.join(BASE_DIR, "logs")   # Archived logs go here

# Maximum allowed log size in bytes (default: 50 KB)
MAX_SIZE_BYTES = 50 * 1024


# ── Helpers ───────────────────────────────────────────────────────────────────

def get_file_size(path: str) -> int:
    """Returns the file size in bytes, or 0 if the file does not exist."""
    if os.path.isfile(path):
        return os.path.getsize(path)
    return 0


def archive_log() -> None:
    """
    Renames the current system_logs.md to a timestamped archive file
    inside the 'logs' folder, then creates a new empty system_logs.md.
    """
    # Build archive filename: system_logs_YYYY-MM-DD_HHMMSS.md
    timestamp    = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    archive_name = f"system_logs_{timestamp}.md"
    archive_path = os.path.join(LOGS_DIR, archive_name)

    # Move current log to the archive folder
    os.rename(LOG_FILE, archive_path)
    print(f"[Log Manager] Archived → logs/{archive_name}")

    # Start a fresh log file
    with open(LOG_FILE, "w", encoding="utf-8") as f:
        f.write("# System Logs\n\n## Activity Logs\n")
    print("[Log Manager] New system_logs.md created.")


# ── Main Check ────────────────────────────────────────────────────────────────

def check_log() -> None:
    """
    Main function.
    Reads the current log file size and archives it if over the limit.
    """
    size = get_file_size(LOG_FILE)

    if size == 0:
        print("[Log Manager] system_logs.md not found or empty. Nothing to do.")
        return

    size_kb = size / 1024
    print(f"[Log Manager] system_logs.md is {size_kb:.1f} KB (limit: {MAX_SIZE_BYTES // 1024} KB)")

    if size >= MAX_SIZE_BYTES:
        print("[Log Manager] Size limit reached. Archiving log...")
        archive_log()
    else:
        print("[Log Manager] Log size is within limit. No action needed.")


# ── Entry Point ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    check_log()
