#!/usr/bin/env python3
"""
vault_sync.py - Git-based Obsidian Vault Sync for Platinum-tier Digital FTE
===========================================================================
Synchronizes the AI_Employee_Vault between Cloud and Local agents using Git.

Usage:
    python vault_sync.py --init      # Initialize git repo + remote
    python vault_sync.py --push      # Commit and push changes
    python vault_sync.py --pull      # Pull remote changes
    python vault_sync.py --auto      # Continuous sync loop
    python vault_sync.py --status    # Show sync status

Environment variables:
    VAULT_PATH     : path to vault (default: ./AI_Employee_Vault)
    VAULT_REMOTE   : git remote URL
    SYNC_INTERVAL  : seconds between auto-sync cycles (default: 60)
"""

import argparse
import datetime
import fcntl
import logging
import os
import re
import subprocess
import sys
import time
from pathlib import Path

# ---------------------------------------------------------------------------
# Security: patterns that must NEVER be synced
# ---------------------------------------------------------------------------
BANNED_PATTERNS = [
    ".env",
    "*.credentials",
    "*.token",
    "*.session",
    "credentials.json",
    "token.json",
    "**/whatsapp_session/**",
    "**/banking_creds/**",
]

GITIGNORE_CONTENT = """\
# === Security - never sync secrets ===
.env
*.credentials
*.token
*.session
credentials.json
token.json
whatsapp_session/
banking_creds/

# === Obsidian local config ===
.obsidian/

# === Python ===
__pycache__/
*.pyc
*.pyo

# === Node ===
node_modules/

# === OS ===
.DS_Store
Thumbs.db

# === Sync internals ===
.vault_sync.lock
"""

# Files we actually want to sync
SYNC_GLOBS = ["*.md", "*.json"]
SYNC_FOLDERS = [
    "Logs",
    "State",
    "Tasks",
    "CEO_Briefings",
    "Heartbeats",
    "Daily",
    "Projects",
    "Knowledge",
    "Templates",
]

# ---------------------------------------------------------------------------
# Logging setup
# ---------------------------------------------------------------------------

def setup_logging(vault_path: Path) -> logging.Logger:
    """Configure dual logging: console + Logs/vault_sync.log inside vault."""
    log_dir = vault_path / "Logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "vault_sync.log"

    logger = logging.getLogger("vault_sync")
    logger.setLevel(logging.DEBUG)

    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)-7s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # File handler
    fh = logging.FileHandler(log_file, encoding="utf-8")
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(fmt)
    logger.addHandler(fh)

    # Console handler
    ch = logging.StreamHandler(sys.stdout)
    ch.setLevel(logging.INFO)
    ch.setFormatter(fmt)
    logger.addHandler(ch)

    return logger


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def run_git(args: list[str], cwd: Path, logger: logging.Logger) -> subprocess.CompletedProcess:
    """Run a git command, log it, return result."""
    cmd = ["git"] + args
    logger.debug("$ %s", " ".join(cmd))
    result = subprocess.run(
        cmd,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=120,
    )
    if result.stdout.strip():
        logger.debug("stdout: %s", result.stdout.strip()[:500])
    if result.returncode != 0 and result.stderr.strip():
        logger.warning("stderr: %s", result.stderr.strip()[:500])
    return result


def is_banned(filepath: str) -> bool:
    """Return True if a file path matches any banned security pattern."""
    name = os.path.basename(filepath)
    for pat in BANNED_PATTERNS:
        if pat.startswith("**/"):
            if pat[3:].rstrip("/**") in filepath:
                return True
        elif pat.startswith("*."):
            if name.endswith(pat[1:]):
                return True
        elif name == pat:
            return True
    return True if ".env" in name.lower() else False


def is_syncable(filepath: str) -> bool:
    """Return True if the file should be synced (markdown or json, not banned)."""
    if is_banned(filepath):
        return False
    ext = os.path.splitext(filepath)[1].lower()
    return ext in (".md", ".json")


