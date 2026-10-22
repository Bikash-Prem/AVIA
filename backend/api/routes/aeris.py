"""
AERIS command-center API: system status, map, camera, observations, detections,
skills, logs and operator auth.

Everything here is data the connected vehicle sent over the link (PX4 SITL + Gazebo
today, the real drone later). Payloads carry "source": "sitl" | "hardware" | "unknown".
"""

import asyncio
import csv
import io
import json
import socket
import time
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import Response
from pydantic import BaseModel, Field

from api.auth import check_token, require_operator
from api.routes.missions import MissionRef, _http, airborne, approve_mission, capabilities
from config.settings import settings
from services.drone_link import drone_link
from services.event_log import CATEGORIES, SEVERITIES, event_log
from services.mission_validator import validate_mission
from services.skill_catalog import get_skill, skill_list

router = APIRouter(prefix="/api", tags=["aeris"])

COMPONENTS = [
    ("ros2", "ROS 2"), ("px4", "PX4"), ("gazebo", "Gazebo"), ("camera", "Camera"), ("vlm", "VLM"),
    ("detector", "Target detector"), ("llm", "Ground LLM (Gemma 4)"), ("slam", "SLAM / localization"),
    ("planner", "Navigation planner"), ("safety_supervisor", "Safety supervisor"),
]
_llm_cache: Dict[str, Any] = {"at": 0.0, "value": None}


async def llm_health() -> Dict[str, str]:
    """Cached result of the real Ollama check; refreshed in the background so status stays fast."""
    if time.monotonic() - _llm_cache["at"] > 10 and not _llm_cache.get("busy"):
        _llm_cache["busy"] = True
        asyncio.create_task(_check_llm())
    return _llm_cache["value"] or {"state": "unknown", "detail": "Checking Ollama…"}


async def _check_llm() -> None:
    """Real check: is Ollama reachable and is the configured Gemma model pulled?"""
    import requests

    try:
        r = await asyncio.to_thread(requests.get, f"{settings.ollama_base_url}/api/tags", timeout=2)
        names = [m.get("name", "") for m in r.json().get("models", [])]
        if settings.ollama_model in names or f"{settings.ollama_model}:latest" in names:
            value = {"state": "ok", "detail": f"{settings.ollama_model} ready on Ollama"}
        else:
            value = {"state": "degraded", "detail": f"Ollama up but {settings.ollama_model} not pulled"}
    except Exception as exc:
        value = {"state": "failed", "detail": f"Ollama unreachable: {type(exc).__name__}"}
    _llm_cache.update(at=time.monotonic(), value=value, busy=False)


# ------------------------------------------------------------------ system

@router.get("/health")
async def health():
    return {"status": "ok"}


@router.get("/system/status")
async def system_status():
    llm = await llm_health()
    comps = []
    for key, name in COMPONENTS:
        if key == "llm":
            comps.append({"key": key, "name": name, **llm})
            continue
        if key == "gazebo" and drone_link.platform == "hardware":
            continue
        reported = drone_link.components.get(key)
        detail = "Reported by vehicle" if reported else (
            "No report from vehicle" if drone_link.connected else "Vehicle not connected")
        comps.append({"key": key, "name": name, "state": reported or "unknown", "detail": detail})
    mission = drone_link.current()
    return {
        "link": {"connected": drone_link.connected, "platform": drone_link.platform,
                 "vehicle_id": drone_link.vehicle_id, "last_seen": drone_link.last_seen,
                 "capabilities": drone_link.capabilities},
        "components": comps,
        "mission_state": (mission or {}).get("state", "IDLE"),
        "mission_id": (mission or {}).get("mission_id"),
        "mission": mission,
        "telemetry": drone_link.telemetry,
        "detections": len(drone_link.detections),
        "operator_auth_configured": bool(settings.operator_token),
    }


@router.get("/system/config")
async def system_config():
    """Sanitized configuration: secrets are reported only as set / not set."""
    return {
        "llm": {"base_url": settings.ollama_base_url, "model": settings.ollama_model,
                "timeout_s": settings.ollama_timeout, "max_tokens": settings.llm_max_tokens},
        "mission_limits": {
            "indoor": {"max_altitude_m": settings.mission_max_altitude_m,
                       "geofence_radius_m": settings.mission_geofence_radius_m},
            "outdoor": {"max_altitude_m": settings.outdoor_max_altitude_m,
                        "geofence_radius_m": settings.outdoor_geofence_radius_m},
            "min_altitude_m": settings.mission_min_altitude_m, "max_steps": settings.mission_max_steps,
            "ttl_s": settings.mission_ttl_sec, "ack_timeout_s": settings.mission_ack_timeout_sec,
            "plan_min_interval_s": settings.plan_min_interval_sec},
        "security": {"mission_signing_key": bool(settings.mission_signing_key),
                     "drone_link_token": bool(settings.drone_link_token),
                     "operator_token": bool(settings.operator_token),
                     "allow_direct_control": settings.allow_direct_control},
        "failsafe": {
            "emergency_button": "Sends an abort request; the vehicle's safety supervisor runs its configured failsafe.",
            "configured_behavior": "Defined by the vehicle's onboard failsafe policy (reported by the executor team)",
            "limits": "Cannot override flight-controller, power or hardware failures. On real hardware, the RC "
                      "transmitter kill switch is the hardware-level stop.",
        },
        "server": {"host": settings.host, "port": settings.port, "lan_addresses": _lan_addresses()},
    }


