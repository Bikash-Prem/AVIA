"""
Mission Validator (ground station).

Checks an LLM-produced mission against the generic skill catalog, parameter types and
hard vehicle limits before an operator may approve it. Missions are open-ended: the
*what* (target to search for, e.g. "student", "tree", "red backpack") is free text; the
*how* is limited to the typed skills below. The vehicle re-validates; this is the first
gate, not the only one.

Frame: "map" = local frame fixed at the takeoff point, metres, x forward, y left, z up
(ROS REP-103). No GPS fields are accepted.
"""

import math
from typing import Any, Dict, List, Optional

from config.settings import settings

# skill -> {param: (required, min, max)}; numbers unless listed in TEXT_PARAMS / ENUM_PARAMS
SKILLS: Dict[str, Dict[str, tuple]] = {
    "takeoff": {"altitude_m": (True, 0.3, None)},
    "move": {"dx_m": (True, None, None), "dy_m": (True, None, None), "dz_m": (False, None, None)},
    "goto": {"x_m": (True, None, None), "y_m": (True, None, None), "z_m": (False, None, None)},
    "search": {"target": (True, None, None), "radius_m": (True, 0.5, None), "duration_s": (False, 5, 1800),
               "pattern": (False, None, None), "altitude_m": (False, None, None)},
    "inspect": {"target": (True, None, None), "max_count": (False, 1, 50), "standoff_m": (False, 0.5, 10)},
    "count": {"target": (True, None, None), "radius_m": (True, 0.5, None)},
    "capture": {"label": (False, None, None)},
    "record_landmark": {"label": (False, None, None)},
    "orbit": {"radius_m": (True, 0.5, None), "laps": (False, 1, 5)},
    "square": {"side_m": (True, 0.5, None)},
    "hold": {"duration_s": (True, 0, 300)},
    "relocalize": {},
    "return": {},
    "land": {},
}
TEXT_PARAMS = {"target", "label"}
ENUM_PARAMS = {"pattern": {"auto", "frontier", "lawnmower", "spiral", "perimeter"}}
LIST_FIELDS = ("targets", "success_criteria", "objectives", "constraints", "priority_order",
               "required_capabilities", "safety_constraints")
TEXT_FIELDS = ("return_requirement", "reasoning_summary")
ENVIRONMENTS = {"indoor", "outdoor"}
MISSION_KEYS = {"goal", "steps", "environment", *LIST_FIELDS, *TEXT_FIELDS}


def _limits(environment: str):
    if environment == "outdoor":
        return settings.outdoor_max_altitude_m, settings.outdoor_geofence_radius_m
    return settings.mission_max_altitude_m, settings.mission_geofence_radius_m


