# WORKFLOW & DATA FLOW DIAGRAMS

## Complete System Workflow

### User Command Flow

```
┌─────────────────────────────────────────────────────────────┐
│ USER ENTERS COMMAND IN FRONTEND                             │
│ "Make a circle of radius 2 meters"                          │
└─────────────────────┬───────────────────────────────────────┘
                      │ HTTP POST
                      ↓
┌─────────────────────────────────────────────────────────────┐
│ API: POST /api/commands                                     │
│ ├─ Extract command text                                     │
│ └─ Queue for processing                                    │
└─────────────────────┬───────────────────────────────────────┘
                      │ Queue
                      ↓
┌─────────────────────────────────────────────────────────────┐
│ COMMAND EXECUTOR SERVICE                                    │
│ ├─ Status: QUEUED → VALIDATING                             │
│ └─ Notify WebSocket clients                                │
└─────────────────────┬───────────────────────────────────────┘
                      │
                      ↓
┌─────────────────────────────────────────────────────────────┐
│ LLM INTERPRETER (Ollama)                                    │
│                                                              │
│ Input:  "Make a circle of radius 2 meters"                  │
│                                                              │
│ Ollama processes...                                         │
│                                                              │
│ Output: {                                                    │
│   "command_type": "circle",                                 │
│   "parameters": {                                            │
│     "radius": 2.0,                                           │
│     "height": 1.5                                            │
│   },                                                         │
│   "confidence": 0.92                                         │
│ }                                                            │
└─────────────────────┬───────────────────────────────────────┘
                      │
                      ↓
┌─────────────────────────────────────────────────────────────┐
│ SAFETY VALIDATION                                           │
│                                                              │
│ Check constraints:                                          │
│ ✓ Max altitude OK (1.5m < 100m)                             │
│ ✓ Battery OK (78% > 15%)                                    │
│ ✓ Signal OK (98% > 50%)                                     │
│ ✓ SLAM tracking OK                                          │
│ ✓ IMU healthy                                                │
│                                                              │
│ Result: VALID ✓                                             │
└─────────────────────┬───────────────────────────────────────┘
                      │
                      ↓
┌─────────────────────────────────────────────────────────────┐
│ HARDWARE CONNECTION CHECK                                   │
│                                                              │
│ Interface.is_connected() → TRUE ✓                           │
└─────────────────────┬───────────────────────────────────────┘
                      │
                      ↓
┌─────────────────────────────────────────────────────────────┐
│ COMMAND EXECUTOR - Action Execution                         │
│                                                              │
│ Status: EXECUTING                                           │
│                                                              │
│ 1. Get current position from telemetry                      │
│ 2. Generate waypoints for circle                            │
│ 3. For each waypoint:                                       │
│    a. Move drone to waypoint                                │
│    b. Maintain heading                                      │
│    c. Wait 3 seconds                                        │
│ 4. Return to start after complete circle                    │
└─────────────────────┬───────────────────────────────────────┘
                      │ MAVLink
                      │ commands
                      ↓
┌─────────────────────────────────────────────────────────────┐
│ DRONE HARDWARE                                              │
│                                                              │
│ ├─ Pixhawk Flight Controller                                │
│ ├─ Motor controllers (ESCs)                                 │
│ ├─ Sensors (IMU, compass, lidar)                            │
│ ├─ Camera                                                    │
│ └─ Communication (Serial/UDP/TCP)                           │
│                                                              │
│ Executes circular movement...                               │
└─────────────────────┬───────────────────────────────────────┘
                      │ Telemetry
                      ↓
┌─────────────────────────────────────────────────────────────┐
│ TELEMETRY SERVICE                                           │
│                                                              │
│ Collects at 10 Hz:                                          │
│ ├─ Position (x=2.0, y=0.0, z=1.5)                          │
│ ├─ Velocity                                                  │
│ ├─ Attitude (roll, pitch, yaw)                              │
│ ├─ Battery (78.5%)                                          │
│ ├─ IMU data                                                  │
│ └─ SLAM confidence (0.95)                                    │
│                                                              │
│ Broadcast to WebSocket subscribers                          │
└─────────────────────┬───────────────────────────────────────┘
                      │ WebSocket
                      │ messages
                      ↓
┌─────────────────────────────────────────────────────────────┐
│ FRONTEND DISPLAYS                                           │
│                                                              │
│ ├─ Real-time position on map                                │
│ ├─ Battery level                                            │
│ ├─ Flight mode: GUIDED                                      │
│ ├─ Altitude: 1.5m                                           │
│ └─ Command status: "Executing circle..."                    │
└─────────────────────────────────────────────────────────────┘
                      │
                      │ (After ~45 seconds)
                      ↓
┌─────────────────────────────────────────────────────────────┐
│ COMMAND COMPLETES                                           │
│                                                              │
│ ├─ Status: COMPLETED ✓                                      │
│ ├─ Result: "Circle completed successfully"                 │
│ ├─ Duration: 45.2 seconds                                   │
│ └─ Confidence: 0.92                                          │
│                                                              │
│ Log to database                                             │
│ Broadcast status to frontend                                │
└─────────────────────┬───────────────────────────────────────┘
                      │
                      ↓
┌─────────────────────────────────────────────────────────────┐
│ FRONTEND UPDATES                                            │
│                                                              │
│ ├─ Shows command in history                                 │
│ ├─ Displays success message                                 │
│ └─ Ready for next command                                   │
└─────────────────────────────────────────────────────────────┘
```

