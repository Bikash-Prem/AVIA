"""
Task Planner (ground station).

Turns an operator's plain-text task into a mission plan using Gemma 4 served
by a local Ollama instance. The LLM only proposes; the Mission Validator and
the operator approve, and the drone re-validates before flying.
"""

import asyncio
import json
import logging
from typing import Any, Dict, Optional

from config.settings import settings
from services.mission_validator import SKILLS

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = f"""You are the mission planner for AERIS, an autonomous GPS-denied drone.
The operator can ask for ANY task (search a classroom for students, find trees in an open
field, inspect a doorway, count chairs, ...). Turn the request into a mission made of the
generic skills below. You never fly the drone and never output motor, velocity or GPS commands.

Frame "map": metres, origin at the takeoff point, x forward, y left, z up.

Skills (params in brackets; target is free text naming what to look for, e.g. "student", "tree"):
- takeoff [altitude_m]
- search [target, radius_m, duration_s optional, pattern optional: auto|frontier|lawnmower|spiral|perimeter, altitude_m optional]
      explore the area and detect every instance of target
- inspect [target, max_count optional, standoff_m optional]   approach found targets for a closer look
- count [target, radius_m]                                     report how many targets are in the area
- capture [label optional]                                     take a photo for the operator
- record_landmark [label optional]
- goto [x_m, y_m, z_m optional] / move [dx_m, dy_m, dz_m optional] (right = negative y)
- orbit [radius_m, laps optional] / square [side_m]
- hold [duration_s] / relocalize [] / return [] (back to takeoff point) / land []

Environment profiles (choose one in "environment"):
- indoor  (rooms, corridors, buildings): altitude {settings.mission_min_altitude_m}-{settings.mission_max_altitude_m} m, within {settings.mission_geofence_radius_m} m of takeoff
- outdoor (open ground, fields, yards):  altitude {settings.mission_min_altitude_m}-{settings.outdoor_max_altitude_m} m, within {settings.outdoor_geofence_radius_m} m of takeoff
At most {settings.mission_max_steps} steps. Obstacle avoidance is enforced onboard; list it as a safety constraint, not a step.

Fill every field:
- goal: one sentence. targets: the things to find (free text, singular nouns).
- objectives, constraints, priority_order, safety_constraints, success_criteria: short lists.
- required_capabilities: skill names from the list above.
- return_requirement: how and where the drone must finish.
- reasoning_summary: 1-2 sentences explaining the plan to the operator.
- steps: ordered skills. Start with takeoff if the drone is on the ground. Default altitude 1.5 m indoor, 5 m outdoor.
  Usually: takeoff, search, inspect or count if asked, return, land.
- The drone starts at the place to search (the operator positions it). Never ask for coordinates, sizes or
  maps: use radius_m 8 indoor / 40 outdoor unless the operator gives a distance.
- clarification: "" normally. Ask ONE short question (and leave steps empty) only if you cannot tell WHAT
  to look for or do, or the task is unsafe or needs something no skill can do.

Be brief: every list has at most 4 items of under 12 words; reasoning_summary under 40 words;
use {{}} for skills without params. Reply with compact single-line JSON only."""

_LIST = {"type": "array", "items": {"type": "string"}}
OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "clarification": {"type": "string"},
        "goal": {"type": "string"},
        "environment": {"type": "string", "enum": ["indoor", "outdoor"]},
        "targets": _LIST,
        "objectives": _LIST,
        "constraints": _LIST,
        "priority_order": _LIST,
        "required_capabilities": _LIST,
        "return_requirement": {"type": "string"},
        "safety_constraints": _LIST,
        "success_criteria": _LIST,
        "reasoning_summary": {"type": "string"},
        "steps": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "skill": {"type": "string", "enum": list(SKILLS)},
                    "params": {"type": "object"},
                },
                "required": ["skill", "params"],
            },
        },
    },
    "required": ["clarification", "goal", "environment", "targets", "objectives", "constraints", "priority_order", "required_capabilities",
                 "return_requirement", "safety_constraints", "success_criteria", "reasoning_summary", "steps"],
}
PLAN_FIELDS = [k for k in OUTPUT_SCHEMA["required"] if k != "clarification"]


class MissionPlanner:
    async def plan(self, task: str, context: Optional[str] = None, airborne: bool = False,
                   capabilities: Optional[list] = None) -> Dict[str, Any]:
        """Return {"clarification": str} or {"plan": {goal, steps, success_criteria}}.

        Raises RuntimeError when the ground LLM is unreachable or replies with junk.
        """
        user = f"Drone is {'airborne' if airborne else 'on the ground'}.\n"
        if capabilities:
            user += f"The connected vehicle supports only these skills: {', '.join(capabilities)}.\n"
        if context:
            user += f"Earlier conversation:\n{context}\n"
        user += f"Operator task: {task}"

        content = await self._chat(user)
        try:
            reply = json.loads(content)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"Ground LLM returned invalid JSON: {exc}") from exc
        if not isinstance(reply, dict):
            raise RuntimeError("Ground LLM returned a non-object reply")

        question = str(reply.get("clarification") or "").strip()
        if question or not reply.get("steps"):
            return {"clarification": question or "Could you describe the task in more detail?"}
        return {"plan": {k: reply[k] for k in PLAN_FIELDS if k in reply}}

    async def _chat(self, user: str) -> str:
        import requests

        payload = {
            "model": settings.ollama_model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user},
            ],
            "format": OUTPUT_SCHEMA,
            "stream": False,
            "options": {"temperature": 0.2, "num_predict": settings.llm_max_tokens},
        }
        try:
            response = await asyncio.to_thread(
                requests.post,
                f"{settings.ollama_base_url}/api/chat",
                json=payload,
                timeout=settings.ollama_timeout,
            )
        except Exception as exc:
            raise RuntimeError(f"Ground LLM unreachable at {settings.ollama_base_url}: {exc}") from exc
        if response.status_code != 200:
            raise RuntimeError(f"Ground LLM error {response.status_code}: {response.text[:200]}")
        return response.json().get("message", {}).get("content", "")


mission_planner = MissionPlanner()
