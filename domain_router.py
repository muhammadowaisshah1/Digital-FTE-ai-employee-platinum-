"""
domain_router.py - Domain-Based Task Router for Platinum Tier
=============================================================
Routes incoming tasks to the correct domain folder based on content/type.
Implements the claim-by-move pattern and domain ownership rules.

Work-Zone Specialization:
  Cloud owns: email, social (draft-only)
  Local owns: whatsapp, payments, files (execute)

Claim-by-Move Rule:
  First agent to move an item from /Needs_Action/<domain>/ to
  /In_Progress/<agent>/ owns it; other agents must ignore it.
"""

import os
import json
import logging
import shutil
import fcntl
from pathlib import Path
from datetime import datetime
from typing import Optional, Literal

logger = logging.getLogger("DomainRouter")

# Domain definitions
DOMAINS = {
    "email":    {"owner": "cloud", "patterns": ["email", "gmail", "inbox", "mail"]},
    "social":   {"owner": "cloud", "patterns": ["linkedin", "facebook", "instagram", "twitter", "post", "social"]},
    "whatsapp": {"owner": "local", "patterns": ["whatsapp", "wa_", "chat"]},
    "payments": {"owner": "local", "patterns": ["payment", "invoice", "odoo", "accounting", "bank", "transaction"]},
    "files":    {"owner": "local", "patterns": ["file_", "document", "upload", "drop"]},
}

AgentType = Literal["cloud", "local"]


class DomainRouter:
    """Routes tasks to domain folders and manages claim-by-move."""

    def __init__(self, vault_path: str, agent_type: AgentType):
        self.vault = Path(vault_path)
        self.agent_type = agent_type
        self.needs_action = self.vault / "Needs_Action"
        self.in_progress = self.vault / "In_Progress"
        self.plans = self.vault / "Plans"
        self.pending_approval = self.vault / "Pending_Approval"
        self.done = self.vault / "Done"
        self._init_folders()

    def _init_folders(self):
        """Ensure all domain subfolders exist."""
        for domain in DOMAINS:
            (self.needs_action / domain).mkdir(parents=True, exist_ok=True)
            (self.plans / domain).mkdir(parents=True, exist_ok=True)
            (self.pending_approval / domain).mkdir(parents=True, exist_ok=True)
        (self.in_progress / "cloud").mkdir(parents=True, exist_ok=True)
        (self.in_progress / "local").mkdir(parents=True, exist_ok=True)
        self.done.mkdir(parents=True, exist_ok=True)

    def detect_domain(self, filepath: Path) -> str:
        """Detect domain from filename and frontmatter content."""
        name_lower = filepath.name.lower()

        # Check frontmatter for explicit domain tag
        try:
            content = filepath.read_text(encoding="utf-8", errors="replace")
            if "domain:" in content:
                for line in content.split("\n"):
                    if line.strip().startswith("domain:"):
                        domain = line.split(":", 1)[1].strip().lower()
                        if domain in DOMAINS:
                            return domain
        except Exception:
            pass

        # Pattern matching on filename
        for domain, info in DOMAINS.items():
            for pattern in info["patterns"]:
                if pattern in name_lower:
                    return domain

        # Default: files domain (local)
        return "files"

    def get_my_domains(self) -> list:
        """Return domains this agent is responsible for."""
        return [d for d, info in DOMAINS.items() if info["owner"] == self.agent_type]

    def get_pending_tasks(self) -> list:
        """Get tasks in my domains that haven't been claimed."""
        tasks = []
        for domain in self.get_my_domains():
            domain_folder = self.needs_action / domain
            if domain_folder.exists():
                for f in sorted(domain_folder.iterdir()):
                    if f.is_file() and f.suffix == ".md":
                        tasks.append((domain, f))
        return tasks

    def claim_task(self, domain: str, filepath: Path) -> Optional[Path]:
        """
        Claim a task using claim-by-move pattern.
        Moves from /Needs_Action/<domain>/ to /In_Progress/<agent>/.
        Returns new path if claimed, None if already claimed by another agent.
        """
        dest = self.in_progress / self.agent_type / filepath.name
        lock_file = self.in_progress / f".lock_{filepath.stem}"

        try:
            # Check if already claimed (file gone from Needs_Action)
            if not filepath.exists():
                logger.debug(f"Task already claimed: {filepath.name}")
                return None

            # Check if claimed by other agent
            other_agent = "local" if self.agent_type == "cloud" else "cloud"
            other_path = self.in_progress / other_agent / filepath.name
            if other_path.exists():
                logger.debug(f"Task claimed by {other_agent}: {filepath.name}")
                return None

            # Atomic claim: move file
            shutil.move(str(filepath), str(dest))
            logger.info(f"[{self.agent_type}] Claimed task: {filepath.name} (domain: {domain})")

            # Write claim metadata
            claim_meta = {
                "claimed_by": self.agent_type,
                "claimed_at": datetime.utcnow().isoformat() + "Z",
                "domain": domain,
                "original_path": str(filepath),
            }
            meta_path = dest.with_suffix(".claim.json")
            meta_path.write_text(json.dumps(claim_meta, indent=2))

            return dest

        except FileNotFoundError:
            # Race condition: other agent already moved it
            logger.debug(f"Race condition on claim: {filepath.name}")
            return None
        except Exception as e:
            logger.error(f"Error claiming task {filepath.name}: {e}")
            return None

    def route_to_domain(self, filepath: Path) -> Optional[Path]:
        """Route a file from the generic Needs_Action/ to the correct domain subfolder."""
        domain = self.detect_domain(filepath)
        dest = self.needs_action / domain / filepath.name

        if dest.exists():
            logger.debug(f"Already routed: {filepath.name} -> {domain}/")
            return dest

        try:
            shutil.move(str(filepath), str(dest))
            logger.info(f"Routed {filepath.name} -> Needs_Action/{domain}/")
            return dest
        except Exception as e:
            logger.error(f"Error routing {filepath.name}: {e}")
            return None

    def route_unclassified(self):
        """Route any files sitting in root Needs_Action/ to domain subfolders."""
        for f in self.needs_action.iterdir():
            if f.is_file() and f.suffix == ".md":
                self.route_to_domain(f)

    def complete_task(self, filepath: Path, domain: str):
        """Move completed task from In_Progress to Done."""
        dest = self.done / filepath.name
        try:
            shutil.move(str(filepath), str(dest))
            # Clean up claim metadata
            claim_meta = filepath.with_suffix(".claim.json")
            if claim_meta.exists():
                claim_meta.unlink()
            logger.info(f"Task completed: {filepath.name}")
        except Exception as e:
            logger.error(f"Error completing task {filepath.name}: {e}")

    def is_my_domain(self, domain: str) -> bool:
        """Check if this domain belongs to this agent."""
        return DOMAINS.get(domain, {}).get("owner") == self.agent_type

    def get_domain_stats(self) -> dict:
        """Get task counts per domain."""
        stats = {}
        for domain in DOMAINS:
            na_count = len(list((self.needs_action / domain).glob("*.md"))) if (self.needs_action / domain).exists() else 0
            ip_cloud = len([f for f in (self.in_progress / "cloud").glob("*.md")]) if (self.in_progress / "cloud").exists() else 0
            ip_local = len([f for f in (self.in_progress / "local").glob("*.md")]) if (self.in_progress / "local").exists() else 0
            pa_count = len(list((self.pending_approval / domain).glob("*.md"))) if (self.pending_approval / domain).exists() else 0
            stats[domain] = {
                "pending": na_count,
                "in_progress_cloud": ip_cloud,
                "in_progress_local": ip_local,
                "awaiting_approval": pa_count,
                "owner": DOMAINS[domain]["owner"],
            }
        stats["done_total"] = len(list(self.done.glob("*.md"))) if self.done.exists() else 0
        return stats