---

## Real-Time Telemetry Streaming

```
┌─────────────────────────────────────────────────────────────┐
│ DRONE HARDWARE                                              │
│ ├─ Pixhawk IMU (9-DOF)                                      │
│ ├─ Barometer                                                │
│ ├─ Compass                                                   │
│ ├─ Optical flow sensor                                      │
│ ├─ LiDAR/depth sensor                                       │
│ └─ Battery voltage monitor                                  │
└─────────────────────┬───────────────────────────────────────┘
                      │ MAVLink
                      │ Protocol
                      ↓
┌─────────────────────────────────────────────────────────────┐
│ HARDWARE INTERFACE (MAVLink)                                │
│                                                              │
│ ├─ Parse MAVLink packets                                    │
│ ├─ Extract sensor readings                                  │
│ ├─ Convert to SI units                                      │
│ └─ Return as telemetry dict                                 │
└─────────────────────┬───────────────────────────────────────┘
                      │
                      ↓
┌─────────────────────────────────────────────────────────────┐
│ TELEMETRY SERVICE                                           │
│ (runs continuously at configured rate)                      │
│                                                              │
│ Every 100ms (10 Hz):                                        │
│  1. Request telemetry from hardware                         │
│  2. Create TelemetrySnapshot with:                          │
│     ├─ Position (x, y, z)                                   │
│     ├─ Velocity (vx, vy, vz)                                │
│     ├─ Attitude (roll, pitch, yaw)                          │
│     ├─ Battery (%, voltage)                                 │
│     ├─ Sensor health                                        │
│     ├─ SLAM status                                          │
│     └─ Latency measurement                                  │
│  3. Add to history buffer (keep last 100)                   │
│  4. Call all subscriber callbacks                           │
└─────────────────────┬───────────────────────────────────────┘
                      │ Callbacks
                      ↓
┌─────────────────────────────────────────────────────────────┐
│ WEBSOCKET MANAGER                                           │
│                                                              │
│ For each connected WebSocket:                               │
│  1. Format telemetry as JSON                                │
│  2. Add timestamp                                            │
│  3. Send to client                                           │
│                                                              │
│ All clients receive simultaneously                          │
└─────────────────────┬───────────────────────────────────────┘
                      │ WebSocket
                      │ /ws/telemetry
                      ↓
┌─────────────────────────────────────────────────────────────┐
│ FRONTEND                                                     │
│                                                              │
│ JavaScript receives:                                        │
│ {                                                            │
│   "type": "telemetry",                                       │
│   "timestamp": "2024-05-07T10:30:45.123Z",                  │
│   "data": {                                                  │
│     "position": {"x": 0.5, "y": 0.3, "z": 1.5},            │
│     "battery": {"percent": 78.5, "voltage": 12.6},         │
│     "latency_ms": 45.2,                                      │
│     ...                                                      │
│   }                                                          │
│ }                                                            │
│                                                              │
│ Updates UI:                                                  │
│ ├─ Altitude display: 1.5 m ✓                                │
│ ├─ Battery bar: 78.5% ✓                                     │
│ ├─ Position on map: (0.5, 0.3) ✓                            │
│ ├─ Latency: 45 ms ✓                                         │
│ └─ All in real-time!                                        │
└─────────────────────────────────────────────────────────────┘
```

