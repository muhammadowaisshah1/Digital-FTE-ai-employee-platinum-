"""
a2a_framework.py - Agent-to-Agent Communication Framework (Phase 2)
====================================================================
Vault-based message passing between Cloud and Local agents.

Communication Protocol:
  /Coordination/requests/   - One agent requests another to work
  /Coordination/responses/  - Agent responds to request
  /Coordination/acks/       - Request received/completed acknowledgment

Message Format:
  Each message is a .json file with:
  - id: unique message ID
  - from_agent: "cloud" or "local"
  - to_agent: "cloud" or "local"
  - type: "task_request", "task_response", "status_query", "heartbeat"
  - payload: task-specific data
  - timestamp: ISO 8601
  - ttl: time-to-live in seconds (default 3600)
  - status: "pending", "acknowledged", "completed", "expired"
"""

import os
import json
import logging
from pathlib import Path
from datetime import datetime, timedelta
from uuid import uuid4
from typing import Optional, Literal

logger = logging.getLogger("A2A")

AgentType = Literal["cloud", "local"]


class A2AMessage:
    """Represents a message between agents."""

    def __init__(self, from_agent: AgentType, to_agent: AgentType,
                 msg_type: str, payload: dict, ttl: int = 3600,
                 msg_id: str = None):
        self.id = msg_id or str(uuid4())[:12]
        self.from_agent = from_agent
        self.to_agent = to_agent
        self.type = msg_type
        self.payload = payload
        self.timestamp = datetime.utcnow().isoformat() + "Z"
        self.ttl = ttl
        self.status = "pending"

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "from_agent": self.from_agent,
            "to_agent": self.to_agent,
            "type": self.type,
            "payload": self.payload,
            "timestamp": self.timestamp,
            "ttl": self.ttl,
            "status": self.status,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "A2AMessage":
        msg = cls(
            from_agent=data["from_agent"],
            to_agent=data["to_agent"],
            msg_type=data["type"],
            payload=data.get("payload", {}),
            ttl=data.get("ttl", 3600),
            msg_id=data["id"],
        )
        msg.timestamp = data["timestamp"]
        msg.status = data.get("status", "pending")
        return msg

    def is_expired(self) -> bool:
        created = datetime.fromisoformat(self.timestamp.replace("Z", "+00:00"))
        return datetime.utcnow().replace(tzinfo=created.tzinfo) > created + timedelta(seconds=self.ttl)