class DashboardWriter:
    """
    Single-writer Dashboard.md manager.
    ONLY the Local agent should instantiate this.
    Cloud agent writes to /Updates/ instead.
    """

    def __init__(self, vault_path: str):
        self.vault = Path(vault_path)
        self.dashboard = self.vault / "Dashboard.md"
        self.updates_dir = self.vault / "Updates"
        self.updates_dir.mkdir(parents=True, exist_ok=True)
        self._lock_path = self.vault / ".dashboard.lock"

    def merge_cloud_updates(self):
        """Read /Updates/ files from Cloud agent and merge into Dashboard."""
        updates = []
        for f in sorted(self.updates_dir.iterdir()):
            if f.is_file() and f.suffix in (".md", ".json"):
                if f.name == "cloud_heartbeat.json":
                    continue  # Skip heartbeat
                try:
                    content = f.read_text(encoding="utf-8")
                    updates.append({"file": f.name, "content": content})
                    f.unlink()  # Remove after merging
                except Exception as e:
                    logger.error(f"Error reading update {f.name}: {e}")
        return updates

    def write_dashboard(self, router: DomainRouter, cloud_status: str = "unknown",
                        recent_activity: list = None):
        """
        Rewrite Dashboard.md with current state.
        This is the ONLY function that writes to Dashboard.md (single-writer rule).
        """
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        stats = router.get_domain_stats()

        # Merge any cloud updates
        cloud_updates = self.merge_cloud_updates()

        # Check cloud heartbeat
        heartbeat_file = self.updates_dir / "cloud_heartbeat.json"
        if heartbeat_file.exists():
            try:
                hb = json.loads(heartbeat_file.read_text())
                cloud_status = f"✓ Online (last: {hb.get('timestamp', 'unknown')[:16]})"
            except Exception:
                cloud_status = "? Unknown"
        else:
            cloud_status = "✗ Offline"

        # Build activity list
        activity_lines = recent_activity or []
        for update in cloud_updates:
            activity_lines.append(f"[CLOUD] {update['file']}: merged")

        # Calculate totals
        total_pending = sum(s["pending"] for s in stats.values() if isinstance(s, dict))
        total_approval = sum(s.get("awaiting_approval", 0) for s in stats.values() if isinstance(s, dict))
        total_in_progress = sum(
            s.get("in_progress_cloud", 0) + s.get("in_progress_local", 0)
            for s in stats.values() if isinstance(s, dict)
        )
        done_total = stats.get("done_total", 0)

        content = f"""# AI Employee Dashboard — Platinum Tier
*Last Updated: {now}*
*Single-Writer: Local Agent*

## Agent Status
| Agent | Status | Mode |
|-------|--------|------|
| Cloud Agent | {cloud_status} | Draft-Only |
| Local Agent | ✓ Running | Execute + Approve |

## Work-Zone Specialization
| Domain | Owner | Pending | In Progress | Awaiting Approval |
|--------|-------|---------|-------------|-------------------|
"""
        for domain, info in DOMAINS.items():
            s = stats.get(domain, {})
            if isinstance(s, dict):
                ip = s.get("in_progress_cloud", 0) + s.get("in_progress_local", 0)
                content += f"| {domain.capitalize()} | {info['owner'].upper()} | {s.get('pending', 0)} | {ip} | {s.get('awaiting_approval', 0)} |\n"

        content += f"""
## Task Queue Summary
- Tasks Pending:     {total_pending}
- Tasks In Progress: {total_in_progress}
- Awaiting Approval: {total_approval}
- Tasks Done:        {done_total}

## Vault Sync Status
*(Git-based sync between Cloud and Local)*

## Recent Activity
"""
        for line in (activity_lines or [])[-15:]:
            content += f"- [{now}] {line}\n"

        if not activity_lines:
            content += "*(no recent activity)*\n"

        content += "\n---\n*Platinum Tier — Cloud + Local Executive Architecture*\n"

        # Write with basic locking
        try:
            self.dashboard.write_text(content, encoding="utf-8")
        except Exception as e:
            logger.error(f"Error writing Dashboard.md: {e}")


