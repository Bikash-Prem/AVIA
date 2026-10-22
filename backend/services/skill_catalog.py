"""
Ground-side skill catalog: the generic, target-agnostic skills a mission can use.

Skills say *how* to act; the *what* (target) is free text in the mission. Whether a skill
can actually run is decided by the connected vehicle, which lists its supported skills in
its hello message (see docs/drone-link-protocol.md).
"""

from typing import Dict, List, Optional

from services.mission_validator import SKILLS as PARAM_SPECS

CATALOG: List[Dict] = [
    {"name": "takeoff", "description": "Climb vertically to the requested altitude above the takeoff point.",
     "preconditions": ["landed", "localization valid"], "timeout_s": 30},
    {"name": "search", "description": "Explore an area and detect every instance of a free-text target "
                                      "(e.g. student, tree, backpack).",
     "preconditions": ["airborne", "localization valid"], "timeout_s": 1800},
    {"name": "inspect", "description": "Approach found targets at a safe standoff and capture close-range evidence.",
     "preconditions": ["airborne", "at least one detection of target"], "timeout_s": 600},
    {"name": "count", "description": "Report how many instances of a target are in an area.",
     "preconditions": ["airborne"], "timeout_s": 900},
    {"name": "capture", "description": "Take a photo and send it to the ground station.",
     "preconditions": ["camera available"], "timeout_s": 10},
    {"name": "record_landmark", "description": "Store the current pose as a named landmark in the map.",
     "preconditions": ["localization valid"], "timeout_s": 10},
    {"name": "goto", "description": "Fly to an absolute map-frame position (metres from takeoff).",
     "preconditions": ["airborne", "goal inside geofence"], "timeout_s": 180},
    {"name": "move", "description": "Fly a relative offset from the current position.",
     "preconditions": ["airborne"], "timeout_s": 120},
    {"name": "orbit", "description": "Circle around the current position.", "preconditions": ["airborne"],
     "timeout_s": 300},
    {"name": "square", "description": "Fly a square pattern from the current position.",
     "preconditions": ["airborne"], "timeout_s": 300},
    {"name": "hold", "description": "Hover in place for a fixed time.", "preconditions": ["airborne"],
     "timeout_s": 300},
    {"name": "relocalize", "description": "Hover and recover localization against the map.",
     "preconditions": [], "timeout_s": 30},
    {"name": "return", "description": "Fly back above the takeoff point by the shortest known safe route.",
     "preconditions": ["airborne"], "timeout_s": 600},
    {"name": "land", "description": "Descend and land at the current position.", "preconditions": ["airborne"],
     "timeout_s": 60},
]


def skill_list(vehicle_capabilities: Optional[List[str]]) -> List[Dict]:
    out = []
    for s in CATALOG:
        params = {k: ("required" if req else "optional") + (f", min {lo}" if lo is not None else "")
                  + (f", max {hi}" if hi is not None else "") for k, (req, lo, hi) in PARAM_SPECS[s["name"]].items()}
        supported = None if vehicle_capabilities is None else s["name"] in vehicle_capabilities
        out.append({**s, "params": params, "vehicle_supported": supported, "eligible": supported is True})
    return out


def get_skill(name: str, vehicle_capabilities: Optional[List[str]]) -> Dict:
    for s in skill_list(vehicle_capabilities):
        if s["name"] == name:
            return s
    raise KeyError(f"Unknown skill '{name}'")