---

## Safety System Constraint Checking

```
INCOMING TELEMETRY
    ↓
┌─────────────────────────────────────────────────────────────┐
│ SAFETY SYSTEM CHECK (every telemetry update)               │
└─────────────────────┬───────────────────────────────────────┘
    ├────────────────────┬────────────────────┐
    ↓                    ↓                    ↓
┌──────────────┐ ┌──────────────┐ ┌──────────────┐
│ ALTITUDE     │ │ BATTERY      │ │ SIGNAL       │
│ Check        │ │ Check        │ │ Check        │
│ Z ≤ 100m?    │ │ % ≥ 15%?     │ │ > 10%?       │
│              │ │ % ≥ 25%?     │ │              │
│ OK: ✓        │ │              │ │ OK: ✓        │
│ FAIL → Land  │ │ OK: ✓        │ │ FAIL → RTL   │
└──────────────┘ │ WARN → Alert │ └──────────────┘
                 │ FAIL → Land  │
                 └──────────────┘
    │                    │                    │
    └────────────────────┼────────────────────┘
                         ↓
        ┌─────────────────────────────┐
        │ ALL CONSTRAINTS CHECK PASS  │
        │ → Continue normal operation │
        └─────────────────────────────┘

OR

        ┌─────────────────────────────┐
        │ CONSTRAINT VIOLATION        │
        │ Threat: battery_critical    │
        └────────┬────────────────────┘
                 │
                 ↓
        ┌─────────────────────────────┐
        │ GENERATE ALERT              │
        │ Severity: CRITICAL          │
        │ Title: "Battery Critical"   │
        │ Description: "Battery 15%"  │
        └────────┬────────────────────┘
                 │ WebSocket
                 ↓
        ┌─────────────────────────────┐
        │ FRONTEND SHOWS ALERT        │
        │ - Red warning banner        │
        │ - Audible alarm             │
        │ - User can override         │
        └─────────────────────────────┘
                 │
                 ↓
        ┌─────────────────────────────┐
        │ FAILSAFE ACTION             │
        │ Execute: Land               │
        │ Procedure:                  │
        │ 1. Reduce throttle          │
        │ 2. Maintain level           │
        │ 3. Descend to ground        │
        │ 4. Disarm                   │
        └─────────────────────────────┘
```

---

## Database Schema Relationships