class CloudUpdateWriter:
    """
    Cloud agent writes updates to /Updates/ instead of Dashboard.md.
    Local agent merges these into Dashboard.md.
    """

    def __init__(self, vault_path: str):
        self.vault = Path(vault_path)
        self.updates_dir = self.vault / "Updates"
        self.updates_dir.mkdir(parents=True, exist_ok=True)

    def write_update(self, update_type: str, content: str):
        """Write an update file for Local to merge."""
        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        filename = f"cloud_{update_type}_{timestamp}.md"
        filepath = self.updates_dir / filename
        filepath.write_text(f"---\nagent: cloud\ntype: {update_type}\ntimestamp: {datetime.utcnow().isoformat()}Z\n---\n\n{content}\n")
        return filepath

    def write_heartbeat(self):
        """Write heartbeat file so Local knows Cloud is alive."""
        heartbeat = {
            "agent": "cloud",
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "status": "running",
        }
        filepath = self.updates_dir / "cloud_heartbeat.json"
        filepath.write_text(json.dumps(heartbeat, indent=2))
        return filepath


# Convenience function for legacy compatibility
def route_task(vault_path: str, filepath: str, agent_type: AgentType = "local") -> str:
    """Route a single task file to its domain folder."""
    router = DomainRouter(vault_path, agent_type)
    result = router.route_to_domain(Path(filepath))
    return str(result) if result else ""


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Domain Router for Platinum Tier")
    parser.add_argument("--vault", default=os.getenv("VAULT_PATH", "./AI_Employee_Vault"))
    parser.add_argument("--agent", choices=["cloud", "local"], default="local")
    parser.add_argument("--route-all", action="store_true", help="Route all unclassified tasks")
    parser.add_argument("--stats", action="store_true", help="Show domain statistics")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

    router = DomainRouter(args.vault, args.agent)

    if args.route_all:
        router.route_unclassified()
        print("All unclassified tasks routed to domain folders.")

    if args.stats:
        stats = router.get_domain_stats()
        print(json.dumps(stats, indent=2))
