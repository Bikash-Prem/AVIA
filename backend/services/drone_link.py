"""
Secure transport between the ground station and the vehicle's mission executor
(PX4 SITL + Gazebo today, the real drone later).

The vehicle side connects to /ws/drone?token=<DRONE_LINK_TOKEN> and keeps the socket open.
Every message in either direction is a JSON object signed with HMAC-SHA256 over its
canonical JSON (sorted keys, no spaces), excluding "sig". The full message reference,
with examples, is docs/drone-link-protocol.md.

  ground -> vehicle: mission, cancel, request
  vehicle -> ground: hello, ack, mission_status, telemetry, map_update, detection,
                     camera_frame, observation, system_status, log, fault
"""

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import re
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import WebSocket

from config.settings import settings
from services.event_log import event_log
from websocket.manager import ws_manager

logger = logging.getLogger(__name__)

SCHEMA = "avinya.mission/2"
REQUEST_ACTIONS = {"hold", "resume", "abort", "return", "land"}
# mission executor FSM states reported by the vehicle
DRONE_STATES = {"IDLE", "VALIDATING", "READY", "EXECUTING", "REPLANNING", "SAFE_HOLD", "COMPLETE", "ABORTED"}
FINAL_STATES = {"COMPLETE", "ABORTED", "REJECTED", "REJECTED_BY_DRONE", "CANCELLED", "ACK_TIMEOUT", "EXPIRED",
                "INTERRUPTED"}
NEVER_SENT = {"DRAFT", "REJECTED", "EXPIRED"}
SPEC_LISTS = ("targets", "objectives", "constraints", "priority_order", "required_capabilities",
              "safety_constraints", "success_criteria")
PLATFORMS = {"sitl", "hardware"}
MAX_TRAIL = 3000
MAX_FRAME_BYTES = 600_000  # base64 JPEG cap per camera_frame
MAX_DETECTIONS = 1000
MAX_MISSIONS = 500
B64 = re.compile(r"^[A-Za-z0-9+/]+={0,2}$")
STORE = Path(__file__).resolve().parent.parent / "data" / "missions.json"


def _now() -> str:
    return datetime.utcnow().isoformat() + "Z"


def canonical(payload: Dict[str, Any]) -> bytes:
    body = {k: v for k, v in payload.items() if k != "sig"}
    return json.dumps(body, sort_keys=True, separators=(",", ":")).encode()


def sign(payload: Dict[str, Any], key: str) -> Dict[str, Any]:
    sig = hmac.new(key.encode(), canonical(payload), hashlib.sha256).hexdigest()
    return {**payload, "sig": sig}


def verify(payload: Dict[str, Any], key: str) -> bool:
    expected = hmac.new(key.encode(), canonical(payload), hashlib.sha256).hexdigest()
    return isinstance(payload.get("sig"), str) and hmac.compare_digest(expected, payload["sig"])


def limits_for(environment: str) -> Dict[str, float]:
    if environment == "outdoor":
        return {"max_altitude_m": settings.outdoor_max_altitude_m, "min_altitude_m": settings.mission_min_altitude_m,
                "geofence_radius_m": settings.outdoor_geofence_radius_m}
    return {"max_altitude_m": settings.mission_max_altitude_m, "min_altitude_m": settings.mission_min_altitude_m,
            "geofence_radius_m": settings.mission_geofence_radius_m}