def _lan_addresses():
    """IPv4 addresses of this machine, so the vehicle team knows which URL to use."""
    try:
        addrs = socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        return []
    return sorted(a for a in set(addrs) if not a.startswith("127."))


class TokenCheck(BaseModel):
    token: str = Field(..., max_length=200)


@router.post("/auth/check")
async def auth_check(body: TokenCheck, request: Request):
    if not settings.operator_token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "OPERATOR_TOKEN is not configured on the backend")
    if not check_token(body.token, request.client.host if request.client else "?"):
        event_log.audit("unknown", "sign in", "", "refused: bad token")
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid operator token")
    event_log.audit("operator", "sign in")
    return {"ok": True, "role": "operator"}


# ------------------------------------------------------------------ vehicle data

@router.get("/map/current")
async def map_current():
    return {"source": drone_link.source, "connected": drone_link.connected, "map": drone_link.map,
            "trail": drone_link.trail[-2000:], "telemetry": drone_link.telemetry,
            "detections": [{k: v for k, v in d.items() if k not in ("thumbnail_jpeg", "track")}
                           for d in drone_link.detections.values()]}


@router.get("/map/export")
async def map_export():
    data = await map_current()
    return Response(json.dumps(data, indent=1), media_type="application/json",
                    headers={"Content-Disposition": "attachment; filename=aeris-map.json"})


@router.get("/camera/latest")
async def camera_latest():
    return {"source": drone_link.source, "frame": drone_link.frame}


@router.get("/perception/observations")
async def observations(limit: int = 100):
    return {"source": drone_link.source, "observations": drone_link.observations[-limit:][::-1]}


@router.get("/detections")
async def detections(target: Optional[str] = None):
    items = [d for d in drone_link.detections.values() if not target or d["target"] == target]
    return {"source": drone_link.source, "targets": sorted({d["target"] for d in drone_link.detections.values()}),
            "detections": sorted(items, key=lambda d: d["first_seen"])}


class Verdict(BaseModel):
    verdict: str = Field(..., pattern="^(verified|rejected|unverified)$")


@router.post("/detections/{det_id}/verify")
async def verify_detection(det_id: str, body: Verdict, actor: str = Depends(require_operator)):
    try:
        det = drone_link.verify_detection(det_id, body.verdict)
    except Exception as exc:
        raise _http(exc)
    event_log.add("detection", f"Operator marked {det_id} ({det['target']}) as {body.verdict}", component="operator")
    event_log.audit(actor, "verify detection", det_id, verdict=body.verdict)
    return det


# ------------------------------------------------------------------ skills

@router.get("/skills")
async def skills():
    return {"vehicle_connected": drone_link.connected, "vehicle_capabilities": capabilities(),
            "skills": skill_list(capabilities())}


class SkillExec(BaseModel):
    skill: str = Field(..., max_length=60)
    params: Dict[str, Any] = {}


@router.post("/skills/execute")
async def execute_skill(body: SkillExec, actor: str = Depends(require_operator)):
    """Run one skill as a validated one-step mission (audited, re-validated on the vehicle)."""
    try:
        skill = get_skill(body.skill, capabilities())
    except KeyError as exc:
        raise _http(exc)
    if not skill["eligible"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            f"Skill '{body.skill}' is not supported by the connected vehicle")
    plan = {"goal": f"Execute skill {skill['name']}", "steps": [{"skill": skill["name"], "params": body.params}],
            "reasoning_summary": "Single-skill execution requested from the skill registry."}
    errors = validate_mission(plan, start_airborne=airborne(), vehicle_capabilities=capabilities())
    if errors:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "; ".join(errors))
    mission = drone_link.create_draft(f"Skill: {skill['name']}", plan, [])
    return await approve_mission(MissionRef(mission_id=mission["mission_id"]), actor)


# ------------------------------------------------------------------ logs

@router.get("/logs")
async def logs(mission_id: Optional[str] = None, category: Optional[str] = None, severity: Optional[str] = None,
               component: Optional[str] = None, since: Optional[str] = None, until: Optional[str] = None,
               q: Optional[str] = None, limit: int = 500):
    events = event_log.query(mission_id, category, severity, component, since, until, q, min(limit, 5000))
    return {"categories": CATEGORIES, "severities": SEVERITIES, "events": events}


@router.get("/logs/export")
async def logs_export(format: str = "json", mission_id: Optional[str] = None, category: Optional[str] = None,
                      severity: Optional[str] = None, component: Optional[str] = None, q: Optional[str] = None,
                      since: Optional[str] = None, until: Optional[str] = None):
    events = event_log.query(mission_id, category, severity, component, since, until, q, 5000)
    if format == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["id", "timestamp", "source", "category", "severity", "component", "mission_id", "message"])
        for e in events:
            writer.writerow([e["id"], e["timestamp"], e["source"], e["category"], e["severity"], e["component"],
                             e["mission_id"] or "", e["message"]])
        return Response(buf.getvalue(), media_type="text/csv",
                        headers={"Content-Disposition": "attachment; filename=aeris-logs.csv"})
    return Response(json.dumps(events, indent=1), media_type="application/json",
                    headers={"Content-Disposition": "attachment; filename=aeris-logs.json"})