```
┌─────────────────────────────────────────────────────────────┐
│ FLIGHT_SESSIONS                                             │
│ ├─ id (PK)                                                  │
│ ├─ session_id (unique)                                      │
│ ├─ start_time                                               │
│ ├─ end_time                                                 │
│ ├─ battery_start_percent                                    │
│ ├─ battery_end_percent                                      │
│ ├─ total_distance_m                                         │
│ └─ emergency_stops (count)                                  │
│                                                              │
│  ↑ 1                                         N ↓             │
└─────────────────────────────────────────────────────────────┘
                    │                         │
        ┌───────────┴──────────┐              │
        ↓                      ↓              ↓
┌──────────────────┐ ┌──────────────────┐ ┌──────────────────┐
│ COMMANDS         │ │ TELEMETRY_LOGS   │ │ SYSTEM_ALERTS    │
│                  │ │                  │ │                  │
│ ├─ id (PK)       │ │ ├─ id (PK)       │ │ ├─ id (PK)       │
│ ├─ command_id    │ │ ├─ timestamp     │ │ ├─ alert_id      │
│ ├─ session_id (FK)  │ ├─ session_id (FK) │ ├─ session_id (FK)
│ ├─ command_type  │ │ ├─ position_x    │ │ ├─ severity      │
│ ├─ parameters    │ │ ├─ position_y    │ │ ├─ alert_type    │
│ ├─ status        │ │ ├─ position_z    │ │ ├─ title         │
│ ├─ llm_interpret │ │ ├─ velocity_x    │ │ ├─ description   │
│ ├─ ai_confidence │ │ ├─ battery_%     │ │ └─ timestamp     │
│ └─ result_message│ │ └─ armed         │ └──────────────────┘
└──────────────────┘ └──────────────────┘
```

---

## Hardware Integration & MAVLink

```
┌────────────────────────┐
│ DRONE HARDWARE         │
├────────────────────────┤
│ • Pixhawk FC           │
│ • PX4/ArduPilot FW     │
│ • Sensors (9-DOF IMU)  │
│ • Motors & ESCs        │
│ • Battery              │
└───────────┬────────────┘
            │
            │ MAVLink Protocol
            │ Over Serial/UDP/TCP
            │
            ↓
┌────────────────────────────────────┐
│ MAVSDK (Python Library)            │
├────────────────────────────────────┤
│ • Handles MAVLink packetization    │
│ • Manages connection state         │
│ • Provides async methods           │
│ • Handles reconnection logic       │
└───────────┬────────────────────────┘
            │
            ↓
┌────────────────────────────────────┐
│ Hardware Interface (our abstraction)
├────────────────────────────────────┤
│ • connect()                        │
│ • disconnect()                     │
│ • arm()                            │
│ • disarm()                         │
│ • takeoff(altitude)                │
│ • land()                           │
│ • set_velocity(vx, vy, vz)         │
│ • set_position(x, y, z)            │
│ • set_heading(deg)                 │
│ • hover()                          │
│ • emergency_stop()                 │
│ • get_telemetry()                  │
└───────────┬────────────────────────┘
            │
            ↓
┌────────────────────────────────────┐
│ Command Executor Service           │
├────────────────────────────────────┤
│ • Queues commands                  │
│ • Validates against safety         │
│ • Executes on hardware             │
│ • Reports status                   │
│ • Logs results                     │
└────────────────────────────────────┘
```

---

## LLM Command Interpretation Pipeline

```
┌──────────────────────────────────┐
│ USER INPUT (Natural Language)    │
│ "Make a circle of radius 2 meters"
└──────────────┬───────────────────┘
               │
               ↓
┌──────────────────────────────────┐
│ CREATE PROMPT FOR LLM            │
│                                   │
│ You are an AI for drone control. │
│ Convert this to JSON:             │
│                                   │
│ Commands: takeoff, land, hover... │
│ User: "Make a circle..."          │
│                                   │
│ Return JSON with:                 │
│ - command_type                    │
│ - parameters                      │
│ - confidence (0-1)                │
└──────────────┬───────────────────┘
               │
               ↓
┌──────────────────────────────────┐
│ OLLAMA LLM SERVICE               │
│ Model: neural-chat               │
│                                   │
│ Input: prompt                     │
│ Process: LLM inference            │
│ Output: JSON response             │
└──────────────┬───────────────────┘
               │
               ↓
┌──────────────────────────────────┐
│ PARSE RESPONSE                   │
│                                   │
│ {                                 │
│   "command_type": "circle",      │
│   "parameters": {                │
│     "radius": 2.0,               │
│     "height": 1.5                │
│   },                             │
│   "confidence": 0.92             │
│ }                                 │
└──────────────┬───────────────────┘
               │
               ↓
┌──────────────────────────────────┐
│ VALIDATE INTERPRETATION          │
│                                   │
│ ✓ command_type recognized        │
│ ✓ parameters valid               │
│ ✓ confidence > threshold          │
│                                   │
│ → Ready for execution             │
└──────────────────────────────────┘
```