class DroneLink:
    def __init__(self):
        self._socket: Optional[WebSocket] = None
        self._missions: Dict[str, Dict[str, Any]] = {}
        self.reset_vehicle_state()
        self.load()

    # ---------- persistence (mission history survives backend restarts) ----------

    def load(self) -> None:
        try:
            data = json.loads(STORE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        for m in data if isinstance(data, list) else []:
            if not isinstance(m, dict) or "mission_id" not in m:
                continue
            if m.get("state") not in FINAL_STATES and m.get("state") not in NEVER_SENT:
                m["state"] = "INTERRUPTED"
                m.setdefault("history", []).append({"state": "INTERRUPTED", "at": _now(), "detail":
                    "Ground station restarted during this mission; the vehicle may still be flying it. Check the vehicle."})
            self._missions[m["mission_id"]] = m

    def save(self) -> None:
        try:
            STORE.parent.mkdir(parents=True, exist_ok=True)
            tmp = STORE.with_suffix(".tmp")
            tmp.write_text(json.dumps(list(self._missions.values())), encoding="utf-8")
            os.replace(tmp, STORE)
        except OSError as exc:
            logger.error("Could not save mission history: %s", exc)

    def reject(self, reason: str) -> None:
        event_log.add("system", reason, "warning", "drone_link", source=self.source)

    def reset_vehicle_state(self) -> None:
        self.platform: Optional[str] = None
        self.vehicle_id: Optional[str] = None
        self.capabilities: List[str] = []
        self.components: Dict[str, str] = {}
        self.telemetry: Optional[Dict[str, Any]] = None
        self.trail: List[List[float]] = []
        self.map: Optional[Dict[str, Any]] = None
        self.detections: Dict[str, Dict[str, Any]] = {}
        self.observations: List[Dict[str, Any]] = []
        self.frame: Optional[Dict[str, Any]] = None
        self.last_seen: Optional[str] = None

    @property
    def connected(self) -> bool:
        return self._socket is not None

    @property
    def source(self) -> str:
        """Label for data coming over the link: 'sitl', 'hardware', or 'unknown' before hello."""
        return self.platform or "unknown"

    # ---------- mission store ----------

    def create_draft(self, task: str, plan: Dict[str, Any], errors: List[str]) -> Dict[str, Any]:
        environment = plan.get("environment") or "indoor"
        mission = {
            "schema": SCHEMA,
            "mission_id": str(uuid.uuid4()),
            "version": 1,
            "created_at": _now(),
            "expires_at": None,  # set on approval
            "frame": "map",
            "environment": environment,
            "task": task,
            "goal": plan.get("goal", ""),
            "steps": plan.get("steps", []),
            **{k: plan.get(k, []) for k in SPEC_LISTS},
            "return_requirement": plan.get("return_requirement", ""),
            "reasoning_summary": plan.get("reasoning_summary", ""),
            "limits": limits_for(environment),
            "state": "REJECTED" if errors else "DRAFT",
            "errors": errors,
            "history": [],
        }
        self._missions[mission["mission_id"]] = mission
        self._record(mission, mission["state"], "; ".join(errors) or "Awaiting operator approval")
        return mission

    def get(self, mission_id: str) -> Optional[Dict[str, Any]]:
        return self._missions.get(mission_id)

    def list(self, limit: int = 50) -> List[Dict[str, Any]]:
        return list(self._missions.values())[-limit:][::-1]

    def current(self) -> Optional[Dict[str, Any]]:
        """Most recent mission that has left the ground station and is not finished."""
        for m in reversed(list(self._missions.values())):
            if m["state"] not in FINAL_STATES and m["state"] not in NEVER_SENT:
                return m
        return None

    # ---------- ground -> vehicle ----------

    async def approve(self, mission_id: str) -> Dict[str, Any]:
        mission = self._require(mission_id)
        if mission["state"] != "DRAFT":
            raise ValueError(f"Mission is {mission['state']}, only DRAFT missions can be approved")
        if self.current():
            raise ValueError("Another mission is still running on the vehicle; cancel it first")
        created = datetime.fromisoformat(mission["created_at"].rstrip("Z"))
        if datetime.utcnow() - created > timedelta(seconds=settings.mission_ttl_sec):
            self._record(mission, "EXPIRED", "Draft too old; plan again")
            raise ValueError("Draft expired; plan the mission again")

        mission["expires_at"] = (datetime.utcnow() + timedelta(seconds=settings.mission_ttl_sec)).isoformat() + "Z"
        wire = {k: mission[k] for k in (
            "schema", "mission_id", "version", "created_at", "expires_at", "frame", "environment",
            "goal", "steps", "limits", "return_requirement", *SPEC_LISTS,
        )}
        await self._send({"type": "mission", "mission": wire})
        self._record(mission, "SENT", f"Approved by operator, sent to {self.source} vehicle, awaiting ACK")
        event_log.add("mission", f"Mission sent: {mission['goal']}", component="ground", mission_id=mission_id,
                      source=self.source)
        asyncio.create_task(self._ack_watchdog(mission_id))
        return mission

    async def cancel(self, mission_id: str) -> Dict[str, Any]:
        mission = self._require(mission_id)
        if mission["state"] in FINAL_STATES - {"ACK_TIMEOUT"}:  # vehicle may still hold a timed-out mission
            raise ValueError(f"Mission already {mission['state']}")
        detail = "Cancelled by operator"
        if mission["state"] != "DRAFT":
            if self.connected:
                await self._send({"type": "cancel", "mission_id": mission_id})
            else:
                # Never leave the operator stuck behind a mission they cannot reach; say so plainly.
                detail = "Cancelled here, but the vehicle is not connected: the cancel was NOT delivered. Check the vehicle."
                event_log.add("safety", detail, "warning", "ground", mission_id, self.source)
        self._record(mission, "CANCELLED", detail)
        await self._publish(mission)
        return mission

    async def request(self, action: str) -> None:
        if action not in REQUEST_ACTIONS:
            raise ValueError(f"Unsupported request '{action}' (allowed: {sorted(REQUEST_ACTIONS)})")
        await self._send({"type": "request", "action": action})
        await ws_manager.broadcast("drone_request", {"action": action, "at": _now()})

    async def _send(self, payload: Dict[str, Any]) -> None:
        if not settings.mission_signing_key:
            raise RuntimeError("MISSION_SIGNING_KEY is not set in backend/.env")
        if not self._socket:
            raise RuntimeError("Vehicle is not connected (start the mission executor next to Gazebo)")
        message = sign({**payload, "msg_id": str(uuid.uuid4()), "sent_at": _now()}, settings.mission_signing_key)
        await self._socket.send_json(message)

    async def _ack_watchdog(self, mission_id: str) -> None:
        await asyncio.sleep(settings.mission_ack_timeout_sec)
        mission = self._missions.get(mission_id)
        if mission and mission["state"] == "SENT":
            self._record(mission, "ACK_TIMEOUT", "Vehicle did not acknowledge the mission")
            await self._publish(mission)

    # ---------- vehicle -> ground ----------

    async def attach(self, websocket: WebSocket) -> None:
        if self._socket is not None:
            try:
                await self._socket.close(code=4000)
            except Exception:
                pass
        self.reset_vehicle_state()
        self._socket = websocket
        event_log.add("system", "Vehicle link connected", component="drone_link")
        await ws_manager.broadcast("drone_link", {"connected": True})

    async def detach(self, websocket: WebSocket) -> None:
        if self._socket is websocket:
            self._socket = None
            event_log.add("system", "Vehicle link disconnected", "warning", "drone_link", source=self.source)
            running = self.current()
            if running:
                running["history"].append({"state": running["state"], "at": _now(),
                                           "detail": "Vehicle link lost during the mission"})
                self.save()
                await self._publish(running)
            self.platform = None
            self.components = {}
            await ws_manager.broadcast("drone_link", {"connected": False})

    async def handle(self, message: Dict[str, Any]) -> None:
        if not verify(message, settings.mission_signing_key):
            logger.warning("Dropped vehicle message with bad signature: %s", message.get("type"))
            event_log.add("system", f"Dropped unsigned/bad-signature message '{message.get('type')}'", "warning",
                          "drone_link")
            return
        kind = message.get("type")
        self.last_seen = _now()
        handler = getattr(self, f"_on_{kind}", None)
        if handler is None:
            event_log.add("system", f"Unknown message type '{kind}' ignored", "warning", "drone_link")
            return
        try:
            await handler(message)
        except (KeyError, TypeError, ValueError) as exc:
            event_log.add("system", f"Malformed '{kind}' message ignored: {exc}", "warning", "drone_link",
                          source=self.source)

    async def _on_hello(self, m: Dict[str, Any]) -> None:
        if m.get("platform") not in PLATFORMS:
            raise ValueError("platform must be 'sitl' or 'hardware'")
        self.platform = m["platform"]
        self.vehicle_id = str(m.get("vehicle_id", ""))[:64] or None
        self.capabilities = [str(s) for s in m.get("capabilities", [])][:64]
        event_log.add("system", f"Vehicle hello: {self.platform} {self.vehicle_id or ''} "
                      f"({len(self.capabilities)} capabilities)", component="drone_link", source=self.source)
        await ws_manager.broadcast("drone_link", {"connected": True, "platform": self.platform,
                                                  "vehicle_id": self.vehicle_id})

    async def _on_ack(self, m: Dict[str, Any]) -> None:
        mission = self._missions.get(str(m.get("mission_id")))
        if mission and mission["state"] in ("SENT", "ACK_TIMEOUT"):
            accepted = m.get("accepted") is True
            reason = str(m.get("reason") or ("Accepted by vehicle" if accepted else "Rejected"))
            self._record(mission, "ACKED" if accepted else "REJECTED_BY_DRONE", reason)
            event_log.add("mission", f"Vehicle {'accepted' if accepted else 'rejected'} mission: {reason}",
                          "info" if accepted else "error", "mission_executor", mission["mission_id"], self.source)
            await self._publish(mission)

    async def _on_mission_status(self, m: Dict[str, Any]) -> None:
        mission = self._missions.get(str(m.get("mission_id")))
        state = str(m.get("state", "")).upper()
        if not mission or state not in DRONE_STATES or mission["state"] in NEVER_SENT:
            return
        for key in ("active_step", "progress", "evidence"):
            if m.get(key) is not None:
                mission[key] = m[key]
        detail = str(m.get("detail") or "")
        changed = state != mission["state"]
        if changed or detail:
            self._record(mission, state, detail)
            if changed:
                event_log.add("mission", f"{state}: {detail}".rstrip(": "), "warning" if state in
                              ("SAFE_HOLD", "ABORTED", "REPLANNING") else "info", "mission_executor",
                              mission["mission_id"], self.source)
        await self._publish(mission)

    async def _on_telemetry(self, m: Dict[str, Any]) -> None:
        pose = m["pose"]
        t = {"pose": {k: float(pose.get(k, 0.0)) for k in ("x", "y", "z", "yaw")}, "received_at": self.last_seen}
        for key in ("velocity", "battery_pct", "armed", "in_air", "flight_mode", "localization", "home"):
            if key in m:
                t[key] = m[key]
        self.telemetry = t
        p = t["pose"]
        if not self.trail or abs(p["x"] - self.trail[-1][0]) + abs(p["y"] - self.trail[-1][1]) > 0.1:
            self.trail = (self.trail + [[p["x"], p["y"], p["z"]]])[-MAX_TRAIL:]
        await ws_manager.broadcast("telemetry", t)

    async def _on_map_update(self, m: Dict[str, Any]) -> None:
        grid = m["grid"]
        width, height = int(grid["width"]), int(grid["height"])
        if len(base64.b64decode(grid["data"])) != width * height:
            raise ValueError("grid.data length must equal width*height")
        self.map = {"grid": {"resolution_m": float(grid["resolution_m"]), "width": width, "height": height,
                             "origin": {"x": float(grid["origin"]["x"]), "y": float(grid["origin"]["y"])},
                             "data": grid["data"]},
                    "path": m.get("path", []), "frontiers": m.get("frontiers", []),
                    "received_at": self.last_seen}
        await ws_manager.broadcast("map_update", {"received_at": self.last_seen})

    async def _on_detection(self, m: Dict[str, Any]) -> None:
        det_id = str(m["id"])[:32]
        target = str(m["target"])[:80]
        if det_id not in self.detections and len(self.detections) >= MAX_DETECTIONS:
            raise ValueError(f"more than {MAX_DETECTIONS} detections; new ids are ignored")
        pos = m.get("position") or {}
        rec = self.detections.setdefault(det_id, {"id": det_id, "verification": "unverified", "track": [],
                                                  "first_seen": self.last_seen})
        rec.update({"target": target, "label": str(m.get("label", target))[:80],
                    "confidence": float(m["confidence"]), "state": str(m.get("state", "potential")),
                    "position": {k: float(pos[k]) for k in ("x", "y", "z") if k in pos},
                    "position_sigma_m": m.get("position_sigma_m"), "last_seen": self.last_seen,
                    "source": self.source})
        thumb = m.get("thumbnail_jpeg")
        if thumb:
            if not isinstance(thumb, str) or len(thumb) > MAX_FRAME_BYTES or not B64.match(thumb):
                raise ValueError("thumbnail_jpeg must be base64 and under 600 KB")
            rec["thumbnail_jpeg"] = thumb
        rec["track"] = (rec["track"] + [{"at": self.last_seen, "confidence": rec["confidence"], **rec["position"]}])[-200:]
        if len(rec["track"]) == 1:
            event_log.add("detection", f"New {target} candidate {det_id} (confidence {rec['confidence']:.2f})",
                          "warning", "detector", self._mission_id(), self.source, {"detection_id": det_id})
        await ws_manager.broadcast("detection", {k: v for k, v in rec.items() if k != "thumbnail_jpeg"})

    async def _on_camera_frame(self, m: Dict[str, Any]) -> None:
        jpeg = m["jpeg"]
        if not isinstance(jpeg, str) or not B64.match(jpeg):
            raise ValueError("jpeg must be base64")
        if len(jpeg) > MAX_FRAME_BYTES:
            raise ValueError("camera frame too large; downscale or lower JPEG quality")
        self.frame = {"jpeg": jpeg, "width": m.get("width"), "height": m.get("height"),
                      "boxes": m.get("boxes", []), "received_at": self.last_seen}
        await ws_manager.broadcast("camera_frame", {"received_at": self.last_seen})

    async def _on_observation(self, m: Dict[str, Any]) -> None:
        if not isinstance(m.get("observation"), dict):
            raise ValueError("observation must be an object")
        # Advisory only: shown to the operator, never turned into a command.
        obs = {"id": f"OBS-{len(self.observations) + 1:04d}", "structured": m["observation"],
               "summary": str(m.get("summary", ""))[:500], "model": str(m.get("model", ""))[:64],
               "latency_ms": m.get("latency_ms"), "confidence": m.get("confidence"),
               "received_at": self.last_seen, "source": self.source}
        self.observations = (self.observations + [obs])[-500:]
        event_log.add("vlm", obs["summary"] or json.dumps(m["observation"])[:200], component="vlm",
                      mission_id=self._mission_id(), source=self.source, data={"observation_id": obs["id"]})
        await ws_manager.broadcast("observation", obs)

    # Older executors sent this name; keep accepting it.
    _on_vlm_observation = _on_observation

    async def _on_system_status(self, m: Dict[str, Any]) -> None:
        self.components = {str(k): str(v) for k, v in m["components"].items()}

    async def _on_log(self, m: Dict[str, Any]) -> None:
        event_log.add(str(m.get("category", "system")), str(m["message"])[:500], str(m.get("severity", "info")),
                      str(m.get("component", "vehicle"))[:40], self._mission_id(), self.source)

    async def _on_fault(self, m: Dict[str, Any]) -> None:
        text = str(m.get("message", "Unknown fault"))
        event_log.add("safety", f"Vehicle fault: {text}", "critical", str(m.get("component", "vehicle")),
                      self._mission_id(), self.source, {"action": m.get("action")})
        await ws_manager.send_alert(alert_type="drone_fault", severity="critical", title="Vehicle fault",
                                    description=text, metadata={"action": m.get("action")})

    # ---------- operator-owned detection state ----------

    def verify_detection(self, det_id: str, verdict: str) -> Dict[str, Any]:
        if det_id not in self.detections:
            raise KeyError("Unknown detection")
        if verdict not in ("verified", "rejected", "unverified"):
            raise ValueError("verdict must be verified, rejected or unverified")
        self.detections[det_id]["verification"] = verdict
        return self.detections[det_id]

    # ---------- helpers ----------

    def _mission_id(self) -> Optional[str]:
        m = self.current()
        return m["mission_id"] if m else None

    def _require(self, mission_id: str) -> Dict[str, Any]:
        mission = self._missions.get(mission_id)
        if not mission:
            raise KeyError("Unknown mission")
        return mission

    def _record(self, mission: Dict[str, Any], state: str, detail: str) -> None:
        mission["state"] = state
        mission["history"] = (mission["history"] + [{"state": state, "detail": detail, "at": _now()}])[-200:]
        if len(self._missions) > MAX_MISSIONS:
            for old in [k for k, v in self._missions.items() if v["state"] in FINAL_STATES | NEVER_SENT][:50]:
                del self._missions[old]
        self.save()

    async def _publish(self, mission: Dict[str, Any]) -> None:
        await ws_manager.broadcast("mission_update", mission)


drone_link = DroneLink()