def extract_frontmatter_timestamp(filepath: Path) -> datetime.datetime | None:
    """Extract a timestamp from YAML frontmatter (date or updated field)."""
    try:
        text = filepath.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None

    # Match YAML frontmatter between --- fences
    m = re.match(r"^---\s*\n(.*?)\n---", text, re.DOTALL)
    if not m:
        return None

    frontmatter = m.group(1)
    # Look for updated: or date: fields
    for key in ("updated", "date", "modified", "last_modified"):
        pat = re.compile(rf"^{key}\s*:\s*(.+)$", re.MULTILINE)
        match = pat.search(frontmatter)
        if match:
            raw = match.group(1).strip().strip("\"'")
            for fmt in (
                "%Y-%m-%dT%H:%M:%S",
                "%Y-%m-%dT%H:%M:%SZ",
                "%Y-%m-%dT%H:%M:%S%z",
                "%Y-%m-%d %H:%M:%S",
                "%Y-%m-%d %H:%M",
                "%Y-%m-%d",
            ):
                try:
                    return datetime.datetime.strptime(raw, fmt)
                except ValueError:
                    continue
    return None


# ---------------------------------------------------------------------------
# Lock file
# ---------------------------------------------------------------------------

class SyncLock:
    """File-based lock to prevent concurrent sync operations."""

    def __init__(self, vault_path: Path, logger: logging.Logger):
        self.lock_path = vault_path / ".vault_sync.lock"
        self.logger = logger
        self._fd = None

    def acquire(self) -> bool:
        try:
            self._fd = open(self.lock_path, "w")
            fcntl.flock(self._fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self._fd.write(f"pid={os.getpid()} time={datetime.datetime.now().isoformat()}\n")
            self._fd.flush()
            self.logger.debug("Lock acquired: %s", self.lock_path)
            return True
        except (OSError, BlockingIOError):
            self.logger.error("Cannot acquire lock - another sync may be running.")
            if self._fd:
                self._fd.close()
                self._fd = None
            return False

    def release(self):
        if self._fd:
            try:
                fcntl.flock(self._fd, fcntl.LOCK_UN)
                self._fd.close()
            except OSError:
                pass
            self._fd = None
            try:
                self.lock_path.unlink(missing_ok=True)
            except OSError:
                pass
            self.logger.debug("Lock released.")

    def __enter__(self):
        if not self.acquire():
            raise RuntimeError("Failed to acquire sync lock")
        return self

    def __exit__(self, *exc):
        self.release()


# On Windows, fcntl is unavailable -- fall back to a simple PID-based lock.
try:
    import fcntl  # noqa: F811 (already imported above for type-checking)
except ImportError:
    # Windows fallback
    class SyncLock:  # type: ignore[no-redef]
        """Windows-compatible lock using a PID file."""

        def __init__(self, vault_path: Path, logger: logging.Logger):
            self.lock_path = vault_path / ".vault_sync.lock"
            self.logger = logger

        def acquire(self) -> bool:
            if self.lock_path.exists():
                try:
                    content = self.lock_path.read_text()
                    pid = int(content.split("pid=")[1].split()[0])
                    # Check if process is still alive (Windows-safe)
                    import ctypes
                    kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
                    handle = kernel32.OpenProcess(0x1000, False, pid)
                    if handle:
                        kernel32.CloseHandle(handle)
                        self.logger.error("Lock held by pid %d - another sync running.", pid)
                        return False
                except Exception:
                    self.logger.warning("Stale lock file detected, removing.")
                    self.lock_path.unlink(missing_ok=True)

            self.lock_path.write_text(
                f"pid={os.getpid()} time={datetime.datetime.now().isoformat()}\n"
            )
            self.logger.debug("Lock acquired: %s", self.lock_path)
            return True

        def release(self):
            try:
                self.lock_path.unlink(missing_ok=True)
            except OSError:
                pass
            self.logger.debug("Lock released.")

        def __enter__(self):
            if not self.acquire():
                raise RuntimeError("Failed to acquire sync lock")
            return self

        def __exit__(self, *exc):
            self.release()


# ---------------------------------------------------------------------------
# Heartbeat
# ---------------------------------------------------------------------------

def write_heartbeat(vault_path: Path, agent_name: str, logger: logging.Logger):
    """Write a heartbeat file so other agents know we are alive."""
    hb_dir = vault_path / "Heartbeats"
    hb_dir.mkdir(parents=True, exist_ok=True)
    hb_file = hb_dir / f"{agent_name}.heartbeat.json"
    import json
    data = {
        "agent": agent_name,
        "pid": os.getpid(),
        "timestamp": datetime.datetime.now().isoformat(),
        "hostname": os.environ.get("COMPUTERNAME", os.environ.get("HOSTNAME", "unknown")),
    }
    hb_file.write_text(json.dumps(data, indent=2), encoding="utf-8")
    logger.debug("Heartbeat written: %s", hb_file.name)


def check_heartbeats(vault_path: Path, logger: logging.Logger) -> dict:
    """Check heartbeat files to see which agents are alive (within last 5 min)."""
    hb_dir = vault_path / "Heartbeats"
    if not hb_dir.exists():
        return {}
    import json
    now = datetime.datetime.now()
    agents = {}
    for f in hb_dir.glob("*.heartbeat.json"):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            ts = datetime.datetime.fromisoformat(data["timestamp"])
            age = (now - ts).total_seconds()
            agents[data["agent"]] = {
                "alive": age < 300,
                "last_seen": data["timestamp"],
                "age_seconds": int(age),
            }
        except Exception:
            continue
    return agents


# ---------------------------------------------------------------------------
# Core sync operations
# ---------------------------------------------------------------------------

def init_repo(vault_path: Path, remote_url: str | None, logger: logging.Logger):
    """Initialize git repo in vault directory if it does not exist."""
    git_dir = vault_path / ".git"
    if git_dir.exists():
        logger.info("Git repo already exists at %s", vault_path)
    else:
        logger.info("Initializing git repo at %s", vault_path)
        run_git(["init"], vault_path, logger)
        run_git(["branch", "-M", "main"], vault_path, logger)

    # Write .gitignore
    gitignore_path = vault_path / ".gitignore"
    gitignore_path.write_text(GITIGNORE_CONTENT, encoding="utf-8")
    logger.info(".gitignore written.")

    # Set up remote
    if remote_url:
        result = run_git(["remote", "get-url", "origin"], vault_path, logger)
        if result.returncode != 0:
            run_git(["remote", "add", "origin", remote_url], vault_path, logger)
            logger.info("Remote 'origin' added: %s", remote_url)
        else:
            current = result.stdout.strip()
            if current != remote_url:
                run_git(["remote", "set-url", "origin", remote_url], vault_path, logger)
                logger.info("Remote 'origin' updated: %s", remote_url)
            else:
                logger.info("Remote 'origin' already set to %s", remote_url)
    else:
        logger.warning("No VAULT_REMOTE set. Push/pull will not work until a remote is configured.")

    # Initial commit if repo is empty
    result = run_git(["log", "--oneline", "-1"], vault_path, logger)
    if result.returncode != 0:
        run_git(["add", ".gitignore"], vault_path, logger)
        run_git(["commit", "-m", "Initial vault sync setup"], vault_path, logger)
        logger.info("Initial commit created.")

    logger.info("Vault repo initialization complete.")


def collect_syncable_files(vault_path: Path, logger: logging.Logger) -> list[str]:
    """Collect all files eligible for syncing (respecting security rules)."""
    files = []
    for pattern in SYNC_GLOBS:
        for f in vault_path.rglob(pattern):
            rel = f.relative_to(vault_path).as_posix()
            if rel.startswith(".git/") or rel.startswith(".obsidian/"):
                continue
            if is_syncable(rel):
                files.append(rel)
            else:
                logger.debug("Skipping banned file: %s", rel)
    return sorted(set(files))


def push_changes(vault_path: Path, logger: logging.Logger) -> bool:
    """Stage syncable files, commit with timestamp, push to remote."""
    # Collect files to stage
    syncable = collect_syncable_files(vault_path, logger)
    if not syncable:
        logger.info("No syncable files found.")
        return True

    # Stage files
    for f in syncable:
        run_git(["add", f], vault_path, logger)

    # Also stage .gitignore
    run_git(["add", ".gitignore"], vault_path, logger)

    # Check if there are staged changes
    result = run_git(["diff", "--cached", "--stat"], vault_path, logger)
    if not result.stdout.strip():
        logger.info("No changes to commit.")
        return True

    # Commit
    ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    hostname = os.environ.get("COMPUTERNAME", os.environ.get("HOSTNAME", "unknown"))
    msg = f"vault sync: {ts} from {hostname}"
    result = run_git(["commit", "-m", msg], vault_path, logger)
    if result.returncode != 0:
        logger.error("Commit failed: %s", result.stderr.strip())
        return False
    logger.info("Committed: %s", msg)

    # Push
    result = run_git(["push", "-u", "origin", "main"], vault_path, logger)
    if result.returncode != 0:
        logger.error("Push failed: %s", result.stderr.strip())
        return False
    logger.info("Pushed to remote.")
    return True


def resolve_conflict(vault_path: Path, filepath: str, logger: logging.Logger):
    """Resolve a merge conflict by preferring the version with the newer frontmatter timestamp."""
    full = vault_path / filepath
    if not full.exists():
        return

    text = full.read_text(encoding="utf-8", errors="replace")
    if "<<<<<<< HEAD" not in text:
        return

    logger.info("Resolving conflict in %s via frontmatter timestamp.", filepath)

    # Extract ours (HEAD) and theirs blocks
    ours_parts = []
    theirs_parts = []
    current = None
    lines = text.splitlines(keepends=True)
    merged_lines = []
    in_conflict = False

    for line in lines:
        if line.startswith("<<<<<<< "):
            in_conflict = True
            current = "ours"
            ours_parts = []
            theirs_parts = []
        elif line.startswith("=======") and in_conflict:
            current = "theirs"
        elif line.startswith(">>>>>>> ") and in_conflict:
            in_conflict = False
            # Decide which block to keep
            ours_text = "".join(ours_parts)
            theirs_text = "".join(theirs_parts)

            # Try to find timestamps in each block
            ours_ts = None
            theirs_ts = None
            for block, ts_var in [(ours_text, "ours_ts"), (theirs_text, "theirs_ts")]:
                for key in ("updated", "date", "modified"):
                    m = re.search(rf"{key}\s*:\s*(.+)", block)
                    if m:
                        raw = m.group(1).strip().strip("\"'")
                        for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
                            try:
                                if ts_var == "ours_ts":
                                    ours_ts = datetime.datetime.strptime(raw, fmt)
                                else:
                                    theirs_ts = datetime.datetime.strptime(raw, fmt)
                                break
                            except ValueError:
                                continue
                    if (ts_var == "ours_ts" and ours_ts) or (ts_var == "theirs_ts" and theirs_ts):
                        break

            # Prefer newer; if no timestamps, prefer theirs (remote = newer assumption)
            if ours_ts and theirs_ts:
                winner = ours_text if ours_ts >= theirs_ts else theirs_text
                logger.info("  -> Kept %s (ours=%s, theirs=%s)",
                            "ours" if ours_ts >= theirs_ts else "theirs", ours_ts, theirs_ts)
            else:
                winner = theirs_text
                logger.info("  -> No timestamps found, preferring remote (theirs).")
            merged_lines.append(winner)
            current = None
        elif in_conflict and current == "ours":
            ours_parts.append(line)
        elif in_conflict and current == "theirs":
            theirs_parts.append(line)
        else:
            merged_lines.append(line)

    full.write_text("".join(merged_lines), encoding="utf-8")
    run_git(["add", filepath], vault_path, logger)
    logger.info("Conflict resolved for %s", filepath)


def pull_changes(vault_path: Path, logger: logging.Logger) -> bool:
    """Pull from remote, handle merge conflicts."""
    # Stash any uncommitted changes first
    result = run_git(["stash", "--include-untracked"], vault_path, logger)
    had_stash = "No local changes" not in result.stdout

    # Pull
    result = run_git(["pull", "origin", "main", "--no-rebase"], vault_path, logger)
    if result.returncode != 0:
        stderr = result.stderr.strip()
        if "CONFLICT" in result.stdout or "CONFLICT" in stderr:
            logger.warning("Merge conflicts detected, resolving...")
            # Find conflicted files
            status = run_git(["diff", "--name-only", "--diff-filter=U"], vault_path, logger)
            for filepath in status.stdout.strip().splitlines():
                filepath = filepath.strip()
                if filepath:
                    resolve_conflict(vault_path, filepath, logger)
            # Complete the merge
            ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            run_git(["commit", "-m", f"vault sync: merge conflict resolved {ts}"], vault_path, logger)
            logger.info("Merge conflicts resolved and committed.")
        elif "Couldn't find remote ref" in stderr or "fatal" in stderr:
            logger.error("Pull failed: %s", stderr)
            if had_stash:
                run_git(["stash", "pop"], vault_path, logger)
            return False

    # Re-apply stashed changes
    if had_stash:
        result = run_git(["stash", "pop"], vault_path, logger)
        if result.returncode != 0:
            logger.warning("Stash pop had issues: %s", result.stderr.strip())

    logger.info("Pull complete.")
    return True


def show_status(vault_path: Path, logger: logging.Logger):
    """Display sync status information."""
    print(f"\n{'=' * 60}")
    print(f"  Vault Sync Status")
    print(f"{'=' * 60}")
    print(f"  Vault path: {vault_path}")

    # Git status
    result = run_git(["status", "--short"], vault_path, logger)
    changed = [l for l in result.stdout.strip().splitlines() if l.strip()]
    print(f"  Changed files: {len(changed)}")
    for f in changed[:10]:
        print(f"    {f}")
    if len(changed) > 10:
        print(f"    ... and {len(changed) - 10} more")

    # Last commit
    result = run_git(["log", "--oneline", "-5"], vault_path, logger)
    if result.returncode == 0 and result.stdout.strip():
        print(f"\n  Recent commits:")
        for line in result.stdout.strip().splitlines():
            print(f"    {line}")

    # Remote
    result = run_git(["remote", "-v"], vault_path, logger)
    if result.stdout.strip():
        print(f"\n  Remotes:")
        for line in result.stdout.strip().splitlines():
            print(f"    {line}")
    else:
        print(f"\n  Remotes: (none configured)")

    # Heartbeats
    agents = check_heartbeats(vault_path, logger)
    if agents:
        print(f"\n  Agent heartbeats:")
        for name, info in agents.items():
            status = "ALIVE" if info["alive"] else "STALE"
            print(f"    {name}: {status} (last seen {info['age_seconds']}s ago)")
    else:
        print(f"\n  Agent heartbeats: (none detected)")

    # Syncable files count
    syncable = collect_syncable_files(vault_path, logger)
    print(f"\n  Syncable files: {len(syncable)}")
    print(f"{'=' * 60}\n")


def auto_sync(vault_path: Path, interval: int, agent_name: str, logger: logging.Logger):
    """Continuous sync loop: pull, push if changes, repeat."""
    logger.info("Starting auto-sync loop (interval=%ds, agent=%s)", interval, agent_name)
    logger.info("Press Ctrl+C to stop.")

    cycle = 0
    while True:
        cycle += 1
        logger.info("--- Sync cycle %d ---", cycle)

        try:
            lock = SyncLock(vault_path, logger)
            with lock:
                # Write heartbeat
                write_heartbeat(vault_path, agent_name, logger)

                # Pull first
                pull_ok = pull_changes(vault_path, logger)
                if not pull_ok:
                    logger.warning("Pull failed, will retry next cycle.")

                # Push if there are local changes
                push_ok = push_changes(vault_path, logger)
                if not push_ok:
                    logger.warning("Push failed, will retry next cycle.")

        except RuntimeError as e:
            logger.warning("Cycle %d skipped: %s", cycle, e)
        except Exception as e:
            logger.error("Unexpected error in cycle %d: %s", cycle, e, exc_info=True)

        try:
            time.sleep(interval)
        except KeyboardInterrupt:
            logger.info("Auto-sync stopped by user.")
            break


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Git-based Obsidian Vault Sync for Digital FTE",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--init", action="store_true", help="Initialize git repo + remote")
    group.add_argument("--push", action="store_true", help="Commit and push changes")
    group.add_argument("--pull", action="store_true", help="Pull remote changes")
    group.add_argument("--auto", action="store_true", help="Continuous sync loop")
    group.add_argument("--status", action="store_true", help="Show sync status")

    parser.add_argument(
        "--agent",
        default=os.environ.get("AGENT_NAME", "local"),
        help="Agent name for heartbeat (default: local)",
    )

    args = parser.parse_args()

    # Resolve paths from environment
    vault_path = Path(os.environ.get("VAULT_PATH", "./AI_Employee_Vault")).resolve()
    remote_url = os.environ.get("VAULT_REMOTE", "")
    interval = int(os.environ.get("SYNC_INTERVAL", "60"))

    if not vault_path.exists():
        print(f"ERROR: Vault path does not exist: {vault_path}")
        sys.exit(1)

    logger = setup_logging(vault_path)
    logger.info("Vault sync started. Vault: %s", vault_path)

    if args.init:
        init_repo(vault_path, remote_url or None, logger)
        return

    # For all other commands, verify git repo exists
    if not (vault_path / ".git").exists():
        logger.error("No git repo found. Run --init first.")
        sys.exit(1)

    if args.status:
        show_status(vault_path, logger)
        return

    # Operations that need a lock
    if args.push:
        lock = SyncLock(vault_path, logger)
        with lock:
            write_heartbeat(vault_path, args.agent, logger)
            success = push_changes(vault_path, logger)
        sys.exit(0 if success else 1)

    if args.pull:
        lock = SyncLock(vault_path, logger)
        with lock:
            write_heartbeat(vault_path, args.agent, logger)
            success = pull_changes(vault_path, logger)
        sys.exit(0 if success else 1)

    if args.auto:
        auto_sync(vault_path, interval, args.agent, logger)


if __name__ == "__main__":
    main()
