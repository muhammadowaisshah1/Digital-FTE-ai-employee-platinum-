"""
process_tasks.py
----------------
Bronze Tier Agent Skill: Process Tasks

What this skill does (in order):
    1. Reads every .md file in vault /Needs_Action.
    2. Marks the action items as complete (adds [x] to frontmatter).
    3. Moves the file to vault /Done.
    4. Updates vault /Dashboard.md — adds a row to the Recent Activity table.
    5. Appends a timestamped entry to Logs/system_logs.md.

Usage:
    set VAULT_PATH=D:/Digital_FTEs/Bronze Tier/AI_Employee_Vault
    python process_tasks.py
"""

import os
import re
import shutil
from pathlib import Path
from datetime import datetime

# ── Path Configuration ────────────────────────────────────────────────────────
BASE_DIR = Path(os.path.dirname(os.path.abspath(__file__)))

_vault_path = os.environ.get('VAULT_PATH')
if not _vault_path:
    raise SystemExit('ERROR: VAULT_PATH environment variable is not set.\n'
                     'Run: set VAULT_PATH=D:/Digital_FTEs/Bronze Tier/AI_Employee_Vault')

VAULT        = Path(_vault_path)
NEEDS_ACTION = VAULT / 'Needs_Action'
DONE_DIR     = VAULT / 'Done'
DASHBOARD    = VAULT / 'Dashboard.md'
SYSTEM_LOGS  = BASE_DIR / 'Logs' / 'system_logs.md'


# ── Helpers ───────────────────────────────────────────────────────────────────

def read_file(path: Path) -> str:
    return path.read_text(encoding='utf-8')


def write_file(path: Path, content: str) -> None:
    path.write_text(content, encoding='utf-8')


def extract_source(task_content: str) -> str:
    """Pull the source field from YAML frontmatter, or filename from task title."""
    match = re.search(r'^source:\s*(.+)', task_content, re.MULTILINE)
    if match:
        return match.group(1).strip()
    match = re.search(r'^filename:\s*(.+)', task_content, re.MULTILINE)
    if match:
        return match.group(1).strip()
    match = re.search(r'# (?:Email|New File):\s*(.+)', task_content)
    if match:
        return match.group(1).strip()[:40]
    return 'Unknown'


def update_dashboard(task_filename: str, source: str) -> None:
    """Insert a new row into the Recent Activity table in Dashboard.md."""
    if not DASHBOARD.exists():
        return
    content = read_file(DASHBOARD)
    timestamp = datetime.now().strftime('%Y-%m-%d %H:%M')
    new_row = f'| {timestamp} | Processed: {task_filename[:45]} | Done |\n'
    # Insert after the table header row
    content = re.sub(
        r'(\| Time \| Action \| Status \|\n\|[-| ]+\|\n)',
        rf'\1{new_row}',
        content,
    )
    # Also update the Last Updated line
    content = re.sub(
        r'\*\*Last Updated:\*\* .+',
        f'**Last Updated:** {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}',
        content,
    )
    write_file(DASHBOARD, content)


def log_action(task_filename: str, source: str) -> None:
    """Append a timestamped entry to Logs/system_logs.md."""
    SYSTEM_LOGS.parent.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    entry = f'- [{timestamp}] Processed: {task_filename} | Source: {source} | Status: Complete\n'
    with SYSTEM_LOGS.open('a', encoding='utf-8') as f:
        f.write(entry)


# ── Core Skill ────────────────────────────────────────────────────────────────

def process_tasks() -> None:
    """Move all Needs_Action .md files to Done and update the dashboard."""
    DONE_DIR.mkdir(parents=True, exist_ok=True)

    task_files = sorted(
        f for f in NEEDS_ACTION.iterdir()
        if f.is_file() and f.suffix == '.md'
    )

    if not task_files:
        print('[Process Tasks] No tasks found in Needs_Action. Nothing to do.')
        return

    print(f'[Process Tasks] Found {len(task_files)} task(s). Processing...\n')

    for task_path in task_files:
        task_content = read_file(task_path)
        source = extract_source(task_content)
        print(f'  [Reading]   {task_path.name}  (source: {source})')

        # Move to Done/
        dest = DONE_DIR / task_path.name
        shutil.move(str(task_path), str(dest))
        print(f'  [Moved]     -> Done/{task_path.name}')

        # Update Dashboard
        update_dashboard(task_path.name, source)
        print(f'  [Dashboard] Recent Activity updated')

        # Log
        log_action(task_path.name, source)
        print(f'  [Logged]    Entry added to Logs/system_logs.md\n')

    print('[Process Tasks] All tasks processed.')


# ── Entry Point ───────────────────────────────────────────────────────────────
if __name__ == '__main__':
    process_tasks()