class A2AFramework:
    """Agent-to-Agent communication via vault files."""

    def __init__(self, vault_path: str, agent_type: AgentType):
        self.vault = Path(vault_path)
        self.agent_type = agent_type
        self.coord = self.vault / "Coordination"
        self.requests = self.coord / "requests"
        self.responses = self.coord / "responses"
        self.acks = self.coord / "acks"
        self._init_folders()

    def _init_folders(self):
        for folder in [self.requests, self.responses, self.acks]:
            folder.mkdir(parents=True, exist_ok=True)

    # ---- Sending ----

    def send_request(self, to_agent: AgentType, msg_type: str,
                     payload: dict, ttl: int = 3600) -> str:
        """Send a request to another agent. Returns message ID."""
        msg = A2AMessage(self.agent_type, to_agent, msg_type, payload, ttl)
        filepath = self.requests / f"{msg.id}_{self.agent_type}_to_{to_agent}.json"
        filepath.write_text(json.dumps(msg.to_dict(), indent=2))
        logger.info(f"[A2A] Sent {msg_type} to {to_agent}: {msg.id}")
        return msg.id

    def send_response(self, request_id: str, payload: dict):
        """Send a response to a request."""
        msg = A2AMessage(self.agent_type, "cloud" if self.agent_type == "local" else "local",
                         "task_response", {"request_id": request_id, **payload})
        filepath = self.responses / f"{request_id}_response.json"
        filepath.write_text(json.dumps(msg.to_dict(), indent=2))
        logger.info(f"[A2A] Responded to {request_id}")

    def acknowledge(self, request_id: str, status: str = "acknowledged"):
        """Acknowledge a request."""
        ack = {
            "request_id": request_id,
            "agent": self.agent_type,
            "status": status,
            "timestamp": datetime.utcnow().isoformat() + "Z",
        }
        filepath = self.acks / f"{request_id}_ack.json"
        filepath.write_text(json.dumps(ack, indent=2))
        logger.info(f"[A2A] Acknowledged {request_id}: {status}")

    # ---- Receiving ----

    def get_pending_requests(self) -> list:
        """Get requests addressed to this agent that haven't been acknowledged."""
        pending = []
        for f in sorted(self.requests.iterdir()):
            if not f.is_file() or not f.suffix == ".json":
                continue
            try:
                data = json.loads(f.read_text())
                msg = A2AMessage.from_dict(data)
                if msg.to_agent == self.agent_type and msg.status == "pending":
                    if not msg.is_expired():
                        # Check if already acknowledged
                        ack_file = self.acks / f"{msg.id}_ack.json"
                        if not ack_file.exists():
                            pending.append((f, msg))
                    else:
                        # Clean up expired messages
                        self._expire_message(f, msg)
            except Exception as e:
                logger.error(f"Error reading request {f.name}: {e}")
        return pending

    def get_response(self, request_id: str) -> Optional[dict]:
        """Check if a response exists for a request we sent."""
        resp_file = self.responses / f"{request_id}_response.json"
        if resp_file.exists():
            try:
                return json.loads(resp_file.read_text())
            except Exception:
                return None
        return None

    def is_acknowledged(self, request_id: str) -> bool:
        """Check if a request has been acknowledged."""
        ack_file = self.acks / f"{request_id}_ack.json"
        return ack_file.exists()

    # ---- Cleanup ----

    def _expire_message(self, filepath: Path, msg: A2AMessage):
        """Mark a message as expired and move to acks."""
        self.acknowledge(msg.id, "expired")
        try:
            filepath.unlink()
        except Exception:
            pass
        logger.info(f"[A2A] Expired message: {msg.id}")

    def cleanup_old_messages(self, max_age_hours: int = 24):
        """Remove messages older than max_age_hours."""
        cutoff = datetime.utcnow() - timedelta(hours=max_age_hours)
        cleaned = 0
        for folder in [self.requests, self.responses, self.acks]:
            for f in folder.iterdir():
                if f.is_file() and f.suffix == ".json":
                    try:
                        data = json.loads(f.read_text())
                        ts = data.get("timestamp", "")
                        if ts:
                            msg_time = datetime.fromisoformat(ts.replace("Z", "+00:00"))
                            if msg_time.replace(tzinfo=None) < cutoff:
                                f.unlink()
                                cleaned += 1
                    except Exception:
                        pass
        if cleaned:
            logger.info(f"[A2A] Cleaned up {cleaned} old messages")

    # ---- High-Level Operations ----

    def request_task_execution(self, domain: str, task_file: str,
                               action: str, params: dict = None) -> str:
        """Cloud requests Local to execute a task."""
        return self.send_request(
            to_agent="local",
            msg_type="task_request",
            payload={
                "domain": domain,
                "task_file": task_file,
                "action": action,
                "parameters": params or {},
            }
        )

    def request_draft_creation(self, domain: str, source_file: str,
                                instructions: str = "") -> str:
        """Local requests Cloud to create a draft."""
        return self.send_request(
            to_agent="cloud",
            msg_type="draft_request",
            payload={
                "domain": domain,
                "source_file": source_file,
                "instructions": instructions,
            }
        )

    def report_status(self) -> str:
        """Send a status update to the other agent."""
        return self.send_request(
            to_agent="cloud" if self.agent_type == "local" else "local",
            msg_type="status_report",
            payload={
                "agent": self.agent_type,
                "status": "running",
                "timestamp": datetime.utcnow().isoformat() + "Z",
            },
            ttl=300,  # 5 minute TTL for status reports
        )

    def get_stats(self) -> dict:
        """Get A2A communication statistics."""
        return {
            "pending_requests": len(self.get_pending_requests()),
            "total_requests": len(list(self.requests.glob("*.json"))),
            "total_responses": len(list(self.responses.glob("*.json"))),
            "total_acks": len(list(self.acks.glob("*.json"))),
        }


# ---- Predefined Message Types ----

class TaskRequest:
    """Standard task execution request."""
    SEND_EMAIL = "send_email"
    POST_SOCIAL = "post_social"
    PROCESS_PAYMENT = "process_payment"
    DRAFT_EMAIL = "draft_email"
    DRAFT_SOCIAL = "draft_social"
    APPROVE_TASK = "approve_task"


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="A2A Framework CLI")
    parser.add_argument("--vault", default=os.getenv("VAULT_PATH", "./AI_Employee_Vault"))
    parser.add_argument("--agent", choices=["cloud", "local"], required=True)
    parser.add_argument("--pending", action="store_true", help="Show pending requests")
    parser.add_argument("--stats", action="store_true", help="Show A2A stats")
    parser.add_argument("--cleanup", action="store_true", help="Clean up old messages")
    parser.add_argument("--send-status", action="store_true", help="Send status to other agent")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

    a2a = A2AFramework(args.vault, args.agent)

    if args.pending:
        for filepath, msg in a2a.get_pending_requests():
            print(f"  [{msg.type}] {msg.id} from {msg.from_agent}: {json.dumps(msg.payload)}")

    if args.stats:
        print(json.dumps(a2a.get_stats(), indent=2))

    if args.cleanup:
        a2a.cleanup_old_messages()

    if args.send_status:
        msg_id = a2a.report_status()
        print(f"Status report sent: {msg_id}")