---

## Error Recovery & Failsafe

```
NORMAL OPERATION
    │
    ├─→ Continuous monitoring
    │   ├─ Telemetry checks
    │   ├─ Constraint validation
    │   └─ Sensor health
    │
    ├─→ All systems nominal
    │   → Continue flight
    │
ERROR DETECTED
    │
    ↓
┌─────────────────────────────────┐
│ DETERMINE THREAT LEVEL          │
└────────┬────────────────────────┘
         │
    ┌────┼────┐
    │    │    │
    ↓    ↓    ↓
  INFO WARN CRIT
    │    │    │
    ↓    ↓    ↓
 Log  Alert  Arm
         ↓   Failsafe
         │    │
    ┌────┴─────┘
    │
    ↓
FAILSAFE ACTION
    │
    ├─ Battery Critical (15%)
    │  → Land (reduce throttle, descend, disarm)
    │
    ├─ Signal Loss (>5 sec)
    │  → Return to Launch (navigate home, land)
    │
    ├─ SLAM Tracking Lost
    │  → Hover (maintain position, level aircraft)
    │
    ├─ IMU Unstable
    │  → Level Aircraft (zero roll/pitch, maintain hover)
    │
    └─ Sensor Failure
       → Alert + Hover (notify user, wait for input)
    
    After action completes:
    ↓
RECOVERY CHECK
    │
    ├─ System stable?
    │  YES → Resume normal operation
    │
    └─ System unstable?
       NO → Trigger next failsafe or land
```

---

## WebSocket Message Flow

```
┌─────────────────────────────────────────────────┐
│ FRONTEND                                         │
│ (Maintains WebSocket connections)               │
│                                                  │
│ const ws = new WebSocket(                        │
│   'ws://127.0.0.1:8000/ws/telemetry'            │
│ );                                               │
└──────────────┬────────────────────────────────────┘
               │ WebSocket
               │ (persistent)
               ↓
┌──────────────────────────────────────────────────┐
│ WEBSOCKET MANAGER (Backend)                      │
│ ├─ Maintains set of active connections          │
│ ├─ Broadcasts messages to all clients           │
│ └─ Handles disconnections                        │
└──────────────┬────────────────────────────────────┘
               │
        ┌──────┴──────┬──────────┬──────────┐
        │             │          │          │
        ↓             ↓          ↓          ↓
    Telemetry   Command     Alert      SLAM
    Service     Executor    System     Updates
        │             │          │          │
        └──────┬──────┴──────┬───┴────┬─────┘
               │             │        │
        ┌──────┴─────┬───────┴────┬───┴──────┐
        │            │            │          │
        ↓            ↓            ↓          ↓
    {               {            {          {
     type:          type:        type:      type:
     telemetry      command_st.  alert      slam_upd.
     data:{...}     data:{...}   data:{..}  data:{..}
    }               }            }          }
        │            │            │          │
        └──────┬─────┴────┬───────┴──────┬───┘
               │          │              │
               └──────────┼──────────────┘
                          │ Send to all
                          │ connected clients
                          ↓
┌──────────────────────────────────────────────────┐
│ FRONTEND RECEIVES MESSAGE                        │
│                                                   │
│ ws.onmessage = (event) => {                      │
│   const msg = JSON.parse(event.data);            │
│   if (msg.type === 'telemetry') {                │
│     updateUI(msg.data);                          │
│   } else if (msg.type === 'alert') {             │
│     showAlert(msg.data);                         │
│   }                                               │
│ }                                                │
└──────────────────────────────────────────────────┘
```

---

This documentation provides a complete view of how all system components work together!
