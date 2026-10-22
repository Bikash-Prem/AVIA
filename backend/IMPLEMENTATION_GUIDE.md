# DRONE AI CONTROL BACKEND - COMPLETE ARCHITECTURE GUIDE

## Project Status
✓ Hardware Interface (MAVLink/MAVSDK)
✓ Telemetry Service (Real-time streaming)
✓ Safety System (Constraints & Failsafes)
✓ Command Executor (Queue & Pipeline)
✓ LLM Interpreter (Ollama integration)
⏳ API Routes & WebSocket Handlers
⏳ Navigation/SLAM Manager
⏳ Database Models & Session Management

---

## COMPLETED MODULES

### 1. Hardware Interface (`hardware/interface.py`)
**Purpose:** Abstraction layer for drone communication via MAVLink

**Key Features:**
- MAVLink connection via MAVSDK (Serial/UDP/TCP)
- Real hardware detection - NO simulation
- Sensor health monitoring
- Heartbeat detection (3s timeout)
- Background telemetry collection

**Key Methods:**
```python
await interface.connect()           # Connect to real hardware
await interface.disconnect()        # Safe disconnect
await interface.is_connected()      # Check actual connection
await interface.get_telemetry()     # Get real sensor data
await interface.get_sensor_health() # Get sensor status
await interface.arm()               # Arm for flight
await interface.takeoff(altitude)   # Takeoff to altitude
await interface.set_velocity(vx, vy, vz)  # Velocity control
await interface.emergency_stop()    # Immediate disarm
```

**Configuration:**
```python
settings.connection_type = ConnectionType.UDP  # or SERIAL/TCP
settings.udp_target_ip = "127.0.0.1"
settings.udp_target_port = 14550
settings.serial_port = "/dev/ttyUSB0"  # or COM3 on Windows
settings.serial_baudrate = 921600
```

---

### 2. Telemetry Service (`telemetry/service.py`)
**Purpose:** Real-time sensor data aggregation & streaming

**Features:**
- 10 Hz update rate (configurable)
- Only real hardware data (no faking)
- Anomaly detection (low battery, sensor failure, high latency)
- WebSocket subscriber management
- 100-frame circular buffer

**Data Provided:**
- Altitude, position, speed, heading
- Battery %, voltage, current
- IMU (accelerometers, gyros), attitude (pitch/roll/yaw)
- Sensor health status
- System latency & CPU temperature
- Armed/in_air/flight_mode state

**Usage:**
```python
await telemetry_service.start()  # Start collection
latest = await telemetry_service.get_latest()  # Get latest TelemetryFrame
history = await telemetry_service.get_buffer()  # Get 100-frame history
await telemetry_service.subscribe(callback)  # Subscribe to updates
```

---

### 3. Safety System (`safety/system.py` + `safety/constraints.py`)
**Purpose:** Prevents dangerous operations via constraint validation

**Core Features:**
- Altitude limits (0.5m - 100m default)
- Speed limits (20 m/s horizontal, 5 m/s vertical)
- Geofencing (circular, configurable radius)
- Battery constraints (critical at 10%, warning at 15%)
- Sensor health checks
- Latency monitoring

**Failsafe Events:**
```
- LOW_BATTERY (< 15%)
- CRITICAL_BATTERY (< 10%) → emergency land
- SIGNAL_LOSS → return to home
- SENSOR_FAILURE → emergency land
- OBSTACLE_DETECTED → hover
- GEOFENCE_BREACH → return to geofence
- HIGH_LATENCY (> 1000ms) → hover
```

**Validation:**
```python
valid, violations, rec = await safety_system.validate_command(
    {"type": "takeoff", "altitude_m": 50},
    current_state
)
# Returns: (bool, List[SafetyViolation], str)
```

**Emergency Operations:**
```python
await safety_system.emergency_stop()  # User-triggered emergency stop
```

---

### 4. Command Executor (`services/command_executor.py`)
**Purpose:** Queue-based command execution with validation

**Pipeline:**
```
User Input
  ↓
Queue (priority-sorted)
  ↓
Validate (Safety)
  ↓
Check Failsafes
  ↓
Execute on Hardware
  ↓
Monitor & Log
```

**Supported Commands:**
```python
CommandType.ARM          # Arm drone
CommandType.DISARM       # Disarm drone
CommandType.TAKEOFF      # Takeoff to altitude_m
CommandType.LAND         # Land
CommandType.HOVER        # Hover in place
CommandType.MOVE         # Move to (x, y, z)
CommandType.SET_VELOCITY # Set velocity (vx, vy, vz)
CommandType.ROTATE       # Set heading (heading_deg)
CommandType.EMERGENCY_STOP  # Immediate stop
```

**Usage:**
```python
cmd_id = await command_executor.execute_command(
    CommandType.TAKEOFF,
    {"altitude_m": 2.0},
    priority=0
)
# Returns: command_id (uuid)

await command_executor.register_status_callback(on_status)  # Monitor status
```

---

### 5. LLM Interpreter (`llm/interpreter.py`)
**Purpose:** Convert natural language to structured commands

**Features:**
- Local Ollama integration (NO cloud APIs)
- Configurable models (default: neural-chat)
- JSON output parsing
- Confidence scoring
- Interpretation history

