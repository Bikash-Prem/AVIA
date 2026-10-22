"""
Searchable mission / system event log for the ground station and the vehicle link.

Privileged operator actions are also appended to an audit file (JSON lines) so they
survive restarts.
"""

import json
import logging
from collections import deque
from datetime import datetime
from itertools import count
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional

logger = logging.getLogger(__name__)

CATEGORIES = [
    "mission", "llm", "vlm", "navigation", "detection", "safety", "latency",
    "ros2", "localization", "skill", "audit", "system",
]
SEVERITIES = ["debug", "info", "warning", "error", "critical"]
AUDIT_FILE = Path(__file__).resolve().parent.parent / "data" / "audit.jsonl"


class EventLog:
    def __init__(self, maxlen: int = 5000):
        self._events: Deque[Dict[str, Any]] = deque(maxlen=maxlen)
        self._ids = count(1)
        self._listeners = []

    def add(
        self,
        category: str,
        message: str,
        severity: str = "info",
        component: str = "backend",
        mission_id: Optional[str] = None,
        source: str = "ground",
        data: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        event = {
            "id": next(self._ids),
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "category": category if category in CATEGORIES else "system",
            "severity": severity if severity in SEVERITIES else "info",
            "component": component,
            "mission_id": mission_id,
            "source": source,  # "ground", "sitl", "hardware" or "unknown"
            "message": message,
            "data": data or {},
        }
        self._events.append(event)
        for listener in self._listeners:
            listener(event)
        return event

    def audit(self, actor: str, action: str, target: str = "", result: str = "ok", **data) -> None:
        event = self.add("audit", f"{actor} {action} {target}".strip() + f" -> {result}",
                         severity="info" if result == "ok" else "warning", component="operator",
                         data={"actor": actor, "action": action, "target": target, "result": result, **data})
        try:
            AUDIT_FILE.parent.mkdir(parents=True, exist_ok=True)
            with AUDIT_FILE.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(event) + "\n")
        except OSError as exc:
            logger.error("Could not write audit log: %s", exc)

    def on_event(self, listener) -> None:
        self._listeners.append(listener)

    def query(
        self,
        mission_id: Optional[str] = None,
        category: Optional[str] = None,
        severity: Optional[str] = None,
        component: Optional[str] = None,
        since: Optional[str] = None,
        until: Optional[str] = None,
        text: Optional[str] = None,
        limit: int = 500,
    ) -> List[Dict[str, Any]]:
        min_sev = SEVERITIES.index(severity) if severity in SEVERITIES else 0
        needle = (text or "").lower()
        out = []
        for e in reversed(self._events):
            if mission_id and e["mission_id"] != mission_id:
                continue
            if category and e["category"] != category:
                continue
            if SEVERITIES.index(e["severity"]) < min_sev:
                continue
            if component and e["component"] != component:
                continue
            if since and e["timestamp"] < since:
                continue
            if until and e["timestamp"] > until:
                continue
            if needle and needle not in e["message"].lower():
                continue
            out.append(e)
            if len(out) >= limit:
                break
        return out


event_log = EventLog()
