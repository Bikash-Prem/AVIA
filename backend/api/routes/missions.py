"""
Mission API: plain-text task -> Gemma 4 plan -> validation -> operator approval -> vehicle.

The vehicle is whatever is connected to /ws/drone: the team's mission executor next to
PX4 SITL + Gazebo today, the real drone later. The website never flies anything itself.
"""

import asyncio
import json
import time
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import Response
from pydantic import BaseModel, Field

from api.auth import require_operator
from config.settings import settings
from llm.mission_planner import mission_planner
from services.drone_link import drone_link
from services.event_log import event_log
from services.mission_validator import validate_mission

router = APIRouter(prefix="/api", tags=["missions"])

_last_plan_at = 0.0
_planning = asyncio.Lock()  # the CPU-bound local LLM can only usefully run one plan at a time


class PlanRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=1000)
    context: Optional[str] = Field(None, max_length=4000)  # earlier task + clarification Q/A


class MissionRef(BaseModel):
    mission_id: str = Field(..., min_length=1, max_length=64)


class DroneRequest(BaseModel):
    action: str = Field(..., max_length=20)


class TakeoffRequest(BaseModel):
    altitude_m: float = Field(1.5, ge=0.3, le=30)
    environment: Literal["indoor", "outdoor"] = "indoor"


def airborne() -> bool:
    t = drone_link.telemetry
    return bool(drone_link.connected and t and t.get("in_air"))


def capabilities() -> Optional[list]:
    """Skills the connected vehicle declared in its hello; None when unknown (not connected yet)."""
    return drone_link.capabilities or None


@router.post("/missions/plan")
async def plan_mission(request: PlanRequest, actor: str = Depends(require_operator)):
    """Ask the ground LLM for a mission. Returns a clarification question or a validated draft."""
    global _last_plan_at
    if _planning.locked():
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            "Another mission is being planned right now; wait for it to finish")
    # shortcut: one global limiter for a single-operator ground station; per-user limits need accounts
    if time.monotonic() - _last_plan_at < settings.plan_min_interval_sec:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Planning too fast; wait a moment")
    _last_plan_at = time.monotonic()

    text = request.text.strip()
    if not text:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Type what the drone should do")
    in_air = airborne()
    event_log.add("llm", f"Plan request to {settings.ollama_model}: {text[:200]}", component="ground_llm")
    started = time.monotonic()
    async with _planning:
        try:
            result = await mission_planner.plan(text, request.context, in_air, capabilities())
        except RuntimeError as exc:
            event_log.add("llm", f"Ground LLM failed: {exc}", "error", "ground_llm")
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc))
    ms = int((time.monotonic() - started) * 1000)
    event_log.add("latency", f"Ground LLM planning took {ms / 1000:.0f} s", "info", "ground_llm",
                  data={"latency_ms": ms})

    if "clarification" in result:
        event_log.add("llm", f"Planner asked for clarification: {result['clarification']}", component="ground_llm")
        return {"status": "needs_clarification", "question": result["clarification"]}

    errors = validate_mission(result["plan"], start_airborne=in_air, vehicle_capabilities=capabilities())
    mission = drone_link.create_draft(text, result["plan"], errors)
    event_log.add("llm", ("Validated mission draft" if not errors else "Mission draft failed validation: "
                          + "; ".join(errors)), "info" if not errors else "warning", "mission_validator",
                  mission["mission_id"], data={"steps": mission["steps"]})
    return {"status": "invalid" if errors else "draft", "mission": mission}


@router.get("/missions")
async def list_missions(limit: int = 50):
    return {"missions": drone_link.list(limit)}


@router.get("/missions/export")
async def export_missions():
    return Response(json.dumps(drone_link.list(500), indent=1), media_type="application/json",
                    headers={"Content-Disposition": "attachment; filename=aeris-missions.json"})


@router.get("/missions/current")
async def current_mission():
    return {"mission": drone_link.current()}


@router.get("/missions/{mission_id}")
async def get_mission(mission_id: str):
    mission = drone_link.get(mission_id)
    if not mission:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown mission")
    return mission


@router.post("/missions/approve")
async def approve_mission(ref: MissionRef, actor: str = Depends(require_operator)):
    """Operator approval: sign the mission and send it to the connected vehicle."""
    try:
        mission = await drone_link.approve(ref.mission_id)
    except Exception as exc:
        event_log.audit(actor, "approve mission", ref.mission_id, f"refused: {exc}")
        raise _http(exc)
    event_log.audit(actor, "approve mission", ref.mission_id, platform=drone_link.source)
    return mission


@router.post("/missions/cancel")
async def cancel_mission(ref: MissionRef, actor: str = Depends(require_operator)):
    try:
        mission = await drone_link.cancel(ref.mission_id)
    except Exception as exc:
        event_log.audit(actor, "cancel mission", ref.mission_id, f"refused: {exc}")
        raise _http(exc)
    event_log.audit(actor, "cancel mission", ref.mission_id)
    return mission


@router.post("/drone/request")
async def drone_request(request: DroneRequest, actor: str = Depends(require_operator)):
    """hold / resume / return / abort / land / emergency. The vehicle's executor decides how."""
    action = request.action.lower()
    try:
        await drone_link.request("abort" if action == "emergency" else action)
    except Exception as exc:
        event_log.audit(actor, f"flight action {action}", "", f"refused: {exc}")
        raise _http(exc)
    event_log.audit(actor, f"flight action {action}", "", platform=drone_link.source)
    return {"status": "sent", "action": action}


@router.post("/flight/takeoff")
async def takeoff(request: TakeoffRequest, actor: str = Depends(require_operator)):
    """Takeoff is a one-step mission: validated, then approved by this authenticated request."""
    plan = {"goal": f"Take off to {request.altitude_m} m and hover",
            "environment": request.environment,
            "steps": [{"skill": "takeoff", "params": {"altitude_m": request.altitude_m}}],
            "success_criteria": [f"Hovering at {request.altitude_m} m"], "reasoning_summary": "Operator takeoff control."}
    errors = validate_mission(plan, start_airborne=airborne(), vehicle_capabilities=capabilities())
    if errors:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "; ".join(errors))
    mission = drone_link.create_draft("Takeoff (flight controls)", plan, [])
    return await approve_mission(MissionRef(mission_id=mission["mission_id"]), actor)


def _http(exc: Exception) -> HTTPException:
    if isinstance(exc, HTTPException):
        return exc
    if isinstance(exc, KeyError):
        return HTTPException(status.HTTP_404_NOT_FOUND, str(exc).strip("'"))
    if isinstance(exc, ValueError):
        return HTTPException(status.HTTP_409_CONFLICT, str(exc))
    if isinstance(exc, RuntimeError):
        return HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc))
    return HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, str(exc))