def validate_mission(plan: Dict[str, Any], start_airborne: bool = False,
                     vehicle_capabilities: Optional[List[str]] = None) -> List[str]:
    """Return a list of human-readable errors; empty list means valid.

    vehicle_capabilities: skills the connected vehicle reported in its hello message; when
    given, steps using any other skill are rejected (the vehicle could not run them).

    shortcut: the dry-run assumes the mission starts at the takeoff origin, because the
    ground has no live map-frame pose at plan time; the vehicle re-validates with its real pose.
    """
    errors: List[str] = []
    if not isinstance(plan, dict):
        return ["Mission must be a JSON object"]

    extra = set(plan) - MISSION_KEYS
    if extra:
        errors.append(f"Unknown mission fields: {sorted(extra)}")
    if not isinstance(plan.get("goal"), str) or not plan["goal"].strip():
        errors.append("Mission needs a non-empty 'goal'")
    environment = plan.get("environment", "indoor")
    if environment not in ENVIRONMENTS:
        errors.append(f"'environment' must be one of {sorted(ENVIRONMENTS)}")
        environment = "indoor"
    max_alt, geofence = _limits(environment)
    for name in LIST_FIELDS:
        value = plan.get(name, [])
        if not isinstance(value, list) or not all(isinstance(c, str) and len(c) <= 300 for c in value):
            errors.append(f"'{name}' must be a list of short strings")
    for name in TEXT_FIELDS:
        if not isinstance(plan.get(name, ""), str) or len(plan.get(name, "")) > 600:
            errors.append(f"'{name}' must be a short string")
    gaps = [c for c in plan.get("required_capabilities", []) if isinstance(c, str) and c not in SKILLS]
    if gaps:
        errors.append(f"Capability gap: no skill for {gaps}")

    steps = plan.get("steps")
    if not isinstance(steps, list) or not steps:
        return errors + ["Mission needs at least one step"]
    if len(steps) > settings.mission_max_steps:
        errors.append(f"Too many steps ({len(steps)} > {settings.mission_max_steps})")

    # Dry-run the steps in the map frame to check altitude and geofence.
    x = y = 0.0
    airborne = start_airborne
    z = settings.mission_min_altitude_m if airborne else 0.0
    for i, step in enumerate(steps, 1):
        where = f"Step {i}"
        if not isinstance(step, dict) or set(step) - {"skill", "params"}:
            errors.append(f"{where}: must be {{'skill': ..., 'params': {{...}}}}")
            continue
        skill = step.get("skill")
        params = step.get("params") or {}
        if skill not in SKILLS:
            errors.append(f"{where}: skill '{skill}' is not allowed (allowed: {', '.join(SKILLS)})")
            continue
        if vehicle_capabilities is not None and skill not in vehicle_capabilities:
            errors.append(f"{where}: the connected vehicle does not support '{skill}'")
        if not isinstance(params, dict):
            errors.append(f"{where}: params must be an object")
            continue
        spec = SKILLS[skill]
        unknown = set(params) - set(spec)
        if unknown:
            errors.append(f"{where} ({skill}): unknown params {sorted(unknown)}")
        bad = False
        for name, (required, lo, hi) in spec.items():
            if name not in params:
                if required:
                    errors.append(f"{where} ({skill}): missing '{name}'")
                    bad = True
                continue
            value = params[name]
            if name in TEXT_PARAMS:
                if not isinstance(value, str) or not value.strip() or len(value) > 80:
                    errors.append(f"{where} ({skill}): '{name}' must be a short non-empty string")
                    bad = True
                continue
            if name in ENUM_PARAMS:
                if value not in ENUM_PARAMS[name]:
                    errors.append(f"{where} ({skill}): '{name}' must be one of {sorted(ENUM_PARAMS[name])}")
                continue
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                errors.append(f"{where} ({skill}): '{name}' must be a number")
                bad = True
                continue
            if (lo is not None and value < lo) or (hi is not None and value > hi):
                errors.append(f"{where} ({skill}): '{name}'={value} outside [{lo}, {hi}]")
        if bad:
            continue

        if skill != "takeoff" and not airborne and skill not in ("land", "return"):
            errors.append(f"{where} ({skill}): drone must take off first")
        reach = 0.0
        if skill == "takeoff":
            z, airborne = float(params["altitude_m"]), True
        elif skill == "move":
            x += params["dx_m"]
            y += params["dy_m"]
            z += params.get("dz_m", 0.0)
        elif skill == "goto":
            x, y = float(params["x_m"]), float(params["y_m"])
            z = float(params.get("z_m", z))
        elif skill in ("search", "count"):
            reach = float(params["radius_m"])
            if "altitude_m" in params:
                z = float(params["altitude_m"])
        elif skill == "square":
            reach = params["side_m"] * math.sqrt(2)  # square from current point, worst corner
        elif skill == "orbit":
            reach = params["radius_m"] * 2
        elif skill == "return":
            x = y = 0.0
        elif skill == "land":
            z, airborne = 0.0, False

        if airborne and not (settings.mission_min_altitude_m <= z <= max_alt):
            errors.append(f"{where} ({skill}): altitude {z:.1f} m outside "
                          f"[{settings.mission_min_altitude_m}, {max_alt}] m ({environment} limits)")
        if math.hypot(x, y) + reach > geofence:
            errors.append(f"{where} ({skill}): leaves the {geofence} m {environment} geofence around takeoff")

    return errors
