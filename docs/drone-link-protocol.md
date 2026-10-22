# AERIS ground ↔ vehicle link protocol (v2)

Written for the team building the **mission executor** that runs next to PX4 SITL + Gazebo
(and later on the real drone). The website and backend in this repository implement the
ground side; you implement the vehicle side.

## 1. Big picture

```
Operator ──► Website ──► Backend ──(Gemma 4)──► mission JSON ──► operator approves
                                                                   │ signed WebSocket
                                                                   ▼
                        Linux PC: your mission executor (ROS 2) ──► PX4 SITL ──► Gazebo
```

- Missions are **open-ended**. The operator can ask for anything ("search the classroom for
  students", "find the trees in the open ground", "count the chairs"). The *what* is a free-text
  `target`; the *how* is a fixed set of generic skills (§5). Your executor must not assume a
  particular target or environment.
- The website never sends motor, velocity or attitude commands. Only missions (skill lists) and
  high-level requests (hold, resume, return, abort, land).
- Your executor is responsible for flying safely: obstacle avoidance, limits, failsafes.

## 2. Connection

| Item | Value |
|---|---|
| URL | `ws://<ground-station-ip>:8000/ws/drone?token=<DRONE_LINK_TOKEN>` |
| Direction | **Vehicle connects to the ground** (works through NAT; reconnect with back-off 1 → 16 s) |
| Encoding | one JSON object per WebSocket text frame, UTF-8 |
| Auth | `token` query parameter must equal `DRONE_LINK_TOKEN` from `backend/.env`; wrong token → closed with code 4401 |
| Integrity | every message signed (§3); unsigned or badly signed messages are dropped and logged |
| One vehicle | a new connection replaces the previous one |

Both secrets (`DRONE_LINK_TOKEN`, `MISSION_SIGNING_KEY`) are in `backend/.env` on the ground
station. Get them from the ground-station owner over a private channel. Never commit them.

Ground-station checklist: `HOST=0.0.0.0` in `backend/.env`, Windows firewall allows inbound TCP 8000
on the private network, both machines on the same network.

## 3. Signing

```
sig = HMAC_SHA256(key = MISSION_SIGNING_KEY,
                  msg = json.dumps(message_without_sig, sort_keys=True, separators=(",", ":")))
      as lowercase hex
```

Python reference (identical to `backend/services/drone_link.py`):

```python
import hashlib, hmac, json
def sign(msg: dict, key: str) -> dict:
    body = json.dumps({k: v for k, v in msg.items() if k != "sig"}, sort_keys=True, separators=(",", ":"))
    return {**msg, "sig": hmac.new(key.encode(), body.encode(), hashlib.sha256).hexdigest()}
```

Note: `json.dumps` defaults to `ensure_ascii=True`; implementations in other languages must
produce the same bytes (escape non-ASCII as `\uXXXX`) or signatures will not match.

**Replay protection (your side):** every ground message has `msg_id` (UUID) and `sent_at`
(UTC ISO-8601, `Z`). Reject a repeated `msg_id`, a `sent_at` more than 5 s from your clock,
a mission whose `expires_at` has passed, and a `(mission_id, version)` you already executed.

## 4. Messages

### 4.1 Ground → vehicle

**`mission`** — an operator-approved mission. ACK it within **5 s** or the ground marks it `ACK_TIMEOUT`.

```json
{"type": "mission", "msg_id": "6b0e…", "sent_at": "2026-10-23T10:00:00.120Z",
 "mission": {
   "schema": "avinya.mission/2",
   "mission_id": "3f0c2b6e-8a1d-4f7e-9b52-0d7a1e5c9b11", "version": 1,
   "created_at": "2026-10-23T09:58:10Z", "expires_at": "2026-10-23T10:05:00Z",
   "frame": "map", "environment": "indoor",
   "goal": "Search the classroom for students and return.",
   "targets": ["student"],
   "limits": {"max_altitude_m": 3.0, "min_altitude_m": 0.3, "geofence_radius_m": 15.0},
   "steps": [
     {"skill": "takeoff", "params": {"altitude_m": 1.5}},
     {"skill": "search",  "params": {"target": "student", "radius_m": 8, "pattern": "auto"}},
     {"skill": "inspect", "params": {"target": "student", "max_count": 10}},
     {"skill": "return",  "params": {}},
     {"skill": "land",    "params": {}}],
   "objectives": ["…"], "constraints": ["…"], "priority_order": ["…"],
   "required_capabilities": ["takeoff", "search", "inspect", "return", "land"],
   "safety_constraints": ["…"], "success_criteria": ["…"],
   "return_requirement": "Return to the takeoff point and land"},
 "sig": "…"}
```

**`cancel`** — `{"type":"cancel","msg_id","sent_at","mission_id","sig"}`. Stop the mission; your failsafe policy decides how (hold then land, or return).

**`request`** — `{"type":"request","msg_id","sent_at","action":"hold|resume|return|abort|land","sig"}`. `abort` is also what the website's **Emergency** button sends.

### 4.2 Vehicle → ground

All of these need a `sig`; `msg_id`/`sent_at` are optional from the vehicle side.

| type | When | Required fields | Optional fields |
|---|---|---|---|
| `hello` | right after connecting | `platform`: `"sitl"` or `"hardware"` | `vehicle_id`, `capabilities`: list of skill names you support |
| `ack` | ≤ 5 s after `mission` | `mission_id`, `accepted` (bool) | `reason` (shown to operator if rejected) |
| `mission_status` | on every state change, and ≥ 1 Hz while executing | `mission_id`, `state` | `active_step` (0-based index into `steps`), `progress` (0–1), `detail`, `evidence` (object, on COMPLETE/ABORTED) |
| `telemetry` | 2–10 Hz | `pose`: `{x, y, z, yaw}` in `map` (m, rad) | `velocity` `{vx,vy,vz}`, `battery_pct`, `armed`, `in_air`, `flight_mode`, `localization` `{confidence 0–1, sigma_m}` |
| `map_update` | 0.5–1 Hz | `grid`: `{resolution_m, width, height, origin{x,y}, data}` | `path` (list of `[x,y]` planned), `frontiers` (list of `[x,y]`) |
| `detection` | when a target is first seen and whenever its estimate changes | `id` (stable track id), `target` (the mission target it matches), `confidence` | `label`, `position` `{x,y,z}` (map), `position_sigma_m`, `state` (`potential`/`inspected`), `thumbnail_jpeg` (base64, small) |
| `camera_frame` | ≤ 2 Hz | `jpeg` (base64, ≤ 600 KB) | `width`, `height`, `boxes`: `[{label, confidence, bbox:[x,y,w,h] normalised 0–1}]` |
| `observation` | VLM output, 0.5–2 Hz | `observation` (any JSON object) | `summary` (one sentence), `model`, `latency_ms`, `confidence` |
| `system_status` | 1 Hz | `components`: `{ros2, px4, gazebo, camera, vlm, detector, slam, planner, safety_supervisor}` each `ok`/`degraded`/`failed` | |
| `log` | any time | `message` | `severity` (`info`/`warning`/`error`/`critical`), `category`, `component` |
| `fault` | safety-relevant problem | `message` | `action` (what the vehicle did), `component` |

`state` values: `IDLE, VALIDATING, READY, EXECUTING, REPLANNING, SAFE_HOLD, COMPLETE, ABORTED`.

**Occupancy grid encoding:** `data` is base64 of the raw bytes of a ROS `nav_msgs/OccupancyGrid.data`
array (int8: `-1` unknown, `0..100` occupancy), row-major, index `= cx + cy * width`, cell `(cx, cy)` has its
centre at `(origin.x + (cx + 0.5) * resolution_m, origin.y + (cy + 0.5) * resolution_m)` in `map`. In
Python: `base64.b64encode(np.array(grid.data, dtype=np.int8).tobytes()).decode()`. Use a coarse
resolution (0.1–0.5 m) and crop to the explored area to keep messages small.

**Frames:** everything uses the `map` frame: origin at the takeoff point, x forward (takeoff heading),
y left, z up, metres, radians. PX4 uses NED/FRD; convert on your side.

## 5. Skills (`steps[].skill`)

The ground only plans with these skills. Declare the ones you implement in `hello.capabilities`;
the ground will reject plans that use anything else, and the website will only offer those.

| skill | params | Meaning |
|---|---|---|
| `takeoff` | `altitude_m` | climb above the takeoff point |
| `search` | `target`, `radius_m`, `duration_s?`, `pattern?` (`auto`/`frontier`/`lawnmower`/`spiral`/`perimeter`), `altitude_m?` | cover the area within `radius_m` of the takeoff point and send a `detection` for every instance of `target` |
| `inspect` | `target`, `max_count?`, `standoff_m?` | visit detected targets at a safe standoff; update their detections (`state: inspected`) |
| `count` | `target`, `radius_m` | like `search` but the goal is a count; put `{"count": n}` in the final `evidence` |
| `capture` | `label?` | send a `camera_frame` (and log it) |
| `record_landmark` | `label?` | store the current pose as a landmark |
| `goto` | `x_m`, `y_m`, `z_m?` | fly to an absolute `map` position |
| `move` | `dx_m`, `dy_m`, `dz_m?` | relative move |
| `orbit` | `radius_m`, `laps?` | circle around the current position |
| `square` | `side_m` | square pattern |
| `hold` | `duration_s` | hover |
| `relocalize` | — | recover localisation |
| `return` | — | back above the takeoff point by a safe route |
| `land` | — | land at the current position |

`target` is free text from the operator (e.g. `"student"`, `"tree"`, `"red backpack"`). Map it to your
detector's classes, or use an open-vocabulary detector or the VLM. If you cannot detect a target,
**reject the mission in the `ack`** with a reason (e.g. `"no detector for 'fire extinguisher'"`) instead of flying.

## 6. Limits you must enforce again onboard

The ground validates, but the vehicle is the last line of defence. Re-check every mission against
`limits` (altitude band, geofence radius around the takeoff point) and your own stricter limits.
`environment` is `indoor` (default 3 m / 15 m) or `outdoor` (default 30 m / 100 m); values come from
`backend/.env` and are always included in `limits`.

## 7. Sequence

```mermaid
sequenceDiagram
  participant V as Vehicle executor (Linux PC)
  participant G as Ground backend
  participant O as Operator (website)
  V->>G: connect /ws/drone?token=…
  V->>G: hello {platform: "sitl", capabilities: [...]}
  loop while connected
    V->>G: telemetry / system_status / map_update / camera_frame
  end
  O->>G: "search the classroom for students"
  G->>G: Gemma 4 → mission → validation
  O->>G: approve
  G->>V: mission (signed)
  V->>G: ack {accepted: true}
  V->>G: mission_status EXECUTING (active_step …)
  V->>G: detection {target: "student", …}
  O->>G: hold / resume / return / abort (optional)
  G->>V: request {action}
  V->>G: mission_status COMPLETE {evidence}
```

## 8. Checking your implementation

- `backend/tests/test_api.py::test_full_mission_round_trip_with_vehicle` shows every message type
  exactly as the ground expects it.
- The website's **System Configuration** page shows whether the link is connected, the reported
  platform and capabilities; **Flight Logs** shows every dropped or malformed message with the reason.
