"""
file_watcher.py
---------------
Bronze Tier Agent Skill: File Watcher

Monitors the vault's /Inbox folder every 5 seconds.
For each new file, creates a structured .md action file in /Needs_Action.
Processed filenames are saved to Logs/processed_files.json to prevent duplicates.

Usage:
    set VAULT_PATH=D:/Digital_FTEs/Bronze Tier/AI_Employee_Vault
    python file_watcher.py
"""

import os
import json
import logging
import logging.handlers
from pathlib import Path
from datetime import datetime

from base_watcher import BaseWatcher

PROCESSED_LOG = 'Logs/processed_files.json'


def setup_logging() -> None:
    """Configure rotating file handler + console output."""
    log_dir = Path('Logs')
    log_dir.mkdir(exist_ok=True)

    fmt = logging.Formatter('%(asctime)s | %(levelname)-8s | %(name)s | %(message)s')

    file_handler = logging.handlers.RotatingFileHandler(
        log_dir / 'file_watcher.log',
        maxBytes=5 * 1024 * 1024,
        backupCount=3,
        encoding='utf-8',
    )
    file_handler.setFormatter(fmt)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(fmt)

    logging.basicConfig(level=logging.INFO, handlers=[file_handler, console_handler])


class FileWatcher(BaseWatcher):
    """Watches the vault Inbox/ folder and creates Needs_Action files for new arrivals."""

    def __init__(self, vault_path: str, check_interval: int = 5):
        super().__init__(vault_path, check_interval)
        self.inbox = self.vault_path / 'Inbox'
        self.processed_log = Path(PROCESSED_LOG)
        self._processed_files: set[str] = set()

        self._ensure_dirs()
        self._load_processed_files()

    # ------------------------------------------------------------------
    # Setup helpers
    # ------------------------------------------------------------------

    def _ensure_dirs(self) -> None:
        self.inbox.mkdir(parents=True, exist_ok=True)
        self.needs_action.mkdir(parents=True, exist_ok=True)
        (self.vault_path / 'Done').mkdir(parents=True, exist_ok=True)
        self.processed_log.parent.mkdir(parents=True, exist_ok=True)

    def _load_processed_files(self) -> None:
        if self.processed_log.exists():
            try:
                with self.processed_log.open('r', encoding='utf-8') as f:
                    self._processed_files = set(json.load(f))
                self.logger.info(f'Loaded {len(self._processed_files)} processed filenames.')
            except (json.JSONDecodeError, OSError) as exc:
                self.logger.warning(f'Could not load processed files — starting fresh. ({exc})')
                self._processed_files = set()

    def _save_processed_files(self) -> None:
        try:
            with self.processed_log.open('w', encoding='utf-8') as f:
                json.dump(sorted(self._processed_files), f, indent=2)
        except OSError as exc:
            self.logger.error(f'Failed to save processed files: {exc}')

    # ------------------------------------------------------------------
    # BaseWatcher abstract implementations
    # ------------------------------------------------------------------

    def check_for_updates(self) -> list:
        """Return list of new Path objects found in vault Inbox/."""
        try:
            new_files = [
                f for f in self.inbox.iterdir()
                if f.is_file() and f.name not in self._processed_files
            ]
        except OSError as exc:
            self.logger.error(f'Could not read Inbox: {exc}')
            return []

        if new_files:
            self.logger.info(f'Found {len(new_files)} new file(s) in Inbox.')
        else:
            self.logger.debug('No new files in Inbox.')

        return new_files

    def create_action_file(self, item: Path) -> Path:
        """Write a Needs_Action .md file for the given inbox file."""
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        safe_name = ''.join(c if c.isalnum() or c in ' -_.' else '_' for c in item.name)
        filename  = f"{timestamp}_inbox_{safe_name}.md"
        filepath  = self.needs_action / filename

        content = self._build_markdown(item)

        try:
            filepath.write_text(content, encoding='utf-8')
            self.logger.info(f'Created action file: {filepath.name}')
        except OSError as exc:
            self.logger.error(f'Could not write action file {filepath}: {exc}')
            return filepath

        self._processed_files.add(item.name)
        self._save_processed_files()
        return filepath

    # ------------------------------------------------------------------
    # Markdown builder
    # ------------------------------------------------------------------

    @staticmethod
    def _build_markdown(item: Path) -> str:
        suffix = item.suffix.lstrip('.').upper() or 'File'
        return f"""---
type: action-required
source: FileWatcher
created: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
filename: {item.name}
---

# New File: {item.name}

## Details
| Field    | Value |
|----------|-------|
| Filename | {item.name} |
| Type     | {suffix} |
| Detected | {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} |
| Location | Inbox/{item.name} |

---

## Suggested Actions
- [ ] Review file contents
- [ ] Determine if action is required
- [ ] Process or delegate to appropriate team member
- [ ] Move to Done when complete
- [ ] No action needed — delete or archive

---

## Notes
<!-- Add any notes or context here -->
"""


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == '__main__':
    setup_logging()
    logger = logging.getLogger('main')

    vault_path = os.environ.get('VAULT_PATH')
    if not vault_path:
        logger.critical('Environment variable VAULT_PATH is not set. Exiting.')
        raise SystemExit(1)

    watcher = FileWatcher(vault_path=vault_path, check_interval=5)
    watcher.run()
