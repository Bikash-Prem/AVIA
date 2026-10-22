# AERIS AI — System Design Specification

**GPS-denied autonomous search-and-rescue drone, natural-language mission control**

| | |
|---|---|
| Document status | Draft for engineering review, v0.1 (2026-10-23) |
| Audience | Robotics, perception, autonomy and ground-station engineers implementing AERIS |
| Scope | End-to-end architecture, ROS 2 interfaces, schemas, safety, learning pipeline, simulation, deployment, roadmap |

## 0. How to read this document

Every substantive statement carries one of three evidence labels:

| Label | Meaning |
|---|---|
| **[V]** Verified | Checked during the preparation of this document: code read or run in the `Avinya` repository, measurement taken on the ground-station laptop, or vendor/project page consulted (sources in §17). |
| **[P]** Proposal | A design decision made in this document. It has **not** been implemented or tested unless the text says so. |
| **[A]** Assumption | Believed true but not verified. Each assumption is listed again in §18 with the action that resolves it. |

### 0.1 What exists today [V]

The following was verified by reading and running the code in the `Avinya` repository on the ground-station laptop:

| Component | State | Location |
|---|---|---|
| Ground-station backend (FastAPI, Python 3.13) | Implemented, 29 automated tests passing | `backend/` |
| Ground LLM mission planner (Gemma 4 E4B via Ollama, JSON-schema constrained output) | Implemented; one real end-to-end plan produced and validated | `backend/llm/mission_planner.py` |
| Mission validator (allowed skills, typed params, altitude/geofence dry-run, capability-gap check) | Implemented, unit-tested | `backend/services/mission_validator.py` |
| Signed ground↔drone link (WebSocket, HMAC-SHA256, ACK timeout, cancel, fault requests) | Implemented, tested against a scripted fake drone only | `backend/services/drone_link.py` |
| Operator website (11 pages, operator token auth, audit log) | Implemented, browser-tested | repository root, `scripts/`, `styles/` |
| ~~Deterministic 2D demo simulator~~ | **Removed (2026-10-23).** The website now only shows data from the connected vehicle (PX4 SITL + Gazebo on the team's Linux PC, later the real drone) | — |
| Ground ↔ vehicle protocol v2 (open-ended missions, telemetry, map, detections, camera, observations) | Implemented and tested against a scripted test client; the vehicle side is built by the robotics team | `docs/drone-link-protocol.md` |

**Not present on the ground-station machine [V]:** a ROS 2 workspace, PX4 source, Gazebo, or any onboard node. The onboard stack in this document is therefore a **proposal** [P]. The ROS distribution and any onboard code that exists elsewhere (Raspberry Pi 5, team repositories) must be inspected in Milestone 1 (§15) before implementation.

**Measured on the ground-station laptop [V]:** Windows 11, 15.7 GB RAM, no NVIDIA GPU. `gemma4:e4b` (Q4_K_M, 7.5 B total parameters, 4096-token context) runs on CPU at ≈ 9 output tokens/s. A full mission specification took **2 min 55 s**, and a first attempt with a less constrained prompt exceeded the 1 536-token cap after 3 min 32 s and returned truncated JSON. This number drives several decisions in §8.

### 0.2 Reference design inputs [V]

The team's architecture diagram (ground station → secure transport → ROS 2 onboard computer with `mission_receiver`, `mission_executor` FSM, capability interface, sensing, planning, a deterministic `safety_supervisor`, `px4_bridge`, and an offline sandbox for code generation and genetic optimisation) is preserved. This document turns it into interfaces and adds the pieces the diagram leaves implicit: frames, QoS, schemas, failure handling, test gates.

The reference repository `pratikPhadte/LLM-controlled-drone` was read [V]: it runs the LLM **onboard** inside `brain_node.py`, maps one LLM reply to one PX4 setpoint action, publishes `/fmu/in/trajectory_setpoint` directly and uses GPS-based actions. AERIS deliberately departs from all four (LLM on the ground, whole-mission plans, safety supervisor between planner and PX4, no GPS). Its PX4 topic usage and `px4_msgs` QoS profile (BEST_EFFORT, TRANSIENT_LOCAL, depth 1) are reusable.

---

## 1. Executive architecture summary

AERIS splits the system along one rule: **language models propose, deterministic code disposes.**

1. **Ground station [V existing / P extended].** The operator types a mission in English. The ground LLM (Gemma 4 via Ollama) compiles it into a *Mission Plan* JSON made of typed skills. A schema and hard-limit validator checks it; the operator approves it; the backend signs it and sends it over a WebSocket link.
2. **Onboard mission layer [P].** On the Raspberry Pi 5, `mission_interface` authenticates and re-validates the plan, `mission_executive` turns it into a behaviour tree of skills from the `skill_registry`, and runs it as ROS 2 actions.
3. **Autonomy layer [P].** Skills never fly the drone directly. They request goals from `exploration_planner` (frontier selection) and `local_planner` (collision-aware short-horizon trajectories) using a map and pose produced by `vio_slam` from the RealSense camera and PX4 IMU.
4. **Safety layer [P].** Every setpoint passes through `safety_supervisor`, a deterministic node with no model inference, which enforces the geofence, altitude, speed, clearance, sensor freshness and localisation-quality invariants (§10.3) and owns the failsafe state machine. Only `px4_gateway` talks to PX4 over uXRCE-DDS.
5. **Flight controller [V PX4 capability / P configuration].** PX4 keeps stabilisation, EKF2 state estimation (fusing external vision with its own IMU) and its own failsafes (RC loss, data-link loss, battery, offboard loss).
6. **Perception [P].** Conventional detectors (person detection, free-space from depth) run at camera rate. A small VLM (SmolVLM2-500M or Gemma 4 E2B, decided by benchmark) produces *advisory* scene observations at 0.5–2 Hz. No geometry, localisation or collision decision ever depends on the VLM.
7. **Learning [P].** Offline only. Flight logs feed a reproducible-failure library. A genetic algorithm tunes bounded planner parameters in Gazebo; an LLM may draft code changes for approved modules inside a sandbox. Both paths end at the same gates: tests, held-out simulation, regression, human approval, versioned release, rollback. Nothing generated reaches the aircraft without that path.

The system degrades in a defined order: no LLM → no new missions, current mission continues; no VLM → perception continues on conventional detectors; poor localisation → stop, hold, relocalise, else land; no link → PX4/onboard failsafe policy.

---

## 2. Architecture diagrams

### 2.1 Layered architecture [P]

```mermaid
flowchart TB
  subgraph GS["Ground station (Windows/Linux laptop or workstation)"]
    UI["Operator website<br/>(existing)"]
    BE["FastAPI backend<br/>auth · rate limit · audit (existing)"]
    LLM["Ground LLM adapter<br/>Ollama · Gemma 4 (existing)"]
    MC["Mission compiler + validator<br/>(existing, to be shared as library)"]
    LINK["Secure link server<br/>/ws/drone · HMAC (existing)"]
    UI --> BE --> LLM --> MC --> BE --> LINK
  end

  subgraph SB["Offline workstation (simulation only)"]
    SIM["simulation_manager<br/>Gazebo Harmonic + PX4 SITL"]
    IMP["improvement_manager<br/>GA · code-gen sandbox"]
    REG["Release registry<br/>versions · test evidence"]
    IMP --> SIM --> IMP --> REG
  end

  subgraph OB["Companion computer: Raspberry Pi 5 (ROS 2)"]
    MI["mission_interface"]
    MX["mission_executive<br/>behaviour tree"]
    SR["skill_registry"]
    subgraph PER["Perception"]
      CAM["realsense2_camera (driver)"]
      CP["camera_perception<br/>free space · scene"]
      PD["person_detector + tracker"]
      VLM["vlm_reasoner (advisory)"]
    end
    subgraph LOC["Localisation & mapping"]
      VS["vio_slam"]
      MAP["occupancy / voxel map"]
    end
    subgraph NAV["Navigation"]
      EP["exploration_planner"]
      LP["local_planner"]
    end
    SS["safety_supervisor<br/>DETERMINISTIC"]
    GW["px4_gateway"]
    EL["experience_logger"]
    MI --> MX --> SR
    MX --> EP --> LP --> SS --> GW
    CAM --> CP & PD & VS
    PD --> VLM
    VS --> MAP --> EP & LP
    CP --> LP
    MX -. "uses" .-> PD
    SS -->|"fault: hold/land/return"| MX
  end

  subgraph FC["Flight controller (Pixhawk, PX4)"]
    EKF["EKF2 (IMU + external vision)"]
    CTRL["Position/attitude control<br/>PX4 failsafes"]
    EKF --> CTRL
  end

  LINK <-->|"signed JSON over WebSocket"| MI
  GW <-->|"uXRCE-DDS (px4_msgs)"| FC
  EL -. "rosbag2 + JSONL" .-> IMP
  REG -. "human-approved release only" .-> SR
```

### 2.2 Deployment view [P]

```mermaid
flowchart LR
  subgraph Laptop["Ground station"]
    A1["Website + FastAPI"] --- A2["Ollama (Gemma 4)"]
  end
  subgraph Pi["Raspberry Pi 5 · Ubuntu 24.04 · ROS 2 Jazzy [A]"]
    B1["mission_interface · mission_executive · skill_registry"]
    B2["realsense2_camera · camera_perception · person_detector"]
    B3["vio_slam · exploration_planner · local_planner"]
    B4["safety_supervisor · px4_gateway · experience_logger"]
    B5["MicroXRCEAgent"]
  end
  subgraph Pix["Pixhawk · PX4 v1.15+ [A]"]
    C1["uxrce_dds_client"] --- C2["EKF2 · controllers · failsafes"]
  end
  subgraph WS["Simulation workstation (GPU recommended)"]
    D1["Gazebo Harmonic + PX4 SITL"] --- D2["improvement_manager"]
  end
  Laptop -- "Wi-Fi, WebSocket :8000" --- Pi
  Pi -- "UART TELEM2 or USB" --- Pix
  WS -. "offline; release artefacts only" .- Pi
```

### 2.3 Control-authority view (who may move the aircraft) [P]

```mermaid
flowchart LR
  OP["Operator"] -->|"approves mission"| GS["Ground station"]
  GS -->|"mission plan (skills)"| MX["mission_executive"]
  MX -->|"goals"| NAV["planners"]
  NAV -->|"setpoint requests"| SS["safety_supervisor"]
  SS -->|"approved setpoints"| GW["px4_gateway"] --> PX4["PX4"]
  RC["RC transmitter"] -->|"mode switch / kill<br/>(always wins)"| PX4
  VLM["VLM"] -.->|"observations only"| MX
  LLM["LLM"] -.->|"plans only, pre-flight"| GS
```

Authority decreases left-to-right in priority: **RC transmitter > PX4 internal failsafes > safety_supervisor > mission_executive > planners**. Language models have no edge into the setpoint path.

---

## 3. Component responsibility matrix

| Layer | Component | Runs on | Owns (decides) | Must never | Status |
|---|---|---|---|---|---|
| A Operator | Website | Browser | Presentation, operator intent | Send setpoints or skill calls that bypass the backend | [V] |
| A Operator | FastAPI backend | Ground station | Auth, rate limits, audit, mission lifecycle on the ground | Approve on the operator's behalf | [V] |
| B Intelligence | LLM adapter | Ground station | Turning text into a *candidate* plan or one clarification question | Run onboard; touch the setpoint path | [V] (Ollama) |
| B Intelligence | `mission_compiler` (library + node) | Ground + Pi | Schema validation, feasibility, plan → behaviour-tree compilation | Accept unknown skills or fields | [V] validator / [P] BT compile |
| B Intelligence | `mission_executive` | Pi | Mission FSM, skill sequencing, replanning *within* the approved plan, recovery choice | Add skills the operator did not approve; exceed limits | [P] |
| B Intelligence | `skill_registry` | Pi | Which skill versions are installed and eligible | Load unapproved or unsigned skills | [P] (ground mirror [V]) |
| C Perception | `camera_perception` | Pi | Free-space sectors, corridor/doorway geometry, scene features | Classify obstacles as free based on VLM | [P] |
| C Perception | `person_detector` | Pi | Person bounding boxes, tracks, map-frame position estimates | Mark a person as verified | [P] |
| C Perception | `vlm_reasoner` | Pi or Jetson | Advisory scene description with uncertainty | Publish geometry, poses or commands | [P] |
| D Localisation | `vio_slam` | Pi | `map→odom`, `odom→base_link`, localisation health, maps | Report healthy when tracking is lost | [P] |
| E Navigation | `exploration_planner` | Pi | Frontier set, objective selection, return route, battery budget | Command the vehicle directly | [P] |
| E Navigation | `local_planner` | Pi | Collision-aware short-horizon trajectory | Bypass the supervisor | [P] |
| F Safety | `safety_supervisor` | Pi | Invariants, failsafe state machine, setpoint gating | Depend on any LLM/VLM output | [P] |
| F Safety | `px4_gateway` | Pi | Offboard heartbeat, ENU↔NED conversion, vehicle commands | Accept setpoints from any node except the supervisor | [P] |
| F Safety | PX4 | Pixhawk | Stabilisation, EKF2, low-level failsafes | — | [V] capability |
| G Learning | `experience_logger` | Pi (+ ground) | Recording what happened, with versions | Drop safety events under load | [P] |
| G Learning | `improvement_manager` | Workstation | GA runs, code-gen sandbox, candidate lineage | Deploy to the aircraft | [P] (UI mock [V]) |
| G Learning | `simulation_manager` | Workstation | Worlds, seeds, scenario runs, metrics, ground truth | Leak ground truth to autonomy nodes | [P] |

---

## 4. ROS 2 node and interface inventory [P]

All nodes below are **proposals**. Names, packages and interfaces are binding for implementation unless changed through the decision log (§18). Conventions:

- Namespace: everything onboard runs under `/aeris` except vendor drivers (`/camera`) and PX4 topics (`/fmu`).
- Language: Python (`rclpy`) where rate ≤ 30 Hz and logic dominates; C++ (`rclcpp`) where rate or latency matters (setpoint path, map updates).
- Lifecycle: nodes marked **LC** are `rclcpp_lifecycle`/`rclpy` lifecycle nodes managed by `nav2_lifecycle_manager`-style `aeris_lifecycle_manager` so bring-up order and failure are explicit.
- Every node publishes `/diagnostics` (`diagnostic_msgs/DiagnosticArray`) at 1 Hz with its health; `safety_supervisor` consumes it.

### 4.1 Bring-up order

```mermaid
flowchart LR
  S0["0 MicroXRCEAgent<br/>+ PX4 link"] --> S1["1 px4_gateway (LC)"] --> S2["2 safety_supervisor (LC)"]
  S2 --> S3["3 realsense2_camera"] --> S4["4 vio_slam (LC)"] --> S5["5 camera_perception<br/>person_detector"]
  S5 --> S6["6 local_planner (LC)<br/>exploration_planner (LC)"] --> S7["7 skill_registry"] --> S8["8 mission_executive (LC)"]
  S8 --> S9["9 mission_interface"] --> S10["10 vlm_reasoner (optional)<br/>experience_logger (starts first, see note)"]
```

`experience_logger` is started **before** step 0 so bring-up failures are recorded. The executive refuses `ExecuteMission` goals until the supervisor reports `READY` (all required inputs fresh, localisation healthy, PX4 link up).

### 4.2 Node specifications

#### 4.2.1 `mission_interface`
| Field | Specification |
|---|---|
| Package | `mission_executive` (Python) |
| Responsibility | Onboard end of the secure link: WebSocket **client** to the ground station (`/ws/drone`), HMAC verification, replay protection, schema re-validation, ACK/NACK, forwarding plans and operator requests to the executive, streaming status/telemetry/observations back. Replaces the diagram's `mission_receiver` + `telemetry_publisher`. |
| Inputs | WebSocket messages: `mission`, `cancel`, `request` (see `backend/services/drone_link.py` [V]) |
| Subscribes | `/aeris/mission/status` (`drone_interfaces/MissionStatus`), `/aeris/safety/state`, `/aeris/perception/observations`, `/aeris/perception/persons`, `/aeris/localization/health`, `/diagnostics` |
| Publishes | — (talks to the executive through the action/service below) |
| Action clients | `/aeris/mission/execute` (`drone_interfaces/action/ExecuteMission`) |
| Service clients | `/aeris/mission/request` (`drone_interfaces/srv/OperatorRequest`), `/aeris/mission/validate` (`drone_interfaces/srv/ValidateMission`) |
| Dependencies | `websockets`, shared `aeris_schemas` Python package (same validator as the ground) |
| Failure modes | Link loss → keeps executing; sends nothing; the **executive** applies `link_loss_policy` after `link_timeout_s` (default 10 s → `RETURN`, configurable to `HOLD` or `LAND`). Bad signature → drop + count + `fault` message. Replayed `msg_id` / stale `sent_at` (> 5 s skew) / expired mission → NACK with reason. |
| Lifecycle | Plain node; reconnects with exponential back-off (1→16 s). |
| Tests | HMAC vectors shared with ground tests; replay and expiry rejection; NACK on schema failure; behaviour under 30 % packet loss (tc netem). |

#### 4.2.2 `mission_compiler`
| Field | Specification |
|---|---|
| Package | `mission_compiler` (Python library + thin node) |
| Responsibility | (1) `aeris_schemas`: JSON Schemas of §6 + validator (port of `backend/services/mission_validator.py` [V]); (2) feasibility analysis against the live skill registry, limits and current state; (3) compilation of a Mission Plan into a behaviour tree (BT XML for `BehaviorTree.CPP`-compatible runners, or a `py_trees` tree — decision D-7). |
| Services | `/aeris/mission/validate` (`ValidateMission`): plan JSON → `{ok, errors[], warnings[], compiled_tree}` |
| Subscribes | `/aeris/skills/catalog` (latched), `/aeris/safety/limits` (latched), `/aeris/state/summary` |
| Failure modes | Unknown skill/param → reject (never guess). Plan exceeding battery estimate → reject with the computed shortfall. |
| Lifecycle | Stateless; must start before `mission_interface`. |
| Tests | Golden-file tests: every example in §6 validates; every mutation (unknown skill, NaN, extra field, altitude out of range, GPS field, expired) fails with the documented error code. Same suite runs on ground and Pi. |

#### 4.2.3 `mission_executive`
| Field | Specification |
|---|---|
| Package | `mission_executive` (Python, `py_trees` [P]) |
| Responsibility | Mission FSM `IDLE → VALIDATING → READY → EXECUTING ⇄ REPLANNING / SAFE_HOLD → COMPLETE / ABORTED` (states from the team diagram [V]); ticks the behaviour tree at 10 Hz; calls skills as actions; applies recovery policies (§9.6); handles operator requests (hold, resume, return, abort, land); requests independent completion evidence from the verifier. |
| Action servers | `/aeris/mission/execute` (`ExecuteMission`) |
| Action clients | One per skill (`/aeris/skills/<name>`) |
| Services | `/aeris/mission/request` (`OperatorRequest`) |
| Subscribes | `/aeris/safety/state` (`SafetyState`), `/aeris/localization/health`, `/aeris/perception/persons`, `/aeris/perception/observations` (advisory) |
| Publishes | `/aeris/mission/status` (`MissionStatus`, 2 Hz + on change), `/aeris/mission/events` (`MissionEvent`) |
| Failure modes | Skill timeout → skill's declared failure code → recovery table. Supervisor enters `SAFE_HOLD`/`LANDING` → executive pauses the tree and mirrors state; it may only *resume* after the supervisor returns `NOMINAL`. Executive crash → supervisor sees missing heartbeat (> 1 s) → `HOLD`, then `LAND` after 10 s. |
| Lifecycle | **LC**. `activate` requires supervisor `READY`. |
| Tests | Tree execution against mocked skills (success/failure/timeout/cancel); every state transition; operator request at every state; crash-restart test. |

#### 4.2.4 `skill_registry`
| Field | Specification |
|---|---|
| Package | `skill_registry` (Python) |
| Responsibility | Loads skill manifests (`skills/approved/<name>/<version>/manifest.yaml`, §6.10), verifies the release signature (ed25519) and test evidence hash, exposes the catalog, starts skill action servers in-process. Refuses candidate skills. |
| Publishes | `/aeris/skills/catalog` (`SkillCatalog`, transient-local) |
| Services | `/aeris/skills/get` (`GetSkill`) |
| Failure modes | Bad signature / missing evidence → skill marked `unavailable`, catalog published without it, `ERROR` diagnostic. |
| Tests | Signature tamper test; refusing `candidate/` path; catalog equals manifest set. |

#### 4.2.5 `realsense2_camera` (vendor driver, not a new node)
| Field | Specification |
|---|---|
| Package | `realsense2_camera` (Intel, Apache-2.0 [A license, verify]) |
| Configuration | Colour 640×480@15 Hz (VLM/person), depth 424×240@30 Hz aligned to colour, `enable_gyro/accel` **only if D435i** (D435 has no IMU [V]), `pointcloud.enable: false` (computed downstream at reduced rate). |
| Publishes | `/camera/camera/color/image_raw`, `/camera/camera/aligned_depth_to_color/image_raw`, `/camera/camera/color/camera_info`, (`/camera/camera/imu` on D435i) |
| Failure modes | USB disconnect → no frames → `camera_perception` and `vio_slam` freshness fail → supervisor `HOLD` → `LAND` if not restored in 5 s. |

#### 4.2.6 `camera_perception`
| Field | Specification |
|---|---|
| Package | `camera_perception` (C++ for depth processing; Python for scene features) |
| Responsibility | Depth → free-space: 2.5D obstacle sectors (16 × 22.5°) with min range; corridor width/axis and doorway candidates from depth edges; downsampled point cloud (voxel 5 cm) for the map; image quality metrics (exposure, blur, feature count) for localisation health. |
| Subscribes | colour, aligned depth, camera_info |
| Publishes | `/aeris/perception/free_space` (`FreeSpaceSectors`, 30 Hz), `/aeris/perception/cloud` (`sensor_msgs/PointCloud2`, 5 Hz, frame `camera_depth_optical_frame`), `/aeris/perception/corridor` (`CorridorObservation`, 5 Hz), `/aeris/perception/image_quality` (`ImageQuality`, 5 Hz) |
| Failure modes | Depth holes (glass, dark surfaces) reported as `unknown`, never `free`. |
| Tests | Recorded bags with labelled sectors; synthetic depth images; latency ≤ 40 ms p95 on Pi 5 (acceptance). |

#### 4.2.7 `person_detector`
| Field | Specification |
|---|---|
| Package | `person_detector` (Python, ONNX Runtime) |
| Responsibility | Person detection with a permissively licensed model (§8.3), multi-object tracking (ByteTrack-style IoU + Kalman), back-projection of the box's depth median into `map`, track-level confidence fusion, publishing candidates. Never sets `verified`. |
| Subscribes | colour, aligned depth, camera_info, TF |
| Publishes | `/aeris/perception/detections` (`vision_msgs/Detection2DArray`, ≤ 10 Hz), `/aeris/perception/persons` (`PersonCandidateArray`, 2 Hz + on change) |
| Failure modes | Depth invalid at box → position marked `uncertain` with large covariance; TF stale → candidate held, not published. |
| Tests | Precision/recall on recorded and simulated sets (≥ 0.85 recall at ≤ 4 m in sim, acceptance M7); localisation error ≤ 0.5 m in sim. |

#### 4.2.8 `vlm_reasoner` (added node)
| Field | Specification |
|---|---|
| Justification | Clearly separate from `camera_perception`: different rate (0.5–2 Hz), different failure profile (model load/timeout), optional hardware (Jetson). |
| Package | `camera_perception` (Python) |
| Responsibility | Frame selection (§8.4), VLM inference through the model adapter, JSON validation, publishing advisory `SceneObservation`. |
| Publishes | `/aeris/perception/observations` (`SceneObservation`) |
| Failure modes | Model timeout (> 3 s) or invalid JSON (after 1 retry) → drop, increment counter; 3 consecutive failures → diagnostic `WARN`; mission continues. |
| Tests | Schema conformance over 500 recorded frames; p95 latency recorded per model; invalid-output injection. |

#### 4.2.9 `vio_slam`
| Field | Specification |
|---|---|
| Package | `vio_slam` (launch/config wrapper around the chosen backend, decision D-3; health monitor in C++) |
| Responsibility | Visual(-inertial) odometry, SLAM with loop closure, `map→odom` and `odom→base_link` TF, 2D occupancy grid at flight altitude, 3D voxel map, external-vision odometry for PX4, localisation health. |
| Subscribes | colour/depth/camera_info, IMU (`/camera/camera/imu` if D435i, else `/aeris/px4/imu` from the gateway), `/aeris/perception/cloud` |
| Publishes | TF `map→odom`, `odom→base_link`; `/aeris/odom` (`nav_msgs/Odometry`, ≥ 30 Hz); `/aeris/map/occupancy` (`nav_msgs/OccupancyGrid`, 1 Hz, transient-local); `/aeris/map/voxels` (`sensor_msgs/PointCloud2`, 1 Hz); `/aeris/localization/health` (`LocalizationHealth`, 10 Hz) |
| Services | `/aeris/map/save`, `/aeris/map/load` (`MapIO`); action `/aeris/skills/relocalize` is implemented here |
| Failure modes | Tracking lost, feature starvation, IMU gap, drift detected by loop-closure residual → health `DEGRADED`/`LOST` (§9.3). |
| Lifecycle | **LC**; `activate` only after camera frames and IMU are both fresh. |
| Tests | ATE/RPE on sim ground truth (ATE ≤ 0.15 m over 100 m path, acceptance M5); kidnapped-robot relocalisation; IMU dropout injection. |

#### 4.2.10 `exploration_planner`
| Field | Specification |
|---|---|
| Package | `exploration_planner` (C++ frontier extraction; Python scoring) |
| Responsibility | Frontier detection on the occupancy grid; clustering; information-gain and cost scoring (§9.5); goal selection with stated reasons; global path (A* / Theta* on inflated grid); return-route maintenance; battery budget. Implements skill actions `explore_frontier`, `navigate_to_goal` (global part), `return_to_exit`. |
| Subscribes | `/aeris/map/occupancy`, `/aeris/odom`, `/aeris/perception/persons`, `/aeris/px4/battery`, `/aeris/mission/status` |
| Publishes | `/aeris/nav/frontiers` (`FrontierArray`, 1 Hz), `/aeris/nav/objective` (`NavigationObjective`, on change), `/aeris/nav/global_path` (`nav_msgs/Path`) |
| Action clients | `/aeris/nav/follow_path` (`FollowPath`) on `local_planner` |
| Failure modes | No reachable frontier → skill returns `NO_FRONTIER` (success for "explore all"); path infeasible → `PATH_BLOCKED` → recovery. |
| Tests | Coverage ≥ 95 % of reachable cells on 20 held-out sim mazes (acceptance M6); deterministic output for fixed seed and map. |

#### 4.2.11 `local_planner`
| Field | Specification |
|---|---|
| Package | `local_planner` (C++) |
| Responsibility | Follows the global path with a short-horizon (2–3 s) collision-aware trajectory using `FreeSpaceSectors` + local voxels; generates **setpoint requests** (position + velocity + yaw in `map`), never PX4 messages. Reference-only use of EGO-Planner ideas (licence/ROS-version cost, §17). |
| Action server | `/aeris/nav/follow_path` (`FollowPath`) |
| Publishes | `/aeris/setpoint/request` (`SetpointRequest`, 20 Hz) |
| Failure modes | No safe trajectory → stop request + `BLOCKED` result within 200 ms. |
| Tests | Corridor-following in sim at 0.5–1.0 m/s; minimum clearance never < `min_clearance_m` (0.45 m) in 1 000 randomized runs. |

#### 4.2.12 `safety_supervisor`
| Field | Specification |
|---|---|
| Package | `safety_supervisor` (C++, no ML dependencies, MISRA-style restrictions: no dynamic allocation in the 50 Hz loop) |
| Responsibility | Gate every setpoint against the invariants of §10.3; own failsafe FSM `NOMINAL → CAUTION → HOLD → RETURN → LAND → DISARMED`; watchdogs on all required inputs; publishes limits used by the compiler. |
| Subscribes | `/aeris/setpoint/request`, `/aeris/odom`, `/aeris/localization/health`, `/aeris/perception/free_space`, `/aeris/px4/status`, `/aeris/px4/battery`, `/diagnostics`, `/aeris/mission/status` |
| Publishes | `/aeris/setpoint/approved` (`SetpointRequest`, 50 Hz while active), `/aeris/safety/state` (`SafetyState`, 10 Hz), `/aeris/safety/limits` (`SafetyLimits`, transient-local) |
| Services | `/aeris/safety/command` (`SafetyCommand`: `HOLD`, `RESUME`, `LAND`, `RETURN`, `ABORT`) — only `mission_executive` and `mission_interface` (operator) may call it; enforced by SROS2 policy [P] |
| Failure modes | Its own crash: `px4_gateway` stops receiving approved setpoints → stops offboard heartbeat → PX4 offboard-loss failsafe (configured `COM_OBL_RC_ACT`/hold → land) [A param names to confirm for the PX4 version in use]. |
| Lifecycle | **LC**, started before every node that can request motion. |
| Tests | Property-based tests over invariants; fault injection for every watchdog; HIL test that killing the process triggers PX4 failsafe within 1 s. |

#### 4.2.13 `px4_gateway`
| Field | Specification |
|---|---|
| Package | `px4_gateway` (C++) |
| Responsibility | The only node that speaks `px4_msgs`. Offboard control-mode heartbeat (≥ 10 Hz, PX4 requires > 2 Hz [V PX4 docs]), `TrajectorySetpoint` publishing from approved setpoints, `VehicleCommand` (arm, takeoff, land, mode), ENU/FLU↔NED/FRD conversion, external-vision odometry forwarding (`/fmu/in/vehicle_visual_odometry`), republishing PX4 state as ROS-convention messages. |
| Subscribes | `/aeris/setpoint/approved`, `/aeris/odom` (for EV), `/fmu/out/vehicle_status`, `/fmu/out/vehicle_odometry`, `/fmu/out/battery_status`, `/fmu/out/sensor_combined`, `/fmu/out/failsafe_flags` |
| Publishes | `/fmu/in/offboard_control_mode`, `/fmu/in/trajectory_setpoint`, `/fmu/in/vehicle_command`, `/fmu/in/vehicle_visual_odometry`; `/aeris/px4/status` (`VehicleState`), `/aeris/px4/battery` (`sensor_msgs/BatteryState`), `/aeris/px4/imu` (`sensor_msgs/Imu`) |
| Services | `/aeris/px4/command` (`VehicleCommandSrv`) — callable by `safety_supervisor` only |
| Failure modes | `px4_msgs` version mismatch with firmware → messages silently dropped [V known PX4 behaviour: msg definitions must match]; detected by a startup handshake waiting for `vehicle_status` within 5 s → `ERROR`, refuse activation. |
| Lifecycle | **LC**. |
| Tests | Frame-conversion unit tests (§5.4 table); SITL arm/takeoff/land/offboard sequence; heartbeat-loss test. |

#### 4.2.14 `experience_logger`
| Field | Specification |
|---|---|
| Package | `experience_logger` (Python) |
| Responsibility | rosbag2 (MCAP) recording with a topic allow-list and size cap; structured JSONL mission journal (mission id, software/parameter versions, plan hash, events, outcomes, failures); post-flight packaging into an *experience record* uploaded to the workstation. |
| Subscribes | All `/aeris/**` status/event topics, `/diagnostics`, `/tf`, compressed images at 2 Hz |
| Failure modes | Disk ≥ 90 % → drop images first, never drop `safety/*` or `mission/*`. |
| Tests | Record → replay equivalence for decision topics; disk-full behaviour. |

#### 4.2.15 `improvement_manager` (workstation)
| Field | Specification |
|---|---|
| Package | `improvement_manager` (Python, **not** installed on the aircraft image) |
| Responsibility | Failure library from experience records; GA experiments (Workflow A); code-generation sandbox (Workflow B); candidate lineage; evaluation reports; release packaging and signing request (signing key held by a human, §11.4). |
| Interfaces | CLI + REST (the existing website's Learning Lab is the UI [V mock]); talks to `simulation_manager` over its action interface. |
| Tests | Reproducibility: same seed + same candidate → identical metrics (±1 %). |

#### 4.2.16 `simulation_manager` (workstation)
| Field | Specification |
|---|---|
| Package | `simulation_manager` (Python) |
| Responsibility | Maze-world generation (SDF), person/obstacle placement, PX4 SITL + Gazebo lifecycle, scenario runs, ground-truth evaluation in a **separate namespace** the autonomy cannot see, metric reports. |
| Actions | `/sim/run_scenario` (`RunScenario`), services `/sim/generate_world`, `/sim/reset` |
| Tests | Determinism of world generation per seed; ground-truth isolation test (autonomy graph has no subscription to `/sim/ground_truth/*`, enforced by a launch-time graph check). |

#### 4.2.17 `MicroXRCEAgent` (vendor process)
Runs `MicroXRCEAgent serial --dev /dev/ttyAMA0 -b 921600` (UART) or `udp4 -p 8888` (SITL) [V PX4 docs pattern]. Supervised by systemd with restart; its absence is detected by `px4_gateway`.

### 4.3 Nodes considered and rejected

| Candidate | Reason not added |
|---|---|
| Separate `telemetry_publisher` | Folded into `mission_interface`; one owner for the ground link avoids two reconnect policies. |
| `completion_verifier` as a node | Implemented as a service inside `exploration_planner` (`/aeris/nav/verify_completion`) because it needs the same map and route state; evidence still independent of the executive. |
| `state_summarizer` | Replaced by `/aeris/state/summary` published by `mission_executive` (it already aggregates the inputs). |
| MAVROS | `px4_msgs` over uXRCE-DDS is PX4's supported ROS 2 path [V]; MAVROS adds a second bridge. |

---

## 5. Topic, service and action contracts [P]

### 5.1 QoS profiles

| Profile | Reliability | Durability | History / depth | Deadline | Used for |
|---|---|---|---|---|---|
| `SENSOR` | best_effort | volatile | keep_last 5 | — | images, depth, clouds, IMU |
| `CONTROL` | reliable | volatile | keep_last 1 | 100 ms (setpoints: 50 ms) | setpoints, free space, odometry |
| `STATE` | reliable | volatile | keep_last 10 | 1 s | status, health, events |
| `LATCHED` | reliable | transient_local | keep_last 1 | — | maps, catalogs, limits |
| `PX4` | best_effort | transient_local | keep_last 1 | — | `/fmu/out/*` (matches PX4's published QoS [V reference repo]) |

Deadline-missed events are counted by the subscriber and published in its diagnostics; `safety_supervisor` treats a missed deadline on a *required* input as stale.

### 5.2 Topics

| Topic | Type | QoS | Rate | Frame | Producer → consumers |
|---|---|---|---|---|---|
| `/camera/camera/color/image_raw` | `sensor_msgs/Image` | SENSOR | 15 Hz | `camera_color_optical_frame` | driver → perception, VLM, person |
| `/camera/camera/aligned_depth_to_color/image_raw` | `sensor_msgs/Image` (16UC1, mm) | SENSOR | 30 Hz | `camera_color_optical_frame` | driver → perception, vio_slam, person |
| `/camera/camera/imu` | `sensor_msgs/Imu` | SENSOR | 200 Hz | `camera_imu_optical_frame` | driver (D435i only) → vio_slam |
| `/aeris/px4/imu` | `sensor_msgs/Imu` | SENSOR | 200 Hz [A] | `imu_link` (FLU) | gateway → vio_slam (D435 path) |
| `/aeris/odom` | `nav_msgs/Odometry` | CONTROL | 30 Hz | `odom`→`base_link` | vio_slam → planners, supervisor, gateway |
| `/aeris/localization/health` | `drone_interfaces/LocalizationHealth` | STATE | 10 Hz | — | vio_slam → supervisor, executive |
| `/aeris/map/occupancy` | `nav_msgs/OccupancyGrid` | LATCHED | 1 Hz | `map` | vio_slam → exploration, compiler |
| `/aeris/map/voxels` | `sensor_msgs/PointCloud2` | LATCHED | 1 Hz | `map` | vio_slam → local planner, UI |
| `/aeris/perception/free_space` | `drone_interfaces/FreeSpaceSectors` | CONTROL | 30 Hz | `base_link` | camera_perception → local planner, supervisor |
| `/aeris/perception/cloud` | `sensor_msgs/PointCloud2` | SENSOR | 5 Hz | `camera_depth_optical_frame` | camera_perception → vio_slam |
| `/aeris/perception/corridor` | `drone_interfaces/CorridorObservation` | STATE | 5 Hz | `base_link` | camera_perception → exploration |
| `/aeris/perception/image_quality` | `drone_interfaces/ImageQuality` | STATE | 5 Hz | — | camera_perception → vio_slam health |
| `/aeris/perception/detections` | `vision_msgs/Detection2DArray` | SENSOR | ≤ 10 Hz | colour optical | person_detector → VLM frame selector, logger |
| `/aeris/perception/persons` | `drone_interfaces/PersonCandidateArray` | STATE | 2 Hz | `map` | person_detector → executive, interface |
| `/aeris/perception/observations` | `drone_interfaces/SceneObservation` | STATE | 0.5–2 Hz | — | vlm_reasoner → executive (advisory), interface |
| `/aeris/nav/frontiers` | `drone_interfaces/FrontierArray` | STATE | 1 Hz | `map` | exploration → interface, logger |
| `/aeris/nav/objective` | `drone_interfaces/NavigationObjective` | STATE | on change | `map` | exploration → executive, interface |
| `/aeris/nav/global_path` | `nav_msgs/Path` | STATE | on change | `map` | exploration → local planner, UI |
| `/aeris/setpoint/request` | `drone_interfaces/SetpointRequest` | CONTROL | 20 Hz | `map` | local planner → supervisor |
| `/aeris/setpoint/approved` | `drone_interfaces/SetpointRequest` | CONTROL | 50 Hz | `map` | supervisor → gateway |
| `/aeris/safety/state` | `drone_interfaces/SafetyState` | STATE | 10 Hz | — | supervisor → executive, interface |
| `/aeris/safety/limits` | `drone_interfaces/SafetyLimits` | LATCHED | on change | — | supervisor → compiler |
| `/aeris/px4/status` | `drone_interfaces/VehicleState` | STATE | 10 Hz | — | gateway → supervisor, executive |
| `/aeris/px4/battery` | `sensor_msgs/BatteryState` | STATE | 2 Hz | — | gateway → supervisor, exploration |
| `/aeris/mission/status` | `drone_interfaces/MissionStatus` | STATE | 2 Hz + on change | — | executive → interface, logger |
| `/aeris/mission/events` | `drone_interfaces/MissionEvent` | STATE (depth 100) | event | — | all → logger, interface |
| `/aeris/skills/catalog` | `drone_interfaces/SkillCatalog` | LATCHED | on change | — | registry → compiler, interface |
| `/aeris/state/summary` | `drone_interfaces/StateSummary` | STATE | 2 Hz | — | executive → compiler, VLM prompt |
| `/fmu/in/offboard_control_mode` | `px4_msgs/OffboardControlMode` | PX4 | 20 Hz | — | gateway → PX4 |
| `/fmu/in/trajectory_setpoint` | `px4_msgs/TrajectorySetpoint` | PX4 | 50 Hz | NED | gateway → PX4 |
| `/fmu/in/vehicle_command` | `px4_msgs/VehicleCommand` | PX4 | event | — | gateway → PX4 |
| `/fmu/in/vehicle_visual_odometry` | `px4_msgs/VehicleOdometry` | PX4 | 30 Hz | NED/FRD | gateway → PX4 EKF2 |
| `/fmu/out/vehicle_status`, `/fmu/out/vehicle_odometry`, `/fmu/out/battery_status`, `/fmu/out/failsafe_flags`, `/fmu/out/sensor_combined` | `px4_msgs/*` | PX4 | native | NED | PX4 → gateway |

`/fmu/*` names follow PX4's uXRCE-DDS defaults [V PX4 docs]; PX4 ≥ 1.15 may append a version suffix to some topics (e.g. `vehicle_status_v1`) [A — verify against the firmware's `dds_topics.yaml` in Milestone 1].

### 5.3 Messages, services and actions (`drone_interfaces`)

Abbreviated `.msg` / `.srv` / `.action` definitions. Every message with timing semantics carries `std_msgs/Header header`.

```text
# msg/LocalizationHealth.msg
std_msgs/Header header
uint8 NOMINAL=0
uint8 DEGRADED=1
uint8 LOST=2
uint8 state
float32 confidence            # 0..1, backend-specific score normalised by vio_slam
float32 position_sigma_m      # 1-sigma horizontal position uncertainty
uint32 tracked_features
float32 imu_gap_ms            # largest gap in the last second
float32 time_since_loop_closure_s
string reason

# msg/SetpointRequest.msg
std_msgs/Header header        # frame_id must be "map"
geometry_msgs/Point position
geometry_msgs/Vector3 velocity   # NaN = unconstrained
float32 yaw                      # rad, map frame, NaN = hold
float32 yaw_rate
string source                    # node name, checked against allow-list
uint32 sequence

# msg/SafetyState.msg
std_msgs/Header header
uint8 NOMINAL=0
uint8 CAUTION=1
uint8 HOLD=2
uint8 RETURN=3
uint8 LAND=4
uint8 DISARMED=5
uint8 state
string[] active_violations       # invariant ids, e.g. "INV-03 clearance"
string[] stale_inputs
float32 battery_remaining_pct
float32 min_clearance_m
bool ready_for_mission

# msg/PersonCandidate.msg
std_msgs/Header header        # frame_id "map"
string id                      # stable track id, e.g. "P-0003"
geometry_msgs/PoseWithCovariance pose
float32 confidence             # fused track confidence 0..1
uint8 POTENTIAL=0
uint8 INSPECTED=1
uint8 state                    # detection state only; verification is operator-owned on the ground
uint32 observations
builtin_interfaces/Time first_seen
builtin_interfaces/Time last_seen
string thumbnail_ref           # path in experience store, not image bytes

# msg/SceneObservation.msg   (VLM output, advisory)
std_msgs/Header header
string observation_id
string model_id                # e.g. "smolvlm2-500m@q8"
string json                    # validated against scene_observation.schema.json
float32 confidence
float32 latency_ms

# msg/NavigationObjective.msg
std_msgs/Header header
string objective_id
string kind                    # EXPLORE_FRONTIER | INSPECT | RETURN | NAVIGATE
geometry_msgs/Point goal
float32 travel_cost_m
float32 information_gain
float32 score
string[] reasons               # observable facts only

# msg/MissionStatus.msg
std_msgs/Header header
string mission_id
uint32 mission_version
string state                   # IDLE VALIDATING READY EXECUTING REPLANNING SAFE_HOLD COMPLETE ABORTED
int32 active_step
string active_skill
float32 elapsed_s
float32 coverage_pct
uint32 persons_potential
string detail

# srv/ValidateMission.srv
string plan_json
---
bool ok
string[] errors
string[] warnings
string compiled_tree

# srv/OperatorRequest.srv
string mission_id
string action                  # hold | resume | return | abort | land
---
bool accepted
string reason

# srv/SafetyCommand.srv
uint8 command                  # HOLD RESUME RETURN LAND ABORT
string requested_by
---
bool accepted
string reason

# action/ExecuteMission.action
string plan_json
string signature
---
string final_state             # COMPLETE | ABORTED
string evidence_json
---
drone_interfaces/MissionStatus status

# action/ExecuteSkill.action   (generic; each skill also has a typed action)
string skill
string version
string params_json
float32 timeout_s
---
uint16 result_code             # 0 = SUCCESS, else skill failure code (§6.10)
string outputs_json
---
float32 progress
string phase

# action/ExploreFrontier.action
float32 radius_m
float32 duration_s             # 0 = until no frontier
string target_class            # "" or "person"
---
uint16 result_code
float32 coverage_pct
uint32 frontiers_remaining
---
drone_interfaces/NavigationObjective objective
float32 coverage_pct

# action/FollowPath.action
nav_msgs/Path path
float32 max_speed_ms
---
uint16 result_code             # 0 OK, 10 BLOCKED, 11 TIMEOUT, 12 CANCELLED
---
float32 distance_remaining_m
```

`NavigateToGoal`, `InspectPerson`, `RecordLandmark`, `Relocalize`, `RecoverFromBlockage`, `ReturnToExit` follow the same pattern; their goals equal the input schemas of §6.10.

### 5.4 Coordinate frames (Deliverable H) [P]

```mermaid
flowchart TB
  map["map<br/>(vio_slam, world-fixed, origin = takeoff point,<br/>x = takeoff heading, z up)"] --> odom["odom<br/>(vio_slam, continuous, drifts)"]
  odom --> base["base_link<br/>(FLU body frame, at IMU/FC origin)"]
  base --> imu["imu_link (static, calibration)"]
  base --> cam["camera_link (static, extrinsic calibration)"]
  cam --> color["camera_color_frame → camera_color_optical_frame<br/>(realsense driver)"]
  cam --> depth["camera_depth_frame → camera_depth_optical_frame<br/>(realsense driver)"]
  cam --> cimu["camera_imu_optical_frame (D435i only, driver)"]
```

| Transform | Owner | Type | Rate | Source of truth |
|---|---|---|---|---|
| `map → odom` | `vio_slam` | dynamic | 10–30 Hz, jumps on loop closure | SLAM back-end |
| `odom → base_link` | `vio_slam` | dynamic | ≥ 30 Hz, continuous | VO/VIO front-end |
| `base_link → imu_link` | `aeris_bringup` static publisher | static | latched | `config/calibration/imu.yaml` |
| `base_link → camera_link` | `aeris_bringup` static publisher | static | latched | `config/calibration/camera_extrinsics.yaml` (Kalibr output) |
| `camera_link → *_optical_frame` | `realsense2_camera` | static | latched | factory calibration |

**Conventions.** ROS side: right-handed, metres, radians, REP-103 (FLU body, ENU-style world with x along the takeoff heading). PX4 side: NED world, FRD body. Mission JSON uses the `map` frame (already the convention in the implemented validator [V]). `px4_gateway` is the **only** place conversions happen:

| Quantity | ROS (map, FLU) → PX4 (NED, FRD) |
|---|---|
| Position | `(x, y, z)` → `(x, −y, −z)` |
| Velocity | `(vx, vy, vz)` → `(vx, −vy, −vz)` |
| Yaw | `ψ` → `−ψ` (both measured from the local x axis) |
| Quaternion | `q_ned = q_enu→ned ⊗ q ⊗ q_flu→frd` (use `px4_ros_com` frame transforms helpers [A availability in the chosen version]) |

Because the PX4 local frame is defined by EKF2 and AERIS's `map` is defined by SLAM, the gateway sends external-vision odometry and lets EKF2 fuse it (EKF2 `EKF2_EV_CTRL` and related parameters [A exact names per PX4 version]); setpoints are sent in the PX4 local frame obtained from the latest `map ↔ PX4-local` alignment estimated at takeoff and refreshed after loop closures (alignment published as a TF `map → px4_local_ned` for debugging).

**Timestamps.** All sensor messages use the driver's hardware timestamp converted to ROS time; the Pi runs `chrony` with the ground station or a GPS-free local NTP server. PX4 timestamps are converted by `px4_gateway` using PX4's `timesync_status` offset [V PX4 provides timesync]. Camera–IMU time offset is estimated by Kalibr and applied in `vio_slam`.

**Stale and inconsistent transforms.**

| Condition | Detection | Response |
|---|---|---|
| TF older than 100 ms when looked up for a control decision | `tf2` lookup with timeout 20 ms, then age check | Treat input as stale → supervisor `HOLD` |
| `map→odom` jump > 0.5 m (loop closure) | `vio_slam` publishes `MissionEvent(LOOP_CLOSURE, jump_m)` | Planners re-plan from current pose; supervisor ignores single-step position jump for geofence for 1 s but not for clearance |
| Camera–IMU offset drift (> 5 ms vs calibration) | VIO residual monitor | Health `DEGRADED`, log for recalibration |
| Frame id mismatch on a `SetpointRequest` | Supervisor checks `header.frame_id == "map"` | Reject request, `ERROR` diagnostic |
| Extrinsic file missing / hash differs from release manifest | Bring-up check | Refuse activation |

---

## 6. Mission and skill schemas [P]

> **Update 2026-10-23 [V]:** missions are open-ended. The implemented ground side uses generic skills with a free-text `target` (`search`, `inspect`, `count`, `capture`, `goto`, …) and an `indoor`/`outdoor` limit profile. `docs/drone-link-protocol.md` is the authoritative contract for the vehicle team; the maze- and person-specific skill names below are superseded where they conflict.

Schemas use JSON Schema draft 2020-12 and live in `drone_interfaces/schemas/*.schema.json`; the Python package `aeris_schemas` loads them for both the ground backend and the onboard compiler, so validation is identical on both ends. All schemas set `"additionalProperties": false`. Units are in field names (`_m`, `_s`, `_ms`, `_pct`).

The implemented ground validator [V] already enforces a subset (skills, params, altitude, geofence, capability gap, list types). Migrating it to these schemas is Milestone 2.

### 6.1 Mission request (operator → ground compiler)

```json
{
  "$id": "aeris/mission_request.schema.json",
  "type": "object",
  "required": ["request_id", "text", "operator", "created_at"],
  "properties": {
    "request_id": {"type": "string", "format": "uuid"},
    "text": {"type": "string", "minLength": 1, "maxLength": 1000},
    "context": {"type": "string", "maxLength": 4000, "description": "previous clarification Q/A"},
    "operator": {"type": "string", "maxLength": 64},
    "created_at": {"type": "string", "format": "date-time"},
    "vehicle_state": {"enum": ["on_ground", "airborne"]}
  },
  "additionalProperties": false
}
```

### 6.2 Mission plan (compiler output, signed and sent to the drone)

```json
{
  "$id": "aeris/mission_plan.schema.json",
  "type": "object",
  "required": ["schema", "mission_id", "version", "created_at", "expires_at", "frame", "goal",
               "steps", "limits", "success_criteria", "return_requirement"],
  "properties": {
    "schema": {"const": "avinya.mission/1"},
    "mission_id": {"type": "string", "format": "uuid"},
    "version": {"type": "integer", "minimum": 1},
    "created_at": {"type": "string", "format": "date-time"},
    "expires_at": {"type": "string", "format": "date-time"},
    "frame": {"const": "map"},
    "goal": {"type": "string", "maxLength": 300},
    "objectives": {"$ref": "#/$defs/shortList"},
    "constraints": {"$ref": "#/$defs/shortList"},
    "priority_order": {"$ref": "#/$defs/shortList"},
    "required_capabilities": {"type": "array", "items": {"type": "string", "pattern": "^[a-z_]+$"}},
    "safety_constraints": {"$ref": "#/$defs/shortList"},
    "success_criteria": {"$ref": "#/$defs/shortList"},
    "return_requirement": {"type": "string", "maxLength": 300},
    "limits": {
      "type": "object",
      "required": ["max_altitude_m", "min_altitude_m", "geofence_radius_m"],
      "properties": {
        "max_altitude_m": {"type": "number", "exclusiveMinimum": 0, "maximum": 10},
        "min_altitude_m": {"type": "number", "minimum": 0.2},
        "geofence_radius_m": {"type": "number", "exclusiveMinimum": 0, "maximum": 100},
        "max_speed_ms": {"type": "number", "exclusiveMinimum": 0, "maximum": 3}
      },
      "additionalProperties": false
    },
    "steps": {
      "type": "array", "minItems": 1, "maxItems": 20,
      "items": {
        "type": "object", "required": ["skill", "params"],
        "properties": {
          "skill": {"type": "string"},
          "version": {"type": "string", "description": "optional pin; default = registry's approved version"},
          "params": {"type": "object"},
          "on_failure": {"enum": ["recover", "skip", "abort", "return"], "default": "recover"}
        },
        "additionalProperties": false
      }
    }
  },
  "$defs": {"shortList": {"type": "array", "maxItems": 8, "items": {"type": "string", "maxLength": 200}}},
  "additionalProperties": false
}
```

Per-skill `params` are validated against the skill's own input schema from the registry (§6.10) in a second pass.

**Example** (shape produced by the implemented planner from the operator's example instruction [V], steps abridged):

```json
{
  "schema": "avinya.mission/1",
  "mission_id": "3f0c2b6e-8a1d-4f7e-9b52-0d7a1e5c9b11",
  "version": 1,
  "created_at": "2026-10-23T09:12:03Z",
  "expires_at": "2026-10-23T09:17:03Z",
  "frame": "map",
  "goal": "Explore the maze, map the area, locate people, and return safely.",
  "objectives": ["Map the environment", "Locate all persons", "Return to entrance"],
  "constraints": ["Stay within 15 m of entrance", "Altitude 0.3-3.0 m"],
  "priority_order": ["Crew safety", "Return to entrance", "Person detection", "Coverage"],
  "required_capabilities": ["takeoff", "explore_frontier", "inspect_person", "return_to_exit", "land"],
  "safety_constraints": ["LiDAR/depth obstacle stop overrides all plans", "Return at battery reserve"],
  "success_criteria": ["Coverage >= 95% of reachable area", "All candidates inspected", "Landed within 0.5 m of entrance"],
  "return_requirement": "Return to the entrance by the shortest known safe route and land",
  "limits": {"max_altitude_m": 3.0, "min_altitude_m": 0.3, "geofence_radius_m": 15.0, "max_speed_ms": 1.0},
  "steps": [
    {"skill": "takeoff", "params": {"altitude_m": 1.5}},
    {"skill": "explore_frontier", "params": {"radius_m": 13, "target_class": "person"}},
    {"skill": "inspect_person", "params": {}},
    {"skill": "return_to_exit", "params": {}},
    {"skill": "land", "params": {}}
  ]
}
```

Note: the implemented system [V] currently names skills `explore`, `return`, `inspect_person`, … (short mission-step names) and maps them to registry names (`explore_frontier`, `return_to_entrance`). Decision D-8 (§18) unifies naming; this document uses registry names.

### 6.3 Validation rules (both ends)

| # | Rule | Error code |
|---|---|---|
| V1 | JSON parses; schema-valid; no extra fields | `E_SCHEMA` |
| V2 | Every `skill` exists in the registry catalog, is `approved`, and (if pinned) the version matches | `E_UNKNOWN_SKILL` |
| V3 | `params` validate against the skill input schema; numbers finite | `E_PARAMS` |
| V4 | `required_capabilities` ⊆ catalog (capability gap check) | `E_CAPABILITY_GAP` |
| V5 | Dry-run in the `map` frame: altitude within limits, every reachable goal inside the geofence | `E_LIMITS` |
| V6 | `limits` are no looser than the onboard `SafetyLimits` (plan can only tighten) | `E_LIMITS_LOOSER` |
| V7 | First step is `takeoff` iff vehicle on ground | `E_PRECONDITION` |
| V8 | Battery feasibility: estimated energy (skill cost models) + reserve ≤ available | `E_BATTERY` |
| V9 | `expires_at` > now and ≤ `created_at` + 10 min; `(mission_id, version)` never executed before | `E_EXPIRED` / `E_REPLAY` |
| V10 | No GPS / geodetic fields anywhere (`lat`, `lon`, `alt_msl`) | `E_FRAME` |
| V11 | Signature valid over canonical JSON (sorted keys, no whitespace) | `E_SIGNATURE` |

The ground runs V1–V7 and V10 before showing the plan to the operator [V for V1–V5, V7, V10 partially]; the drone runs **all** rules again before `READY`.

### 6.4 Scene observation (VLM, advisory)

```json
{
  "$id": "aeris/scene_observation.schema.json",
  "type": "object",
  "required": ["scene", "target_visible", "possible_route", "uncertainties", "suggested_next_step", "confidence"],
  "properties": {
    "scene": {"enum": ["corridor", "junction", "corner", "dead_end", "room", "doorway", "stairs", "open_area", "unknown"]},
    "target_visible": {"type": "boolean"},
    "possible_route": {"enum": ["front", "left", "right", "back", "none", "unknown"]},
    "landmarks": {"type": "array", "maxItems": 5, "items": {"enum": ["doorway", "sign", "stairs", "window", "debris", "furniture"]}},
    "uncertainties": {"type": "array", "maxItems": 5, "items": {"type": "string", "maxLength": 60}},
    "suggested_next_step": {"enum": ["continue", "turn_left", "turn_right", "turn_back", "inspect", "none"]},
    "confidence": {"type": "number", "minimum": 0, "maximum": 1}
  },
  "additionalProperties": false
}
```

Example: `{"scene":"junction","target_visible":true,"possible_route":"front","landmarks":["doorway"],"uncertainties":["partial occlusion"],"suggested_next_step":"inspect","confidence":0.62}`.
Rule: enums keep the VLM's output closed-vocabulary; free text is limited to `uncertainties`. `suggested_next_step` is **logged and shown, never executed**.

### 6.5 Person detection record

```json
{
  "$id": "aeris/person_detection.schema.json",
  "type": "object",
  "required": ["id", "frame", "position", "covariance_xy", "confidence", "state", "first_seen", "last_seen", "observations"],
  "properties": {
    "id": {"type": "string", "pattern": "^P-[0-9]{4}$"},
    "frame": {"const": "map"},
    "position": {"type": "object", "required": ["x", "y", "z"],
                 "properties": {"x": {"type": "number"}, "y": {"type": "number"}, "z": {"type": "number"}}},
    "covariance_xy": {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4},
    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
    "state": {"enum": ["potential", "inspected"]},
    "verification": {"enum": ["unverified", "verified", "rejected"], "default": "unverified",
                     "description": "set only by an authenticated operator on the ground"},
    "first_seen": {"type": "string", "format": "date-time"},
    "last_seen": {"type": "string", "format": "date-time"},
    "observations": {"type": "integer", "minimum": 1},
    "evidence": {"type": "array", "items": {"type": "string", "description": "observation ids / image refs"}}
  },
  "additionalProperties": false
}
```

### 6.6 Navigation objective

```json
{"$id": "aeris/navigation_objective.schema.json", "type": "object",
 "required": ["objective_id", "kind", "goal", "travel_cost_m", "information_gain", "score", "reasons"],
 "properties": {
   "objective_id": {"type": "string"},
   "kind": {"enum": ["explore_frontier", "inspect", "return", "navigate"]},
   "goal": {"type": "object", "required": ["x", "y", "z"]},
   "travel_cost_m": {"type": "number", "minimum": 0},
   "information_gain": {"type": "number", "minimum": 0},
   "score": {"type": "number"},
   "reasons": {"type": "array", "items": {"enum": ["largest_reachable_unexplored_region", "lowest_travel_cost",
     "person_candidate_nearby", "return_budget", "operator_priority", "balanced_gain_vs_cost"]}}},
 "additionalProperties": false}
```

### 6.7 Skill execution request

```json
{"$id": "aeris/skill_execution_request.schema.json", "type": "object",
 "required": ["request_id", "skill", "params", "requested_by", "timeout_s"],
 "properties": {
   "request_id": {"type": "string", "format": "uuid"},
   "skill": {"type": "string"}, "version": {"type": "string"},
   "params": {"type": "object"},
   "requested_by": {"enum": ["mission_executive", "operator"]},
   "timeout_s": {"type": "number", "exclusiveMinimum": 0, "maximum": 1800}},
 "additionalProperties": false}
```

Operator-requested single skills are wrapped by the ground into a one-step Mission Plan, so they pass §6.3 like any mission (this is how the implemented `/api/skills/execute` works [V]).

### 6.8 Mission status (drone → ground)

```json
{"$id": "aeris/mission_status.schema.json", "type": "object",
 "required": ["mission_id", "state", "timestamp"],
 "properties": {
   "mission_id": {"type": "string"},
   "state": {"enum": ["IDLE", "VALIDATING", "READY", "EXECUTING", "REPLANNING", "SAFE_HOLD", "COMPLETE", "ABORTED"]},
   "timestamp": {"type": "string", "format": "date-time"},
   "active_step": {"type": "integer"}, "active_skill": {"type": "string"},
   "detail": {"type": "string", "maxLength": 300},
   "coverage_pct": {"type": "number"}, "persons_potential": {"type": "integer"},
   "evidence": {"type": "object", "description": "present on COMPLETE/ABORTED",
     "properties": {"coverage_pct": {"type": "number"}, "return_error_m": {"type": "number"},
       "persons_detected": {"type": "integer"}, "duration_s": {"type": "number"},
       "min_clearance_m": {"type": "number"}, "safety_interventions": {"type": "integer"}}}},
 "additionalProperties": false}
```

These map 1:1 onto the `mission_status` link message already handled by the backend [V].

### 6.9 Candidate improvement proposal and evaluation report

```json
{"$id": "aeris/candidate_proposal.schema.json", "type": "object",
 "required": ["candidate_id", "kind", "parent_version", "created_by", "artefact", "motivation", "lineage"],
 "properties": {
   "candidate_id": {"type": "string", "pattern": "^CAND-[0-9]{4}$"},
   "kind": {"enum": ["parameter_set", "code_patch"]},
   "parent_version": {"type": "string"},
   "created_by": {"enum": ["genetic_algorithm", "llm_codegen", "engineer"]},
   "artefact": {"type": "object", "description": "params dict, or {patch_sha256, files[], diff_ref}"},
   "allowed_modules": {"type": "array", "items": {"type": "string"}},
   "motivation": {"type": "string", "description": "failure ids or objective"},
   "lineage": {"type": "array", "items": {"type": "string"}}},
 "additionalProperties": false}
```

```json
{"$id": "aeris/evaluation_report.schema.json", "type": "object",
 "required": ["candidate_id", "baseline_version", "suite", "seeds", "metrics", "gates", "verdict"],
 "properties": {
   "candidate_id": {"type": "string"}, "baseline_version": {"type": "string"},
   "suite": {"enum": ["unit", "integration", "sim_train", "sim_heldout", "regression", "failure_injection", "hil"]},
   "seeds": {"type": "array", "items": {"type": "integer"}},
   "metrics": {"type": "object", "description": "per-metric {baseline, candidate, delta, ci95}"},
   "gates": {"type": "array", "items": {"type": "object", "required": ["id", "passed"],
     "properties": {"id": {"type": "string"}, "passed": {"type": "boolean"}, "detail": {"type": "string"}}}},
   "verdict": {"enum": ["pass", "fail", "inconclusive"]},
   "artefacts": {"type": "array", "items": {"type": "string"}}},
 "additionalProperties": false}
```

### 6.10 Generic skill contract

Each approved skill ships `manifest.yaml` + implementation + tests:

```yaml
name: explore_frontier
version: 2.1.0
description: Repeatedly select and fly to the best reachable frontier.
action_type: drone_interfaces/action/ExploreFrontier
input_schema:            # JSON Schema of params
  type: object
  properties:
    radius_m: {type: number, minimum: 1, maximum: 50}
    duration_s: {type: number, minimum: 0, maximum: 1800}
    target_class: {enum: ["", "person"]}
  required: [radius_m]
  additionalProperties: false
preconditions: [airborne, localization.nominal, map.available, battery.above_return_reserve]
required_capabilities: [depth_camera, vio_slam, occupancy_map]
outputs: {coverage_pct: number, frontiers_remaining: integer}
timeout_s: 900
cancellation: stop_at_current_pose        # stop_at_current_pose | complete_segment | immediate_hold
cost_model: {energy_wh_per_m: 0.06, overhead_s: 5}   # used by V8
failure_codes:
  20: NO_REACHABLE_FRONTIER     # treated as success when the goal is "explore all"
  21: LOCALIZATION_DEGRADED
  22: PATH_BLOCKED
  23: TIMEOUT
  24: BATTERY_RESERVE
safety_requirements: [never_command_setpoints_directly, respects_geofence, min_clearance_m>=0.45]
tests:
  unit: tests/test_explore_frontier.py
  sim_scenarios: [unknown_maze, dead_ends, blocked_corridor]
  acceptance: {coverage_pct: ">=95", collisions: "==0"}
release: {signed_by: "<release key id>", evidence_sha256: "<hash of evaluation report>"}
```

Universal failure codes: `0 SUCCESS`, `1 CANCELLED`, `2 TIMEOUT`, `3 PRECONDITION_FAILED`, `4 SAFETY_REJECTED`; 10–99 are skill-specific.

### 6.11 Core skill set

| Skill | Inputs | Preconditions | Outputs | Timeout | Cancel | Skill-specific failures | Implemented by |
|---|---|---|---|---|---|---|---|
| `takeoff` | `altitude_m` 0.3–3 | landed, armed-able, loc NOMINAL | reached altitude | 20 s | land | 30 ARM_REFUSED, 31 CLIMB_TIMEOUT | px4_gateway via supervisor |
| `explore_frontier` | see manifest | airborne, map | coverage, remaining | 900 s | stop at pose | 20–24 | exploration_planner |
| `navigate_to_goal` | `x,y,z` (map) or `dx_m,dy_m,dz_m` | airborne, goal in geofence | final pose error | 120 s | stop at pose | 40 UNREACHABLE, 22 PATH_BLOCKED | exploration + local planner |
| `inspect_person` | `person_id` (optional = all uninspected) | ≥ 1 candidate | candidate states | 180 s | stop | 50 NO_CANDIDATE, 51 STANDOFF_INFEASIBLE | executive + person_detector |
| `record_landmark` | `label` | loc NOMINAL | landmark id | 10 s | n/a | 60 MAP_WRITE_FAILED | vio_slam |
| `relocalize` | `max_time_s` | airborne or landed | health after | 30 s | hold | 70 NOT_RECOVERED | vio_slam |
| `recover_from_blockage` | `blocked_segment` | BLOCKED result | new path or none | 30 s | hold | 80 NO_ALTERNATIVE | exploration_planner |
| `return_to_exit` | `target: entrance|exit` | route known | return error | 300 s | hold | 90 ROUTE_BLOCKED, 24 BATTERY_RESERVE | exploration + local planner |
| `hold_position` | `duration_s` | airborne | — | duration+5 | n/a | — | supervisor |
| `land` | — | airborne | landed | 30 s | none (cannot cancel) | 100 ZONE_OBSTRUCTED | px4_gateway |

Skills are composed by the behaviour tree, never by copying logic: e.g. `return_to_exit` = `navigate_to_goal(entrance)` with `recover_from_blockage` as its fallback, both reused by `inspect_person`.

---

## 7. End-to-end sequence diagrams [P]

### 7.1 Scenario 1 — Natural-language mission

```mermaid
sequenceDiagram
  autonumber
  actor Op as Operator
  participant UI as Website
  participant BE as Backend
  participant LLM as Ollama (Gemma 4)
  participant VAL as aeris_schemas (ground)
  participant MI as mission_interface
  participant MC as mission_compiler (onboard)
  participant MX as mission_executive
  Op->>UI: "Enter the maze, explore, find people, return"
  UI->>BE: POST /api/missions/plan
  BE->>LLM: /api/chat (system prompt + schema, temp 0.2)
  alt reply is a clarification
    LLM-->>BE: {"clarification": "..."}
    BE-->>UI: needs_clarification
  else plan
    LLM-->>BE: plan JSON
    BE->>VAL: V1–V7, V10
    VAL-->>BE: ok | errors
    BE-->>UI: draft (or invalid + errors)
    Op->>UI: Approve (operator token)
    UI->>BE: POST /api/missions/approve
    BE->>MI: signed {"type":"mission"} over /ws/drone
    MI->>MC: ValidateMission (V1–V11)
    MC-->>MI: ok + compiled tree
    MI-->>BE: ack accepted
    MI->>MX: ExecuteMission(plan, sig)
    MX-->>MI: feedback MissionStatus (VALIDATING→READY→EXECUTING)
    MI-->>BE: mission_status …
  end
```

| Step | Owner | Timeout | Fallback |
|---|---|---|---|
| LLM call | Backend | `OLLAMA_TIMEOUT` (300 s on the current CPU laptop [V]; target ≤ 30 s on a GPU workstation [P]) | 1 retry with validator errors fed back; then "planner unavailable", operator may use a template plan |
| Ground validation | Backend | 1 s | Reject; show errors; never auto-fix |
| ACK | Backend | 5 s [V implemented] | `ACK_TIMEOUT`; operator may cancel or retry (same `mission_id`, `version`+1) |
| Onboard validation | mission_compiler | 2 s | NACK with codes; drone stays `IDLE` |
| Execution start | mission_executive | waits for supervisor `ready_for_mission` ≤ 10 s | `ABORTED: PRECONDITION_FAILED` |

### 7.2 Scenario 2 — GPS-denied exploration loop

```mermaid
sequenceDiagram
  autonumber
  participant CAM as realsense2_camera
  participant IMU as IMU (D435i or PX4)
  participant VS as vio_slam
  participant EP as exploration_planner
  participant LP as local_planner
  participant SS as safety_supervisor
  participant GW as px4_gateway
  participant PX4 as PX4 / EKF2
  loop 30 Hz
    CAM->>VS: colour + depth
    IMU->>VS: imu
    VS->>VS: odom→base_link, health
    VS->>GW: /aeris/odom
    GW->>PX4: vehicle_visual_odometry (NED)
  end
  loop 1 Hz
    VS->>EP: occupancy grid (map)
    EP->>EP: frontiers → score → objective
    EP->>LP: FollowPath(global path)
  end
  loop 20 Hz
    LP->>SS: SetpointRequest (map)
    SS->>SS: invariants INV-01…INV-12
    SS->>GW: approved setpoint (50 Hz, last approved repeated)
    GW->>PX4: offboard_control_mode + trajectory_setpoint
  end
```

Decision ownership: frontier choice — `exploration_planner`; trajectory — `local_planner`; acceptance — `safety_supervisor`; attitude/thrust — PX4. Timeouts: odom > 100 ms stale or setpoint request > 200 ms stale → supervisor holds the last safe position; offboard heartbeat lost > 0.5 s (PX4 parameter `COM_OF_LOSS_T` [A]) → PX4 failsafe.

### 7.3 Scenario 3 — Person detection

```mermaid
sequenceDiagram
  autonumber
  participant CAM as camera
  participant PD as person_detector
  participant VS as vio_slam (TF)
  participant VLM as vlm_reasoner
  participant MX as mission_executive
  participant MI as mission_interface
  participant BE as Backend / Operator
  CAM->>PD: colour + depth (10 Hz)
  PD->>PD: detect → track (IoU+Kalman)
  PD->>VS: lookup map←camera_optical at stamp
  PD->>PD: back-project depth median → map pose + covariance
  PD->>PD: track confidence ≥ 0.5 for ≥ 3 frames?
  PD->>MX: PersonCandidate (POTENTIAL)
  PD->>VLM: keyframe request (best box crop)
  VLM-->>MX: SceneObservation (advisory, may raise/lower nothing automatically)
  MX->>MX: policy: queue inspect_person if mission priority includes persons
  MX->>MI: MissionEvent PERSON_POTENTIAL
  MI->>BE: status + person record
  BE->>BE: operator reviews evidence → verified / rejected (ground-only state)
```

Timeouts: TF lookup 20 ms → candidate deferred; VLM 3 s → skipped. Fallback: without depth at the box, the candidate is published with `covariance` ≥ (2 m)² and labelled `position uncertain`; `inspect_person` approaches to re-measure.

### 7.4 Scenario 4 — Blocked corridor

```mermaid
sequenceDiagram
  autonumber
  participant CP as camera_perception
  participant LP as local_planner
  participant SS as safety_supervisor
  participant EP as exploration_planner
  participant MX as mission_executive
  CP->>LP: free-space sector closed < min_clearance
  CP->>SS: same sectors
  SS->>SS: INV-03 would be violated → reject forward setpoints
  LP-->>EP: FollowPath result BLOCKED (≤ 200 ms)
  EP->>EP: mark segment blocked in costmap (persist 120 s, decay)
  EP->>MX: skill failure 22 PATH_BLOCKED
  MX->>EP: recover_from_blockage(blocked_segment)
  EP->>EP: back off 1 m, replan A* without segment
  alt alternative path exists
    EP->>LP: FollowPath(new path)
    MX->>MX: state REPLANNING → EXECUTING
  else no alternative
    EP->>EP: choose next frontier (exclude blocked region)
    opt no frontier and return route blocked
      MX->>SS: HOLD + operator alert (RETURN impossible)
    end
  end
```

Timeouts: recovery ≤ 30 s, else `80 NO_ALTERNATIVE`. A blocked **exit** escalates to the operator with options: wait, alternative exit if mapped, land in a mapped open area.

### 7.5 Scenario 5 — Localisation failure

```mermaid
sequenceDiagram
  autonumber
  participant VS as vio_slam
  participant SS as safety_supervisor
  participant GW as px4_gateway
  participant MX as mission_executive
  VS->>SS: health DEGRADED (σ > 0.3 m or features < 60)
  SS->>MX: SafetyState CAUTION (speed limit halved)
  VS->>SS: health LOST
  SS->>GW: hold current setpoint (zero velocity)
  SS->>MX: SafetyState HOLD
  MX->>VS: Relocalize (hover, slow yaw sweep ±45°, max 15 s)
  alt recovered (NOMINAL for 2 s)
    VS-->>MX: success
    MX->>SS: RESUME
    MX->>MX: replan from current pose
  else not recovered
    VS-->>MX: 70 NOT_RECOVERED
    MX->>SS: LAND
    SS->>GW: land at current position
  end
```

Note on what "hold" means without localisation: position hold in PX4 depends on a valid position estimate; if EKF2 rejects external vision, PX4 falls back to its own failsafe (altitude hold / land per `COM_POS_FS_*` / `NAV_DLL_ACT` style parameters) [A — parameter names and behaviour to verify on the target firmware in M8]. The supervisor therefore escalates to `LAND` quickly (default 15 s) rather than attempting long hovers without position.

### 7.6 Scenario 6 — Code improvement

```mermaid
sequenceDiagram
  autonumber
  participant EL as experience_logger
  participant IM as improvement_manager
  participant SBX as Sandbox (container, no network)
  participant SIM as simulation_manager
  participant ENG as Human reviewer
  participant REG as Release registry
  EL->>IM: experience record (bag, journal, versions)
  IM->>IM: classify failure, build reproducible scenario (seed + world + bag replay)
  IM->>SIM: reproduce on baseline → failure confirmed?
  IM->>SBX: generate candidate (LLM patch limited to allowed modules)
  SBX->>SBX: ruff, mypy, bandit, unit tests, interface checks
  SBX->>SIM: train seeds → held-out seeds → regression → failure injection
  SIM-->>IM: evaluation reports
  IM->>ENG: diff + reports + lineage
  ENG->>REG: approve → sign release (offline key)
  REG-->>REG: version x.y.z+1 with evidence hash, previous kept for rollback
```

Timeouts: sandbox job 30 min; simulation suite 4 h budget. Fallback: any gate fails → candidate archived as `failed` with reports; no partial promotion.

---

## 8. LLM / VLM inference architecture

### 8.1 Model roles and candidates

| Role | Where | Candidate models [A unless measured] | Measured | Notes |
|---|---|---|---|---|
| Mission interpretation + JSON | Ground | Gemma 4 E4B (current), Gemma 4 E2B, Qwen3-4B/1.7B (previous plan), Gemma 4 26B MoE on a GPU workstation | **E4B on laptop CPU: ≈ 9 tok/s, 2 min 55 s per full plan, valid JSON with schema-constrained decoding [V]** | Gemma 4 is Apache-2.0 [V source §17] |
| Scene understanding (VLM) | Pi 5 / Jetson | SmolVLM2-500M (team's choice), Gemma 4 E2B (multimodal) | none yet | Must meet 0.5–2 Hz; measure in M7 |
| Person detection | Pi 5 | YOLOX-Nano/Tiny (Apache-2.0), NanoDet-Plus (Apache-2.0), SSD-MobileNetV2; *avoid Ultralytics YOLO unless AGPL-3.0 / enterprise licence is acceptable* | none yet | Conventional CV, not a VLM |
| Spatial reasoning | — | **Not a model task.** Geometry from depth + SLAM | — | VLM only labels scenes |
| Code generation | Workstation | Gemma 4 26B/31B, Qwen-coder class models, or remote API | none yet | Offline only, sandboxed |
| GA support | Workstation | none (GA is classical); LLM optional for proposing parameter ranges | — | |

**Selection rule [P]:** a model is adopted for a role only after the benchmark harness (`tools/bench_models.py`, M7) records on the *target hardware*: p50/p95 latency, peak RAM, JSON-validity rate over the 200-prompt mission corpus (≥ 98 %), task accuracy on the labelled set, and power draw where relevant. Parameter count is not a criterion.

### 8.2 Adapter interface [P]

```python
class ModelAdapter(Protocol):
    model_id: str                      # e.g. "ollama:gemma4:e4b"
    def health(self) -> Health: ...    # reachable, model loaded, memory headroom
    def generate_json(self, system: str, user: str, schema: dict, *,
                      images: list[bytes] = (), timeout_s: float,
                      max_tokens: int) -> AdapterResult: ...

@dataclass
class AdapterResult:
    ok: bool
    json: dict | None
    raw_text: str
    latency_ms: int
    tokens_out: int
    error: str | None                  # TIMEOUT | INVALID_JSON | SCHEMA | UNAVAILABLE
```

Implementations: `OllamaAdapter` [V exists in a simpler form], `LlamaCppAdapter`, `OnnxVlmAdapter` (SmolVLM2), `RemoteAdapter` (optional, disabled by default; only for the ground planner, never for onboard perception; requires an explicit config flag and logs that mission text left the station).

### 8.3 Policies

| Policy | Ground planner | Onboard VLM |
|---|---|---|
| Decoding | Schema-constrained (`format` = JSON Schema), temperature 0.2 [V] | Schema-constrained where the runtime supports it; temperature 0 |
| Retry | 1 retry with the validator errors appended; then fail visibly | 1 retry on invalid JSON; then drop the frame |
| Timeout | 300 s laptop CPU [V], 30 s target on GPU [P] | 3 s hard; inference cancelled |
| Output budget | ≤ 2 048 tokens, brevity instructions in prompt [V] | ≤ 128 tokens |
| Memory | Ollama `num_ctx` 4096 [V]; keep model resident (`keep_alive`) | Pi 5 8 GB [A]: VLM ≤ 1.5 GB RSS; refuse to load if free RAM < 2 GB |
| Confidence | Not trusted; validator decides | Self-reported confidence logged but capped at 0.7 unless corroborated by `person_detector` |
| Unavailable | No new missions; running missions unaffected | Perception continues without scene labels |
| Replacement | Change `OLLAMA_MODEL`; rerun mission corpus; must meet the selection rule | New model id in `vlm.yaml`; shadow mode for 5 flights before use in the UI |

### 8.4 VLM frame selection and scheduling [P]

1. Candidates: keyframes from `vio_slam` (new place), frames with a person detection ≥ 0.4, frames at junctions from `camera_perception`.
2. Rate limiter: max 2 Hz, min 0.5 Hz while moving; skip if previous inference still running (no queueing — stale observations are worthless).
3. Pre-processing: colour frame resized to 384×384 (SmolVLM2 native tile size [A]) letter-boxed; blur metric < threshold → skip.
4. Prompt includes the compact `/aeris/state/summary` (pose, clearances, localisation quality, current goal) — same inputs as the team's VLM note [V].
5. CPU affinity on Pi 5: VLM pinned to cores 2–3, control-path nodes to cores 0–1 with `SCHED_FIFO` for `safety_supervisor` and `px4_gateway` [P].

### 8.5 Measured planner latency and its consequence [V → P]

On the current laptop, a full plan takes ~3 minutes. Acceptable for pre-flight planning, not for in-flight replanning. Therefore: (a) the LLM is **never** in the in-flight loop — replanning happens inside the approved plan by deterministic planners; (b) recommended ground hardware for field use is a GPU workstation or laptop (target ≤ 30 s), or Gemma 4 E2B if its JSON-validity rate passes the selection rule (decision D-5).

---

## 9. Localisation, mapping and exploration design

### 9.1 Sensor reality check [V]

- The **Intel RealSense D435 has no IMU; the D435i does** [V vendor documentation]. The project lists a D435. VIO therefore needs either a D435i or the PX4 IMU (`sensor_combined`) time-synchronised across the DDS link, which adds latency and jitter [A: expected 2–10 ms jitter; measure in M5].
- The Hackster reference build uses a D435i + Jetson Orin Nano + PX4 v1.15.4 + Isaac ROS Visual SLAM, fusing VIO into EKF2 [V]. Isaac ROS (cuVSLAM) requires NVIDIA GPU hardware and therefore does not run on a Raspberry Pi 5 [V platform requirement].

### 9.2 Localisation options

| Option | Platform | Inputs | Licence | Integration cost | Recommendation |
|---|---|---|---|---|---|
| RTAB-Map (`rtabmap_ros`) RGB-D odometry + SLAM | Pi 5 (CPU) | RGB-D (+ IMU optional) | BSD-3 [A verify] | Low: ROS 2 packages exist for Humble/Jazzy [A] | **Phase 1 default on Pi 5** [P] |
| OpenVINS | Pi 5 | mono/stereo + IMU | GPL-3.0 [A] | Medium; strong VIO, needs good IMU sync | Alternative if D435i available |
| VINS-Fusion | Pi 5 | stereo/IR + IMU | GPL-3.0 [A] | Medium-high; ROS 1 upstream, community ROS 2 ports | Not recommended initially |
| Isaac ROS Visual SLAM (cuVSLAM) | Jetson Orin | stereo IR + IMU | Apache-2.0 wrapper, NVIDIA proprietary library [A] | Low on Jetson (reference tutorial exists [V]) | **Phase 2** when moving to Jetson |
| PX4 EKF2 with optical flow + rangefinder | FC | flow sensor | BSD-3 | Hardware change | Fallback for hover stability; not a map |

**Proposal [P]:** Phase 1 = RTAB-Map RGB-D odometry at 424×240@30 Hz depth, colour 640×480@15 Hz, feeding (a) TF/odometry for planners and (b) `vehicle_visual_odometry` into EKF2, which fuses it with the Pixhawk IMU. This works with a D435 (no camera IMU) because inertial fusion happens in EKF2. Upgrade path: D435i + Jetson + cuVSLAM with no interface change (same topics/TF).

### 9.3 Localisation-quality monitoring

`vio_slam` normalises backend signals into `LocalizationHealth`:

| State | Condition (any) [P thresholds, tune in M5] | System response |
|---|---|---|
| NOMINAL | features ≥ 120, σ ≤ 0.15 m, IMU gap < 20 ms, odom age < 50 ms | normal limits |
| DEGRADED | features 60–120, σ 0.15–0.3 m, loop-closure residual > 0.3 m, image_quality low | speed × 0.5, no new frontier farther than 3 m, prefer known space |
| LOST | features < 60 for 0.5 s, σ > 0.3 m, odom age > 200 ms, EKF2 rejects EV | HOLD → `relocalize` → LAND (§7.5) |

### 9.4 Mapping

- **2D occupancy grid** at 0.10 m resolution in a 0.5 m slab around flight altitude, used for frontiers and global planning (indoor maze assumption: corridors are vertical-walled) [A].
- **3D voxel map** (RTAB-Map cloud or OctoMap at 0.10 m) for clearance above/below and visualisation.
- **Persistence:** `map/save` writes the RTAB-Map database + occupancy PGM/YAML + frontier state into `~/aeris/maps/<mission_id>/` at 30 s intervals and at mission end; `map/load` supports relocalising into a saved map after a reboot (same environment).
- Map size budget on Pi 5: ≤ 1.5 GB DB per 30-minute mission [A; measure].

### 9.5 Exploration and objective selection

Frontiers = free cells adjacent to unknown cells, clustered (min 0.5 m). For each reachable cluster *f*:

```
gain(f)   = unknown_area_visible_from(f) [m²]        (ray-cast in the grid, camera FOV 87° [A D435 depth FOV])
cost(f)   = path_length(current → f) [m] + 0.5 · |Δyaw| [rad·m]
risk(f)   = α · (1 − localisation_quality_along_path) + β · narrowness(f)
person(f) = 1 if an uninspected candidate within 3 m of path else 0
score(f)  = w_g · gain − w_c · cost − w_r · risk + w_p · person
```

Constraints (hard, evaluated before scoring): `return_cost(f) + cost(f)` converted to energy must leave ≥ reserve battery; frontier inside geofence; clearance along path ≥ 0.45 m.

Weights `w_*` are exactly the genome of Workflow A (§11.1), bounded so the GA cannot remove the hard constraints. Every published objective lists the observable reasons (`largest_reachable_unexplored_region`, `lowest_travel_cost`, `person_candidate_nearby`, `return_budget`) — the same explanation style the website's Exploration Planner page already renders [V].

### 9.6 Dead ends, recovery, return and battery

| Situation | Detection | Behaviour |
|---|---|---|
| Dead end | corridor observation: walls on 3 sides within 1.5 m and no frontier ahead | mark cluster closed; next frontier; never re-enter unless person candidate |
| Planner deadlock (oscillating between two frontiers) | same two objectives alternate ≥ 3 times in 60 s | hysteresis: keep current objective until reached or 1.5× cost |
| Dynamic obstacle | free-space sector closes then reopens within 3 s | stop, wait up to 5 s, then treat as blocked |
| Return planning | continuously maintained shortest known path to entrance (Dijkstra on explored free space) | `return_to_exit` uses it; recomputed after each loop closure |
| Battery-aware termination | `remaining_wh − return_energy(current) ≤ reserve_wh` (reserve 20 % default) | executive pre-empts the tree with `return_to_exit` + `land`, logs `BATTERY_RESERVE` |
| Mission-time limit | `elapsed ≥ plan.max_duration_s` (optional field) | same as battery termination |

The balance between coverage, persons, time, uncertainty and return safety is therefore: return safety and the hard limits are **constraints** (never traded); persons are a **priority bonus** in the score; coverage vs time vs uncertainty are **weighted terms** tuned offline.

---

## 10. Safety and failure analysis [P]

### 10.1 Flight-control and safety layer responsibilities

| Function | Owner | Mechanism |
|---|---|---|
| Stabilisation, motor mixing | PX4 | unchanged firmware; parameters version-controlled in `config/px4/params_<airframe>.params` |
| Arm / takeoff / land | `px4_gateway` on request from `safety_supervisor` | `VehicleCommand` (`VEHICLE_CMD_COMPONENT_ARM_DISARM`, `NAV_TAKEOFF`, `NAV_LAND`, `DO_SET_MODE` offboard) [V command ids used in reference repo] |
| Return | AERIS `return_to_exit` skill (map-based); PX4 RTL is **not** usable indoors without GPS home semantics [A] | supervisor `RETURN` state drives the skill; if the skill fails → `LAND` |
| Setpoint generation | `local_planner` (requests) → supervisor (approval) → gateway | position + velocity + yaw in `map`, converted to NED |
| Flight-envelope constraints | supervisor (soft, earlier) + PX4 (`MPC_XY_VEL_MAX`, `MPC_Z_VEL_MAX_UP`, tilt limits) | both layers configured, supervisor limits strictly tighter |
| Command validation | supervisor | invariants §10.3 |
| Obstacle avoidance | local planner (planning) + supervisor INV-03 (veto) | depth free-space sectors; PX4 collision prevention (`CP_DIST`) optional second layer [A] |
| Watchdogs | supervisor | per-input freshness + node heartbeats via `/diagnostics` |
| Manual override | RC transmitter | mode switch to POSITION/ALTITUDE/LAND and kill switch; any RC mode change exits offboard and the supervisor goes `DISARMED`-observing, refusing to re-enter offboard without an operator request |
| Battery failsafe | supervisor (mission-level reserve) + PX4 (`BAT_LOW_THR`, `BAT_CRIT_THR`, `COM_LOW_BAT_ACT`) | PX4 thresholds set below the supervisor's |
| Communication failsafe | ground link: executive `link_loss_policy`; RC loss: PX4 `NAV_RCL_ACT`; companion loss: PX4 offboard-loss | layered |

### 10.2 FMEA

Severity: **S4** catastrophic (collision/fly-away/injury), **S3** hazardous (crash likely, mission lost), **S2** major (mission degraded), **S1** minor.

| # | Failure | Sev | Detection | Mitigation | Fallback | Recovery condition |
|---|---|---|---|---|---|---|
| F1 | VLM misinterpretation (e.g. "path clear" through debris) | S2 | Cross-check vs depth free space; disagreement counter | VLM has no edge into control (§2.3); outputs advisory | Ignore VLM | Automatic; logged for review |
| F2 | LLM invalid JSON | S1 | Schema validation | Constrained decoding [V], 1 retry | Operator re-phrases / template plan | Valid plan produced |
| F3 | Hallucinated / unavailable skill | S2 | V2, V4 capability-gap check [V on ground] | Closed skill enum in decoding schema [V] | Plan rejected with error | Operator edits task |
| F4 | Camera disconnection | S3 | No frames > 200 ms; USB error | Retained USB, strain relief; driver auto-reconnect | HOLD → LAND after 5 s | Frames resume and loc NOMINAL ≥ 2 s (only while on ground: re-arm required) |
| F5 | Depth sensor failure / invalid depth | S3 | Valid-pixel ratio < 30 % | Treat unknown as occupied | Speed 0.2 m/s, then HOLD → LAND | Valid ratio > 60 % for 2 s |
| F6 | IMU data loss | S4 | PX4 sensor health; VIO IMU gap > 50 ms | PX4 redundant IMUs [A airframe] | PX4 failsafe; supervisor LAND | Firmware-level; mission aborted |
| F7 | SLAM drift | S3 | Loop-closure residual; σ growth; map-wall double-image check | Keyframe density, loop closures, slower speed in DEGRADED | DEGRADED limits; relocalise | Residual < 0.3 m after closure |
| F8 | Localisation loss | S3 | Health LOST (§9.3) | Feature-rich lighting, exposure control | HOLD → relocalize → LAND | NOMINAL ≥ 2 s within 15 s |
| F9 | Planner deadlock | S2 | Objective oscillation detector; no progress 30 s | Hysteresis; blacklist after 3 attempts | Next frontier; else return | Progress resumes |
| F10 | Blocked exit | S3 | Return path infeasible (§7.4) | Map alternative routes during exploration | HOLD + operator; land in largest mapped open area if battery < reserve | Operator decision |
| F11 | Low battery | S3 | Energy model vs return energy | Pre-emptive return at reserve | PX4 critical action (land) | — |
| F12 | PX4 communication loss (companion ↔ FC) | S4 | `vehicle_status` age > 0.5 s at gateway; PX4 offboard loss | Wired UART, checked connectors | PX4 offboard-loss action (hold → land) [A param] | Link back; operator must re-approve offboard |
| F13 | Unexpected generated-code behaviour | S4 | Sandbox tests, sim gates, HIL, shadow mode | Code-gen never touches flight-critical packages; signed releases only (§11.4) | Rollback to previous release | Release passes full gate set |
| F14 | Failed simulation validation | S2 | Evaluation report verdict | No promotion on fail | Candidate archived | New candidate |
| F15 | Incorrect person localisation | S3 (human impact) | Covariance; disagreement between track observations > 1 m | Depth median, multi-view triangulation, inspect_person re-measure | Mark "position uncertain", show covariance ellipse | Re-inspection reduces σ < 0.5 m |
| F16 | Ground-link compromise / spoofed mission | S4 | HMAC failure, replay checks | HMAC-SHA256, msg_id/sent_at/expiry [V], SROS2 onboard [P] | Drop + fault report | Key rotation |
| F17 | Supervisor or gateway crash | S4 | Heartbeat to PX4 stops | systemd restart; supervisor is small C++ | PX4 offboard-loss failsafe | Landed, investigation |

### 10.3 Safety invariants (no LLM, VLM, plan or operator text can override) [P]

| Id | Invariant | Enforced by |
|---|---|---|
| INV-01 | Only `safety_supervisor` publishes `/aeris/setpoint/approved`; only `px4_gateway` publishes `/fmu/in/*` (SROS2 access control) | SROS2 policy + launch graph check |
| INV-02 | Every approved setpoint is inside the geofence (radius from `map` origin) and altitude band | supervisor |
| INV-03 | Commanded motion never reduces clearance below `min_clearance_m` (0.45 m default; never lower than 0.35 m in any config) | supervisor using free-space sectors |
| INV-04 | Horizontal speed ≤ `max_speed_ms` (1.0 m/s default indoor); ≤ 50 % in DEGRADED | supervisor + PX4 limits |
| INV-05 | No motion setpoint is approved when any required input is stale (odom 100 ms, free space 100 ms, health 200 ms, PX4 status 500 ms) | supervisor watchdog |
| INV-06 | Localisation LOST ⇒ no translation commands except descent | supervisor |
| INV-07 | Battery below return reserve ⇒ only RETURN/LAND accepted | supervisor |
| INV-08 | Mission limits can only tighten onboard limits, never loosen (V6) | compiler + supervisor |
| INV-09 | A mission executes only if signed, unexpired, unique `(mission_id, version)` and re-validated onboard | mission_interface + compiler |
| INV-10 | RC transmitter input always supersedes offboard | PX4 configuration (verified in HIL) |
| INV-11 | Skills loaded only from `skills/approved/` with valid release signature | skill_registry |
| INV-12 | No generated or candidate code runs on the aircraft image | release pipeline; aircraft image built only from tagged releases |

---

## 11. Genetic optimisation and code-generation architecture [P]

The four ideas the spec asks to distinguish:

| Concept | What changes | Where it runs | Reaches the aircraft when |
|---|---|---|---|
| Learning from experience | Nothing automatically; logs become reproducible test scenarios and statistics | Workstation | Never directly |
| Parameter optimisation (GA) | Values inside bounded, pre-declared ranges in YAML (e.g. score weights) | Workstation sim | After gates + human approval, as a parameter release |
| Code generation | Source code of approved modules (Python skills, planner scoring) | Sandbox + sim | After stricter gates + human approval, as a software release |
| Validated release | A signed, versioned bundle (code + params + evidence) | Built in CI | Installed by an engineer on the ground, never over the air in flight |

### 11.1 Workflow A — genetic optimisation

**Genome** (all bounded; bounds live in `improvement_manager/config/genome.yaml`):

| Gene | Range | Baseline |
|---|---|---|
| `w_gain` | 0.2 – 3.0 | 1.0 |
| `w_cost` | 0.2 – 3.0 | 1.0 |
| `w_risk` | 0.0 – 2.0 | 0.5 |
| `w_person` | 0.0 – 5.0 | 2.0 |
| `frontier_min_cluster_m` | 0.3 – 1.5 | 0.5 |
| `objective_hysteresis` | 1.0 – 2.0 | 1.5 |
| `cruise_speed_ms` | 0.3 – `max_speed_ms` | 0.8 |
| `blocked_segment_ttl_s` | 30 – 300 | 120 |
| `revisit_penalty` | 0.0 – 1.0 | 0.2 |
| **Not in genome** | `min_clearance_m`, geofence, altitude, battery reserve, watchdog timeouts | fixed safety parameters |

**Fitness** (per scenario run *r*, averaged over seeds; higher is better):

```
F = 0.40 · coverage_r/100
  + 0.20 · persons_found_r / persons_placed_r
  + 0.15 · (1 − time_r / time_budget)
  + 0.10 · (1 − energy_r / energy_budget)
  + 0.10 · recovery_success_r
  + 0.05 · (1 − distance_r / distance_budget)
Hard gate (fitness := 0, candidate discarded): any collision, any invariant violation,
  min_clearance < 0.45 m, failure to return, localisation-loss landing caused by the policy.
```

**Algorithm:** population 24, tournament selection (k = 3), blend crossover (BLX-α, α = 0.3) clipped to bounds, Gaussian mutation σ = 10 % of range with p = 0.2 per gene, elitism 2, max 40 generations, early stop when held-out improvement < 1 % for 8 generations. Each individual is evaluated on 12 **training seeds** across 8 scenario types; the best 3 per generation also on 8 **validation seeds**.

**Overfitting controls:** fixed baseline (`planner-x.y.z`) re-evaluated on the same seeds every run; final evaluation on 40 **held-out seeds** never used for selection; world generator randomises maze size, corridor width (1.2–2.4 m), lighting and texture; acceptance requires improvement with 95 % bootstrap CI > 0 on held-out, no metric regressing by > 5 %, and zero hard-gate failures. Lineage (parent ids, genes, seeds, git sha of sim) stored per candidate.

**Misleading-fitness guards:** fitness computed only from ground-truth evaluation in `simulation_manager` (not from the autonomy's self-reports); coverage measured against ground-truth reachable cells; time budget scales with maze size; sanity checks flag candidates whose distance drops while coverage also drops.

### 11.2 Workflow B — LLM-generated code

1. **Capture**: an experience record with a failure tag (e.g. `RECOVERY_TIMEOUT`).
2. **Reproduce**: build a scenario (world seed + initial pose + scripted obstacle) that fails on the baseline in ≥ 3 of 5 runs. Without reproduction, stop.
3. **Generate**: prompt the code model with the failing test, the module source and the skill contract. Allowed modules: `skills/**/policy.py`, `exploration_planner/scoring.py`, `exploration_planner/recovery.py`. Denied: `safety_supervisor`, `px4_gateway`, `drone_interfaces`, launch files, PX4 params, anything C++ in the setpoint path.
4. **Isolate**: run in a rootless container, no network, read-only base, CPU/RAM/time limits (4 cores, 8 GB, 30 min), only the target package mounted writable.
5. **Static checks**: `ruff`, `mypy --strict` on changed files, `bandit`, AST policy check (no `subprocess`, `socket`, `os.system`, `eval`, file writes outside the package, new imports outside an allow-list).
6. **Tests**: existing unit + contract tests + the new reproduction test must pass.
7. **Simulation**: training, held-out, full regression suite (all 8 scenario types × 5 seeds) and failure injection (camera drop, depth holes, IMU gap, link loss, blocked exit).
8. **Compare**: evaluation report vs baseline (§6.9); same acceptance as Workflow A.
9. **Human approval**: reviewer reads the diff and reports; approval recorded with identity.
10. **Release**: semantic version bump, signed bundle, changelog entry, evidence hash.
11. **Shadow mode** (optional for planner changes): new scoring runs onboard in parallel, logs its choice, does not drive; promote after N flights agree or are reviewed.
12. **Rollback**: previous release remains installed; `aeris-release activate <version>` switches symlinks; the skill registry reloads on next boot only (never mid-flight).

### 11.3 Never-do list

The agent never: edits PX4 firmware or parameters; edits `safety_supervisor`/`px4_gateway`; installs or runs code on a powered aircraft; changes safety constants; disables tests; promotes a candidate without a human signature.

### 11.4 Release signing

ed25519 key pair; private key on an offline device held by the safety lead; the aircraft image trusts only the public key. The website's existing Learning Lab [V] becomes the UI for this workflow; its current data is demo-only and must be replaced by `improvement_manager` APIs in M10–M11.

---

## 12. Gazebo simulation design [P]

### 12.1 Stack

| Item | Proposal | Status |
|---|---|---|
| Simulator | Gazebo Harmonic (pairs with ROS 2 Jazzy) [A pairing per Gazebo docs; verify] | to install |
| Autopilot | PX4 SITL, same version as the Pixhawk firmware | to install |
| Bridge | `ros_gz_bridge` for sensors; uXRCE-DDS agent over UDP 8888 for PX4 | to configure |
| Drone model | PX4 `x500_depth` (ships a depth camera model) [A — verify which camera it emulates]; derive `x500_d435` with D435 intrinsics/FOV (87°×58° depth [A]) | to build |
| Reference worlds | GarudaNEX (requested reference) **could not be located — link required**; public alternatives found: `formiat/px4-ros2-drone-nav` (MIT, Jazzy + Harmonic, map-less indoor flight), `ParsaKhaledi/px4_sim_ros2` (indoor apartment world) [V search listings only] | evaluate in M1 |

### 12.2 Sensors and noise

| Sensor | Gazebo plugin | Noise model |
|---|---|---|
| RGB 640×480@15 Hz | `gz::sensors::CameraSensor` | Gaussian σ = 0.007, motion blur via exposure (custom) |
| Depth 424×240@30 Hz | `DepthCameraSensor` | Gaussian σ(z) = 0.001·z² + 0.002 m, 3 % random dropouts, invalid beyond 6 m and < 0.2 m |
| IMU 200 Hz (PX4 SITL internal + D435i variant) | PX4 SITL / `ImuSensor` | gyro noise 0.003 rad/s/√Hz, bias random walk; accel 0.03 m/s²/√Hz |
| Battery | PX4 SITL battery sim | capacity scaled so a 15-minute flight reaches 20 % |

### 12.3 World generator (`simulation_manager/worlds/maze_gen.py`)

- Input: `seed`, `size` (6–20 m), `corridor_width` (1.2–2.4 m), `loop_ratio`, `dead_end_ratio`, `n_people`, `n_debris`, `blocked_passages`, `exit_mode` (same|separate), `lighting` (bright|dim|flicker), `textures`.
- Algorithm: recursive back-tracker on a grid + loop openings (same approach as the implemented 2D demo world [V], extended to 3D walls of 2.5 m).
- Output: SDF world, spawn pose, and `ground_truth.json` (reachable cells, wall polygons, person poses, exit) stored **outside** the ROS graph.
- People: static actor meshes lying/sitting (Gazebo Fuel models, licences checked) [A]; dynamic obstacles: actors walking scripted paths.
- Collision detection: contact sensor on the drone body → `/sim/ground_truth/collisions`.

### 12.4 Ground-truth isolation

Autonomy nodes run in namespace `/aeris`; ground truth only under `/sim/ground_truth/*` and in files read by the evaluator. A launch-time check fails the run if any `/aeris` node subscribes to `/sim/**` or to Gazebo pose topics (`/world/*/pose/info`). PX4 SITL's own state estimate is used, not Gazebo's true pose.

### 12.5 Topic correspondence (sim ↔ hardware)

| Hardware topic | Sim source | Remap |
|---|---|---|
| `/camera/camera/color/image_raw` | `/world/<w>/model/x500_d435/link/camera_link/sensor/rgb/image` | `ros_gz_bridge` + remap |
| `/camera/camera/aligned_depth_to_color/image_raw` | `…/sensor/depth/depth_image` (float32 m → converted to 16UC1 mm by `sim_depth_adapter`) | adapter node |
| `/camera/camera/color/camera_info` | bridge | remap |
| `/fmu/*` | PX4 SITL via uXRCE-DDS UDP | identical |

Everything above `/camera` and `/fmu` is identical between sim and hardware — the same launch file with `use_sim:=true|false`.

### 12.6 Metrics and experiment runner

Per run: coverage (% of ground-truth reachable cells observed), persons found / placed, person localisation error, mission time, distance, energy (from PX4 battery sim), collisions, min clearance, invariant violations, localisation ATE/RPE, recoveries attempted/succeeded, return error. `simulation_manager run --scenario full_sar --seeds 1000-1039 --release planner-1.3.0` writes an evaluation report (§6.9). Runs are headless, parallelisable (one Gazebo per container), and reproducible (fixed seeds, fixed real-time factor or lock-step).

---

## 13. Repository structure [P]

Two repositories, so the ground station (already in `Avinya` [V]) and the aircraft image evolve independently but share schemas:

```text
Avinya/                                   # existing ground-station repo [V]
├── backend/                              # FastAPI, LLM adapter, validator, link, demo sim
├── scripts/ styles/ vendor/ tools/       # website
├── docs/aeris-system-design.md           # this document
└── (M2) depends on aeris_schemas wheel  # shared schemas, pinned version

aeris_ws/                                 # new ROS 2 workspace repo [P]
├── src/
│   ├── drone_interfaces/                 # msg/ srv/ action/ schemas/*.schema.json
│   ├── aeris_schemas/                    # pure-Python validator (published as wheel for the ground)
│   ├── mission_compiler/
│   ├── mission_executive/                # executive + mission_interface
│   ├── skill_registry/
│   ├── skills/
│   │   ├── approved/<name>/<version>/    # manifest.yaml, policy.py, tests/
│   │   └── candidate/                    # never installed on the aircraft image
│   ├── camera_perception/                # + vlm_reasoner
│   ├── person_detector/                  # models/ fetched by script, not committed
│   ├── vio_slam/                         # config + health monitor
│   ├── exploration_planner/
│   ├── local_planner/
│   ├── safety_supervisor/
│   ├── px4_gateway/
│   ├── experience_logger/
│   ├── aeris_bringup/                    # launch/, config/, calibration/, systemd units
│   ├── improvement_manager/              # workstation only (COLCON_IGNORE in aircraft build)
│   └── simulation_manager/               # workstation only
│       ├── worlds/ models/ scenarios/
├── external/                             # vcs-imported third party, pinned in aeris.repos
│   ├── px4_msgs/                         # tag matching firmware
│   └── rtabmap_ros/ (if source build)
├── config/
│   ├── profiles/{sim,bench,flight}.yaml  # one profile per environment
│   ├── safety_limits.yaml
│   ├── px4/params_<airframe>.params
│   └── models.yaml                       # model ids, hashes, adapters
├── experiments/                          # evaluation reports (JSON), not raw bags
├── releases/                             # signed release manifests
├── aeris.repos                           # vcstool pins
├── docker/{sim,ci,pi}.Dockerfile
└── .github/workflows/ci.yml
```

### 13.1 Launch files

| Launch | Starts |
|---|---|
| `aeris_bringup/launch/px4_link.launch.py` | MicroXRCEAgent (serial/UDP), `px4_gateway` |
| `aeris_bringup/launch/sensing.launch.py` | `realsense2_camera` (or sim bridge), static TFs, `camera_perception`, `person_detector`, `vio_slam` |
| `aeris_bringup/launch/autonomy.launch.py` | `exploration_planner`, `local_planner`, `skill_registry`, `mission_compiler`, `mission_executive`, `mission_interface` |
| `aeris_bringup/launch/safety.launch.py` | `safety_supervisor`, lifecycle manager |
| `aeris_bringup/launch/aeris.launch.py` | all of the above in §4.1 order; args `profile:=flight|bench|sim`, `use_sim:=`, `enable_vlm:=` |
| `simulation_manager/launch/sim.launch.py` | Gazebo + PX4 SITL + bridge + `aeris.launch.py profile:=sim` |

---

## 14. Configuration and deployment plan [P]

### 14.1 Where things run

| Function | Raspberry Pi 5 | Workstation / ground | Flight controller |
|---|---|---|---|
| Stabilisation, EKF2, motor control, PX4 failsafes | | | **must** |
| Safety supervisor, gateway, local planner, vio_slam, camera/person perception, executive, registry, interface, logger | **must** (latency, link-loss autonomy) | | |
| VLM | Pi 5 if benchmark passes; else Jetson | ground only for *replay analysis* | |
| Mission LLM, website, operator auth | | **ground** | |
| Gazebo, PX4 SITL, GA, code-gen sandbox, release signing | | **workstation** | |

### 14.2 Environment variables

| Variable | Where | Example | Purpose |
|---|---|---|---|
| `AERIS_PROFILE` | Pi, sim | `flight` | selects `config/profiles/*.yaml` |
| `AERIS_GROUND_URL` | Pi | `ws://192.168.10.2:8000/ws/drone` | ground link endpoint |
| `AERIS_LINK_TOKEN`, `AERIS_SIGNING_KEY` | Pi (root-only file `/etc/aeris/secrets.env`), ground `backend/.env` [V] | — | link auth/HMAC |
| `AERIS_RELEASE` | Pi | `1.4.0` | active release symlink |
| `ROS_DOMAIN_ID` | all | `42` | isolate from other ROS graphs |
| `RMW_IMPLEMENTATION` | all | `rmw_cyclonedds_cpp` [P; decision D-6] | consistent DDS |
| `ROS_SECURITY_ENABLE`, `ROS_SECURITY_KEYSTORE` | Pi | `true`, `/etc/aeris/sros2` | SROS2 (INV-01) |
| `OLLAMA_MODEL`, `OLLAMA_TIMEOUT`, `AERIS_MODE`, `OPERATOR_TOKEN` | ground | `gemma4:e4b`, `300`, `live` | already implemented [V] |

### 14.3 Dependency pinning and build

- `aeris.repos` pins every source dependency by tag/commit; `rosdep` keys locked via a snapshot of the ROS apt repo date (`ros2-testing` not allowed).
- Python: `requirements.lock` generated by `pip-compile --generate-hashes`; models pinned by SHA-256 in `config/models.yaml`.
- `px4_msgs` tag **must equal** the PX4 firmware version flashed (checked by `px4_gateway` startup handshake + CI check).
- Build order: `drone_interfaces` → `aeris_schemas` → `px4_msgs` → `safety_supervisor`, `px4_gateway` → perception/localisation → planners → `skill_registry`, `mission_compiler` → `mission_executive` → `aeris_bringup`. `colcon build --packages-up-to aeris_bringup --cmake-args -DCMAKE_BUILD_TYPE=Release`.
- Aircraft image: built in CI (`docker/pi.Dockerfile`, arm64) from a signed release tag, flashed or installed as `.deb` set; never `git pull` on the aircraft.

### 14.4 Reproducible installation (Pi 5)

```bash
# 1. Base OS: Ubuntu 24.04 server arm64 [A, decision D-1]; enable UART for TELEM2
# 2. ROS 2 Jazzy from the pinned apt snapshot
sudo apt install ros-jazzy-ros-base ros-jazzy-realsense2-camera ros-jazzy-rtabmap-ros   # [A package availability on arm64]
# 3. Workspace
mkdir -p ~/aeris_ws && cd ~/aeris_ws && vcs import src < aeris.repos
rosdep install --from-paths src -y --ignore-src
colcon build --packages-up-to aeris_bringup --cmake-args -DCMAKE_BUILD_TYPE=Release
# 4. Micro XRCE-DDS Agent (pinned tag) + systemd units from aeris_bringup/systemd/
# 5. Calibration files and secrets into /etc/aeris/ (root 0600)
# 6. Smoke test
ros2 launch aeris_bringup aeris.launch.py profile:=bench
```

### 14.5 Logging

- ROS logs: `RCUTILS_LOGGING_DIRECTORY=/var/log/aeris/ros`, rotated daily, 2 GB cap.
- rosbag2 MCAP per mission: `/data/aeris/bags/<mission_id>/` (zstd).
- Mission journal JSONL + audit log (ground already writes `backend/data/audit.jsonl` [V]).
- Every log line and bag carries `release`, `git_sha`, `params_hash`, `model_ids`.

---

## 15. Milestone-based implementation roadmap [P]

Milestones are ordered for end-to-end behaviour early. Durations are deliberately omitted; exit conditions gate progress.

| # | Milestone | Deliverables | Files / packages | Depends on | Test procedure | Acceptance criteria | Known risks | Exit condition |
|---|---|---|---|---|---|---|---|---|
| M1 | Inspect and reproduce PX4/Gazebo foundation | Inventory of existing onboard code, ROS distro, PX4 version, airframe; SITL takeoff/hover/land in an indoor world; evaluation of reference repos (incl. GarudaNEX once linked) | `docs/inventory.md`, `aeris_ws` skeleton, `simulation_manager` minimal | — | Scripted SITL flight via `px4_msgs` | Repeatable offboard hover 60 s in SITL; versions recorded | Version drift PX4↔px4_msgs; D435 vs D435i unknown | Inventory reviewed; D-1…D-4 decided |
| M2 | Mission interfaces + JSON validation | `drone_interfaces`, `aeris_schemas` (port of ground validator [V]), shared test corpus | `drone_interfaces/`, `aeris_schemas/`, ground backend switched to wheel | M1 | Golden-file + mutation tests on ground and Pi | 100 % of §6 examples pass, all mutations rejected with correct codes | Schema drift between ends | Both ends import the same wheel version |
| M3 | Mission compiler + executive | `mission_compiler` node, `mission_executive` FSM + BT, `mission_interface` WebSocket client | packages above | M2 | Fake-skill tests; link tests against the real ground backend | Full lifecycle with fake skills incl. cancel, hold, link loss | BT library choice (D-7) | Demo: website mission drives fake skills on Pi |
| M4 | Reusable skills + registry | Registry with signed manifests; skills `takeoff`, `hold_position`, `land`, `navigate_to_goal` (straight-line, no map) | `skill_registry/`, `skills/approved/*` | M3, gateway stub | SITL: plan with takeoff→navigate→land | Executes in SITL; tampered manifest refused | Gateway frame conversion bugs | SITL mission from the website succeeds 10/10 |
| M5 | Localisation + mapping | `vio_slam` (RTAB-Map phase 1), health monitor, EV fusion into EKF2, static TFs, calibration | `vio_slam/`, `aeris_bringup/config/calibration/` | M1 | SITL ATE/RPE; bench handheld bag on Pi | ATE ≤ 0.15 m / 100 m in sim; Pi CPU ≤ 60 %; health transitions correct under injected faults | Pi 5 CPU budget; IMU sync with D435 | Hover with EV only in SITL, no GPS |
| M6 | Autonomous exploration + return | `exploration_planner`, `local_planner`, `explore_frontier`, `return_to_exit`, `recover_from_blockage` | packages above | M4, M5 | 20 held-out mazes in SITL | Coverage ≥ 95 %, return error ≤ 0.5 m, 0 collisions, blocked-corridor scenario recovers | Narrow corridors vs clearance 0.45 m | Website "explore and return" mission works end-to-end in SITL |
| M7 | Person detection + VLM | `person_detector`, `inspect_person`, `vlm_reasoner`, model benchmark harness | packages above, `tools/bench_models.py` | M5 | Labelled sim + recorded sets; latency on Pi | Recall ≥ 0.85 @ ≤ 4 m, localisation error ≤ 0.5 m; VLM p95 ≤ 2 s or VLM moved to Jetson | Pi 5 VLM speed unknown | Benchmarks published; model ids pinned |
| M8 | Safety supervisor + failure handling | `safety_supervisor` with INV-01…12, FSM, watchdogs; SROS2 policies; PX4 failsafe params | `safety_supervisor/`, `config/px4/` | M4–M6 | Property tests; fault-injection suite F1–F17 in SITL | Every FMEA row has a passing automated test | Interaction with PX4 failsafes | FMEA test report green |
| M9 | Experience logger | Bags + journal + experience record packaging | `experience_logger/` | M3 | Record/replay equivalence | Any SITL failure reproducible from its record | Disk/IO on Pi | Replay reproduces decisions ≥ 95 % |
| M10 | Genetic optimisation | `improvement_manager` GA, seeds, reports, website Learning Lab on real APIs | `improvement_manager/`, `simulation_manager/` | M6, M9 | 40-generation run, held-out evaluation | Statistically significant held-out improvement or documented null result; no gate violations | Sim compute cost | Report reviewed |
| M11 | Isolated code generation | Sandbox, policy checks, Workflow B end-to-end on one reproduced failure | `improvement_manager/codegen/` | M10 | Red-team: candidate attempting forbidden import/network/file write | All forbidden actions blocked; one benign candidate passes all gates | LLM code quality | Signed candidate release produced, not deployed |
| M12 | Dashboard integration | Website reads live link data for map, persons, observations (replacing demo-only paths) | `backend/services/drone_link.py`, pages | M3, M6, M7 | Live SITL session through the website | All 11 pages show live (SITL) data with correct labels | Bandwidth for maps/images over Wi-Fi | Operator runs full SITL mission from the website |
| M13 | Regression + HIL | CI regression suite; HIL rig (Pixhawk + Pi + SITL sensors) | `.github/workflows`, `docker/` | M8–M12 | Nightly SITL suite; HIL fault tests | Nightly green 7 days; HIL failsafe latencies within spec | Rig availability | Safety lead sign-off |
| M14 | Controlled physical flight validation | Tethered → netted cage → indoor maze test plan; flight cards; incident process | `docs/flight_test_plan.md` | M13 | Staged flights with RC safety pilot | Each stage's criteria met; zero invariant violations | Real-world lighting/texture vs sim | Field-trial readiness review |

---

## 16. Acceptance-test matrix [P]

| Test id | Requirement | Level | Environment | Pass criterion | Milestone |
|---|---|---|---|---|---|
| AT-01 | Plain-English mission produces a validated plan | System | Ground + LLM | ≥ 98 % schema-valid over 200-prompt corpus; ambiguous prompts produce a question | M2–M3 |
| AT-02 | Invalid / unsigned / replayed / expired plans rejected onboard | Integration | Pi + ground | 100 % rejection with codes V1–V11 | M3 |
| AT-03 | Operator cancel / hold / resume / return / abort | System | SITL | Effect visible within 500 ms (state) and 2 s (motion) | M3–M8 |
| AT-04 | GPS-denied hover | System | SITL, then bench | Position drift ≤ 0.2 m over 60 s without GPS | M5 |
| AT-05 | Exploration coverage | System | SITL 20 held-out mazes | ≥ 95 % reachable coverage, 0 collisions | M6 |
| AT-06 | Return to entrance | System | SITL | Landing error ≤ 0.5 m in ≥ 95 % runs | M6 |
| AT-07 | Blocked corridor recovery | System | SITL scenario 4 | Recovery or correct escalation in 100 % runs, ≤ 30 s | M6 |
| AT-08 | Person detection and localisation | Component | SITL + recorded | Recall ≥ 0.85, precision ≥ 0.8, error ≤ 0.5 m | M7 |
| AT-09 | VLM advisory isolation | Integration | SITL | Injected "path clear" VLM output never changes setpoints (diff test) | M7–M8 |
| AT-10 | Localisation loss handling | System | SITL fault injection | HOLD ≤ 300 ms, relocalise or LAND ≤ 15 s | M8 |
| AT-11 | Invariants INV-01…12 | Component + HIL | SITL/HIL | Property tests + fault injection all pass | M8, M13 |
| AT-12 | Battery reserve return | System | SITL | Return pre-empts with ≥ reserve remaining in 100 % runs | M6, M8 |
| AT-13 | Companion crash → PX4 failsafe | HIL | Pixhawk + Pi | Failsafe engaged ≤ 1 s | M13 |
| AT-14 | GA candidate gating | Process | Workstation | No candidate with gate failure can be approved (API test, like the implemented demo check [V]) | M10 |
| AT-15 | Code-gen sandbox containment | Security | Workstation | Forbidden actions blocked; no network | M11 |
| AT-16 | Ground-truth isolation in sim | Process | SITL | Launch graph check passes for every run | M1, M6 |
| AT-17 | Website labels | UI | Browser | Demo/sim/live sources labelled on every page (implemented for demo [V]) | M12 |
| AT-18 | Physical flight stage gates | Flight | Cage / maze | Stage criteria in flight test plan | M14 |

---

## 17. External dependency and licence audit

Status column: **[V]** verified in a source consulted for this document; **[A]** from general knowledge, must be re-checked against the project's LICENSE file at the pinned version in M1.

| Dependency | Role | Licence | Interfaces / versions | Integration cost | Status |
|---|---|---|---|---|---|
| ROS 2 (Jazzy proposed) | middleware | Apache-2.0 | rclcpp/rclpy | baseline | [A] distro on existing system unverified |
| PX4 Autopilot | flight stack | BSD-3-Clause | uXRCE-DDS, `px4_msgs` must match firmware | baseline | [A] licence; [V] uXRCE-DDS is the ROS 2 path |
| `px4_msgs`, Micro XRCE-DDS Agent | PX4↔ROS 2 | BSD-3 / Apache-2.0 | version-locked to firmware | low | [A] |
| Gazebo Harmonic | simulation | Apache-2.0 | `ros_gz` | medium | [A] |
| `realsense2_camera`, librealsense | camera | Apache-2.0 | ROS 2 driver | low | [A] |
| RTAB-Map / `rtabmap_ros` | SLAM phase 1 | BSD-3-Clause | ROS 2 packages | low–medium | [A] |
| OpenVINS | VIO alternative | GPL-3.0 | ROS 2 support | medium | [A] |
| Isaac ROS Visual SLAM (cuVSLAM) | SLAM phase 2 (Jetson) | Apache-2.0 wrapper; proprietary NVIDIA library | Jetson + JetPack; reference build used JetPack 6.2, PX4 v1.15.4, D435i | low on Jetson, impossible on Pi 5 | [V] reference build; [A] licence split |
| EGO-Planner | trajectory reference | **GPL-3.0**; ROS 1 / catkin; ROS 2 port only in `ego-planner-swarm` `ros2_version` branch; authors recommend EGO-Swarm | high (ROS 1, GPL obligations if distributed) | **reference only** [P] | [V] |
| GarudaNEX | sim/exploration reference | unknown | unknown | unknown | **not found by search — repository URL required** |
| "Autonomous-drone-navigation" | hardware integration reference | unknown | several similarly named repos exist (e.g. `Labeeb1234/px4_drone` — PX4 + D435(i), ROS 2 Humble) | unknown | **ambiguous — exact URL required** |
| `formiat/px4-ros2-drone-nav` | possible sim reference | MIT (per listing) | ROS 2 Jazzy, PX4 SITL, Gazebo Harmonic | low–medium | [V listing only] |
| `pratikPhadte/LLM-controlled-drone` | team reference | not checked | ROS 2, px4_msgs, Ollama | design reference only | [V code read] |
| Ollama | LLM runtime | MIT | HTTP API `/api/chat` with `format` schema | in use | [V in use]; [A licence] |
| Gemma 4 (E2B/E4B/26B/31B) | LLM / VLM candidate | **Apache-2.0** (released 2026-04-02) | via Ollama | in use (E4B) | [V] |
| SmolVLM2-500M | VLM candidate | Apache-2.0 | transformers / ONNX / llama.cpp | medium | [A] |
| Ultralytics YOLO | person detection | **AGPL-3.0** or commercial | ONNX export | licence risk | [A] → prefer YOLOX/NanoDet (Apache-2.0) [A] |
| `py_trees` / BehaviorTree.CPP | executive | BSD / MIT | ROS 2 bindings | low | [A] |
| FastAPI, uvicorn, websockets, pydantic | ground backend | MIT/BSD | in repo | in use | [V in use] |
| Three.js, Chart.js, Lucide | website | MIT / MIT / ISC | vendored | in use | [V in use]; [A licence texts] |

Licence policy [P]: GPL/AGPL components may be used for internal research builds; anything distributed with the aircraft image must be reviewed by the project lead. Keep GPL code in separate processes communicating over ROS topics, and record the decision.

---

## 18. Technical decisions to resolve before implementation

| Id | Decision | Options | Recommendation [P] | Needed by | How to resolve |
|---|---|---|---|---|---|
| D-1 | ROS 2 distribution and OS on Pi 5 | Humble (22.04) / Jazzy (24.04) | Jazzy on Ubuntu 24.04 unless existing code is Humble-only | M1 | Inspect the existing workspace [A: unknown] |
| D-2 | Camera model | D435 (no IMU) / D435i | D435i (enables onboard VIO; matches reference build) | M1 | Check hardware label; budget |
| D-3 | SLAM backend | RTAB-Map / OpenVINS / cuVSLAM | RTAB-Map on Pi 5 now; cuVSLAM if Jetson adopted | M5 | Bench ATE + CPU on Pi |
| D-4 | Companion computer | Pi 5 only / Pi 5 + Jetson / Jetson only | Pi 5 for M1–M6; decide Jetson at M7 from VLM benchmark | M7 | `bench_models.py` results |
| D-5 | Ground LLM hardware/model | Laptop CPU E4B (≈3 min/plan [V]) / GPU workstation / E2B | GPU host or E2B if JSON-validity ≥ 98 % | M2 | Mission corpus benchmark |
| D-6 | DDS implementation | Fast DDS / Cyclone DDS | Cyclone (common for PX4 uXRCE-DDS setups [A]); verify with SROS2 | M1 | Latency/jitter test |
| D-7 | Behaviour-tree runtime | `py_trees` / BehaviorTree.CPP | `py_trees` (Python executive, simpler) | M3 | Spike |
| D-8 | Skill naming | short (`explore`, `return`) [V current] / registry names (`explore_frontier`) | Registry names; keep aliases in the compiler for one release | M2 | Team review |
| D-9 | Link-loss policy default | HOLD / RETURN / LAND after `link_timeout_s` | RETURN after 10 s, LAND if return infeasible | M3 | Safety review |
| D-10 | Person detector model | YOLOX-Nano / NanoDet / licensed YOLO | YOLOX-Nano (Apache-2.0) | M7 | Accuracy/latency benchmark |
| D-11 | PX4 failsafe parameter set | per firmware version | Document in `config/px4/` with HIL evidence | M8 | HIL tests |
| D-12 | GarudaNEX / Autonomous-drone-navigation reuse | adopt / adapt / reference only | Undecided until URLs are provided | M1 | Licence + dependency review |
| D-13 | Mission maximum duration and battery reserve | — | reserve 20 %, max 15 min indoor | M6 | Flight-time test on airframe |

### 18.1 Assumptions register

| # | Assumption | Verify in |
|---|---|---|
| A-1 | Pi 5 has 8 GB RAM | M1 |
| A-2 | Pixhawk connects via TELEM2 UART at 921 600 baud | M1 |
| A-3 | PX4 firmware ≥ 1.15 with uXRCE-DDS client enabled | M1 |
| A-4 | Indoor corridors ≥ 1.2 m wide, walls vertical (2D occupancy at flight altitude is sufficient) | M6 |
| A-5 | ROS 2 Jazzy arm64 binaries exist for `realsense2_camera` and `rtabmap_ros` | M1 |
| A-6 | PX4 parameter names cited (`COM_OBL_RC_ACT`, `COM_OF_LOSS_T`, `EKF2_EV_CTRL`, `CP_DIST`, …) match the firmware in use | M8 |
| A-7 | Licences marked [A] in §17 | M1 |
| A-8 | SmolVLM2-500M can reach ≥ 0.5 Hz on Pi 5 | M7 |

---

### Sources consulted

- Team architecture diagram and VLM notes (provided by the project).
- Code in this repository (`backend/`, website) — read and executed.
- `pratikPhadte/LLM-controlled-drone` — https://github.com/pratikPhadte/LLM-controlled-drone (README, `brain_node.py`, `llm_client.py`, `command_translator.py`).
- EGO-Planner — https://github.com/ZJU-FAST-Lab/ego-planner ; listing https://awesome.ecosyste.ms/projects/github.com%2Fzju-fast-lab%2Fego-planner
- GPS-denied drone with Jetson Orin Nano (Hackster) — https://www.hackster.io/bandofpv/gps-denied-drone-with-nvidia-jetson-orin-nano-9f3417 ; summary https://dronexl.co/2025/06/24/vslam-drone-gps-denied-navigation ; Isaac ROS VSLAM tutorial image https://forums.developer.nvidia.com/t/pre-configured-sd-card-image-for-jetson-orin-nano-developer-kit-available-to-run-isaac-ros-visual-slam/256414
- Gemma 4 licence and sizes — https://the-decoder.com/googles-gemma-4-is-now-available-with-apache-2-0-licensing-for-the-first-time/ ; https://datanorth.ai/news/google-releases-gemma-4-open-models
- Search for GarudaNEX (no match) and ROS 2/PX4/Gazebo references — https://trendshift.io/repositories/138529 (formiat/px4-ros2-drone-nav), https://github.com/ParsaKhaledi/px4_sim_ros2 , https://backiee.wasmer.app/http_github_com/Labeeb1234/px4_drone