**Supported Input Examples:**
```
"Make a circle of radius 2 meters"
  → {"type": "follow_path", "parameters": {"path_type": "circle", "radius_m": 2.0}}

"Fly to 1.5 meters altitude"
  → {"type": "takeoff", "parameters": {"altitude_m": 1.5}}

"Go forward 5 meters"
  → {"type": "move", "parameters": {"x": 5.0, "y": 0.0, "z": 0.0}}
```

**Configuration:**
```python
settings.ollama_base_url = "http://localhost:11434"
settings.ollama_model = "neural-chat"  # or mistral, llama2, etc.
settings.ollama_timeout = 30
```

**Usage:**
```python
action, confidence, explanation = await llm_interpreter.interpret_command(
    "Make a 3 meter circle"
)
# Returns: (Dict, float, str)
```

---

## REMAINING MODULES (TO IMPLEMENT)

### 6. API Routes (`api/routes/commands.py`)
**Endpoints Needed:**
```
POST   /api/commands               # Execute command
GET    /api/commands/{id}          # Get command status
GET    /api/commands/history       # Get command history
POST   /api/emergency-stop         # Emergency stop
GET    /api/telemetry              # Get latest telemetry
GET    /api/telemetry/history      # Get telemetry history
GET    /api/status/connection      # Hardware connection status
GET    /api/status/safety          # Safety system status
GET    /api/navigation/map         # SLAM map/grid
GET    /api/navigation/trajectory  # Drone trajectory
```

### 7. WebSocket Handlers (`websocket/handlers.py`)
**Events:**
```
telemetry_update        → Broadcast latest telemetry frame
command_status         → Command execution status change
connection_change      → Hardware connection/disconnection
safety_event           → Safety violation or failsafe
alert                  → System alerts
slam_update            → SLAM map updates
video_stream           → Camera feed metadata
```

### 8. Navigation/SLAM (`navigation/manager.py`)
**Features:**
- Local coordinate mapping
- Occupancy grid
- Explored area tracking
- Obstacle detection
- Trajectory recording
- Return-to-origin calculation

### 9. Database (`database/models.py` + `database/session.py`)
**Models:**
- FlightSession (flights, battery, statistics)
- Command (command history with parameters)
- TelemetryLog (raw telemetry recording)
- SystemAlert (safety/failsafe events)

---

## ARCHITECTURE OVERVIEW

```
┌─────────────────────────────────────┐
│      Frontend Web UI                │
│  (HTML/JS - Already Complete)       │
└────────────┬────────────────────────┘
             │
    ┌────────┴────────┐
    │                 │
    ↓                 ↓
┌─────────────┐  ┌─────────────┐
│  REST API   │  │  WebSocket  │
│ (FastAPI)   │  │  (Events)   │
└────────┬────┘  └────────┬────┘
         │                │
         └────────┬───────┘
                  ↓
         ┌────────────────┐
         │  FastAPI Core  │
         └────────┬───────┘
                  │
    ┌─────────────┼──────────────┐
    │             │              │
    ↓             ↓              ↓
┌──────────┐  ┌──────────┐  ┌──────────┐
│Telemetry │  │ Command  │  │  Safety  │
│ Service  │  │ Executor │  │  System  │
└────┬─────┘  └────┬─────┘  └────┬─────┘
     │             │             │
     └─────────────┼─────────────┘
                   │
                   ↓
         ┌────────────────────┐
         │ Hardware Interface │
         │   (MAVLink/MAVSDK) │
         └────────┬───────────┘
                  │
                  ↓
         ┌────────────────────┐
         │ Drone Hardware     │
         │ (Pixhawk/PX4)      │
         └────────────────────┘
```

---

## CONFIGURATION HIERARCHY

1. **Settings** (`config/settings.py`)
   - Environment-based (dev/prod/test)
   - Database URL
   - WebSocket limits
   - Drone type & connection params
   - Telemetry rates
   - LLM settings
   - Safety limits

2. **Safety Constraints** (`safety/constraints.py`)
   - Altitude min/max
   - Speed limits
   - Geofence
   - Battery thresholds
   - Sensor requirements

3. **Hardware Config** (`hardware/interface.py`)
   - Connection type (Serial/UDP/TCP)
   - Port/baud rate
   - Timeout values

---

## KEY DESIGN PRINCIPLES

✅ **Real Hardware Only**
- No fake telemetry
- No simulation values
- Hardware disconnection → empty/disconnected state

✅ **Safety First**
- All commands validated before execution
- Safety overrides AI decisions
- Failsafes are mandatory
- No manual override of critical constraints

✅ **Async Throughout**
- All I/O operations are async
- Background tasks use asyncio
- No blocking calls

✅ **Modular & Testable**
- Independent services
- Global singleton instances
- Clean interfaces
- Dependency injection ready

✅ **Production-Ready**
- Comprehensive logging
- Error handling
- Health monitoring
- Graceful degradation

---

## DEPLOYMENT CHECKLIST

- [ ] Install MAVSDK: `pip install mavsdk==1.4.13`
- [ ] Install Ollama locally: https://ollama.ai
- [ ] Download model: `ollama pull neural-chat`
- [ ] Test hardware connection
- [ ] Verify telemetry output
- [ ] Test safety constraints
- [ ] Create database
- [ ] Configure WiFi/UDP endpoint
- [ ] Test emergency stop

---

## NEXT STEPS

1. Complete API routes with FastAPI
2. Add WebSocket event broadcasting
3. Implement SLAM map management
4. Create database models and migrations
5. Build frontend integration tests
6. Deploy to Raspberry Pi / edge device
