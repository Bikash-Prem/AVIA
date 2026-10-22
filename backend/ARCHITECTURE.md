# BACKEND ARCHITECTURE DOCUMENTATION

## Overview

The drone control backend is a production-grade, asynchronous Python FastAPI application that bridges the frontend UI with autonomous drone hardware. It implements real-time telemetry streaming, LLM-powered command interpretation, safety systems, and GPS-denied navigation.

## System Architecture

```
Frontend (Web UI)
    ↓
    ├→ REST API (HTTP)
    │   ├ /api/telemetry
    │   ├ /api/commands
    │   ├ /api/status
    │   └ /api/connection
    │
    └→ WebSocket (Real-time)
        ├ /ws/telemetry
        ├ /ws/events
        └ /ws/control

         ↓↓↓

FastAPI Backend
    ├─ API Routes (request/response)
    │   ├ commands.py - Command execution
    │   └ handlers.py - WebSocket handlers
    │
    ├─ Services (business logic)
    │   ├ command_executor - Command pipeline
    │   └ WebSocket manager - Broadcasting
    │
    ├─ Core Systems
    │   ├ hardware/interface.py - MAVLink/MAVSDK
    │   ├ telemetry/service.py - Real-time telemetry
    │   ├ safety/system.py - Constraint validation
    │   ├ llm/interpreter.py - Natural language processing
    │   └ navigation/manager.py - GPS-denied positioning
    │
    ├─ Database
    │   ├ models.py - SQLAlchemy ORM
    │   └ session.py - Connection pool
    │
    └─ Configuration
        └ config/settings.py - Environment-based config

         ↓↓↓

Drone Hardware
    ├─ Pixhawk/PX4 Flight Controller
    │   ├ MAVLink protocol
    │   ├ Serial/UDP/TCP connection
    │   └ Telemetry packets
    │
    ├─ Sensors
    │   ├ IMU (9-DOF)
    │   ├ Barometer
    │   ├ Compass
    │   ├ Optical flow
    │   └ Depth sensor/LiDAR
    │
    ├─ Camera
    │   └ USB/UART video stream
    │
    └─ Local Services
        ├ SLAM node (ROS2/ORB-SLAM2)
        └ Ollama LLM service
```

## Module Breakdown

### 1. Hardware Abstraction Layer (`hardware/interface.py`)

**Purpose**: Unified interface for drone communication regardless of connection type.

**Classes**:
- `DroneHardwareInterface` - Abstract base class
- `MAVLinkDroneInterface` - Real MAVLink implementation via MAVSDK
- `SimulatedDroneInterface` - Testing interface
- `DroneHardwareManager` - Factory and lifecycle management

**Key Features**:
- Automatic hardware detection
- Connection pooling
- Heartbeat monitoring
- Real data only (no faking)
- Async/await pattern

**Connection Types**:
- Serial: `/dev/ttyUSB0` (Linux/Mac), `COM3` (Windows)
- UDP: `127.0.0.1:14550` (MAVProxy default)
- TCP: Alternative TCP connection

### 2. Telemetry Service (`telemetry/service.py`)

**Purpose**: Continuous collection and streaming of drone sensor data.

**Features**:
- Configurable update rate (10Hz default)
- Real-time subscriber pattern
- History buffer (100 samples)
- Zero fake data guarantee
- Automatic disconnection handling

**Data Collected**:
- Position (x, y, z in local coordinates)
- Velocity (vx, vy, vz)
- Attitude (roll, pitch, yaw)
- Battery (percent, voltage, current)
- Sensor health status
- SLAM tracking confidence
- Signal strength & latency

### 3. Safety System (`safety/system.py`)

**Purpose**: Constraint validation and failsafe management.

**Constraints Enforced**:
- Maximum altitude: 100m (configurable)
- Minimum altitude: 0.5m (when flying)
- Maximum speed: 20m/s
- Battery critical: 15%
- Battery warning: 25%
- Signal loss timeout: 5 seconds
- Maximum tilt angle: 45°
- SLAM tracking requirement (GPS-denied)
- Collision avoidance
- Geofencing

**Failsafe Levels**:
- IDLE: No threats
- WARNING: Threshold crossed
- ARMED: Ready to trigger
- TRIGGERED: Failsafe executing (land/RTL)

**Safety Actions**:
- PREVENT: Block command
- LIMIT: Reduce command value
- WARN: Alert user
- LAND: Initiate landing
- RTL: Return to launch

### 4. LLM Interpreter (`llm/interpreter.py`)

**Purpose**: Convert natural language commands to structured drone actions.

**Integration**:
- Local Ollama instance (http://localhost:11434)
- Model: neural-chat (lightweight)
- Response format: JSON with command type + parameters
- Confidence scoring (0-1)

**Supported Commands**:
```
takeoff [altitude_m]
land
hover
move [x] [y] [z]
rotate [heading_degrees]
circle [radius_m] [height_m]
scan_area [x1] [y1] [x2] [y2]
rtl (return to launch)
emergency_stop
follow_path [waypoints]
```

**Example Flow**:
```
User: "Make a circle of radius 2 meters"
    ↓
Ollama LLM
    ↓
{
  "command_type": "circle",
  "parameters": {"radius": 2, "height": 1.5},
  "confidence": 0.92
}
```

### 5. Command Executor (`services/command_executor.py`)

**Purpose**: Queuing, validation, and execution of drone commands.

**Pipeline**:
```
1. LLM Interpretation
   ↓
2. Safety Validation
   ↓
3. Hardware Check (connected?)
   ↓
4. Action Execution (arm, takeoff, move, etc.)
   ↓
5. Status Reporting
   ↓
6. Logging & History
```

**States**:
- QUEUED: Waiting to execute
- VALIDATING: Safety checks
- EXECUTING: Running
- COMPLETED: Success
- FAILED: Error
- CANCELLED: User cancel

**Features**:
- Priority queue (high priority for manual control)
- Timeout handling (30 seconds default)
- Retry logic (3 attempts)
- Command history with timing
- Error tracking

### 6. WebSocket Management (`websocket/manager.py` & `handlers.py`)

**Purpose**: Real-time bidirectional communication.

**Endpoints**:

1. **`/ws/telemetry`** - Streaming telemetry
   - Frequency: 10Hz (configurable)
   - One-way: Backend → Frontend
   - Payload: Position, velocity, attitude, battery, sensors

2. **`/ws/events`** - System events
   - Command status changes
   - Alerts and warnings
   - Connection changes
   - SLAM updates

3. **`/ws/control`** - Manual control input
   - Joystick input
   - Velocity commands
   - Direct motor commands

**Message Format**:
```json
{
  "type": "telemetry|command_status|alert|connection_status|slam_update",
  "timestamp": "2024-05-07T10:30:45.123Z",
  "data": {...}
}
```

### 7. Navigation Manager (`navigation/manager.py`)

**Purpose**: GPS-denied local navigation and path planning.

**Capabilities**:
- Local coordinate system (x, y, z)
- Waypoint planning
- Circular paths
- Area scanning (lawn-mower pattern)
- Trajectory tracking
- Explored area bounds

**Integration with SLAM**:
- Uses SLAM for localization
- Builds occupancy grid
- Obstacle avoidance
- Map visualization

### 8. Database (`database/models.py` & `session.py`)

**Purpose**: Persistent storage of flight data, commands, and logs.

**Tables**:
- `flight_sessions` - Flight record metadata
- `commands` - Command history with results
- `telemetry_logs` - Raw sensor data
- `system_alerts` - Warnings and critical events
- `sensor_calibration` - Calibration data
- `safety_parameters` - Constraint values
- `drone_config` - Drone configuration

**Storage**: SQLite (default, easily upgradeable to PostgreSQL)

## API Routes

### REST Endpoints

```
GET  /api/telemetry              - Current telemetry
GET  /api/status                 - System status
GET  /api/connection             - Connection status
POST /api/commands               - Send AI command
POST /api/quick-action           - Quick actions (Takeoff, Land, etc.)
GET  /api/command-history        - Command history
POST /api/connect                - Initiate connection
POST /api/disconnect             - Disconnect from drone
GET  /api/safety/status          - Safety system status
POST /api/emergency-stop         - Emergency disarm
GET  /api/health                 - Health check
```

### WebSocket Endpoints

```
WS   /ws/telemetry               - Telemetry stream
WS   /ws/events                  - System events
WS   /ws/control                 - Manual control
```

## Command Execution Pipeline

### Step 1: User Command
```
Frontend: "Make a circle of radius 2 meters"
POST /api/commands
```

### Step 2: LLM Interpretation
```python
action, confidence, interpretation = await llm_interpreter.interpret_command(
    "Make a circle of radius 2 meters"
)
# Result:
# {
#   "type": "circle",
#   "parameters": {"radius": 2, "height": 1.5},
#   "confidence": 0.92
# }
```

### Step 3: Safety Validation
```python
valid, error = await safety_system.validate_command({
    "type": "circle",
    "radius": 2,
    "height": 1.5
})
# Checks: altitude bounds, speed limits, sensor health, etc.
```

### Step 4: Hardware Check
```python
interface = await hardware_manager.get_interface()
connected = await interface.is_connected()
# If not connected, command fails immediately
```

### Step 5: Execution
```python
# Get current position from telemetry
# Generate waypoints for circular path
waypoints = await navigation_manager.generate_circular_path(
    center=current_position,
    radius=2.0,
    height=1.5
)
# Execute waypoint following
for waypoint in waypoints:
    await interface.set_position(waypoint.x, waypoint.y, waypoint.z)
    await asyncio.sleep(3)  # Wait at each point
```

### Step 6: Status Reporting
```
WebSocket broadcast:
{
  "type": "command_status",
  "data": {
    "command_id": "abc123",
    "status": "completed",
    "result_message": "Circle completed successfully"
  }
}
```

## Safety Philosophy

### Core Principle
**Safety overrides AI. Manual override overrides everything.**

### Real Hardware Only
- NO fake telemetry
- NO simulated sensor values
- If hardware disconnected → return "disconnected" state
- Never generate fake battery levels, GPS, or IMU data

### Multi-Layer Safety
1. **Pre-execution validation** - Check constraints before allowing action
2. **Runtime monitoring** - Watch telemetry for constraint violations
3. **Failsafe system** - Automatic recovery on signal loss
4. **Manual override** - Pilot can always take control
5. **Emergency stop** - Immediate disarm without intermediate steps

### Failsafe Actions
- Battery critical (15%) → Land
- Signal loss (>5 sec) → Return to launch
- SLAM tracking lost → Hover/land
- Sensor failure → Alert + hover
- IMU unstable → Level aircraft
- Motor failure → Emergency land

## Async Architecture

All operations are non-blocking using Python asyncio:

```
Main Event Loop
├─ Command executor task
├─ Telemetry collection task
├─ WebSocket broadcasting task
├─ Safety monitoring task
└─ Database operations (async)
```

**Benefits**:
- Single-threaded concurrency
- No GIL contention
- Scalable to many concurrent connections
- Responsive even under load

## Configuration

### Environment Variables (.env)
```env
ENVIRONMENT=development
DRONE_TYPE=pixhawk_px4
CONNECTION_TYPE=udp
UDP_TARGET_IP=127.0.0.1
UDP_TARGET_PORT=14550
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=neural-chat
MAX_ALTITUDE_M=100.0
MAX_SPEED_MS=20.0
SAFETY_ENABLED=true
```

### Runtime Settings
- Telemetry rate: 10 Hz
- Command queue size: 100
- Command timeout: 30 seconds
- WebSocket ping: 30 seconds
- Battery check interval: 1 Hz

## Error Handling

### Hardware Disconnection
```
Drone disconnects
    ↓
Telemetry returns "connected: false"
    ↓
WebSocket broadcasts connection status
    ↓
New commands fail immediately
    ↓
Frontend shows disconnection message
```

### Command Failure
```
Command execution error
    ↓
Result logged to database
    ↓
Status sent to frontend via WebSocket
    ↓
User sees error message + reason
```

### Sensor Failure
```
Sensor health check fails
    ↓
Alert generated (severity: critical)
    ↓
Broadcast to frontend
    ↓
Safety system may trigger failsafe
```

## Performance Considerations

### Scalability
- Can handle 10+ concurrent WebSocket connections
- Telemetry at 10Hz with 100 sample history
- Database with 1M+ records via indexing
- MAVSDK handles MAVLink protocol overhead

### Latency
- Typical end-to-end: 50-100ms
- WebSocket ping/pong: 30s keep-alive
- Command execution: 100-500ms

### Resource Usage
- Python process: ~100-200 MB
- Database: Grows with flight duration (~1KB per second of logging)
- Network: ~5 KB/s for telemetry stream

## Security Notes

### Current Implementation
- No authentication (local network only)
- CORS configured for localhost
- No encryption (local deployment)

### Production Deployment Considerations
- Add JWT authentication
- Enable HTTPS/WSS
- Implement rate limiting
- Add request validation
- Use environment secrets
- Enable SQL injection prevention (SQLAlchemy handles this)

## Testing

### Unit Tests
```python
pytest backend/tests/test_command_executor.py
pytest backend/tests/test_safety_system.py
```

### Integration Tests
```python
pytest backend/tests/test_integration.py -v
```

### Hardware Testing
```bash
# Connect to simulation
python main.py --environment testing

# Should connect to simulated drone
# Can test full pipeline without hardware
```

## Deployment

### Development
```bash
cd backend
pip install -r requirements.txt
python main.py
```

### Production
```bash
# Use Gunicorn with multiple workers
gunicorn -w 4 -k uvicorn.workers.UvicornWorker \
  --bind 0.0.0.0:8000 main:app
```

### Docker
See `Dockerfile` for containerization

## Future Enhancements

### Planned Features
1. ROS2 integration for SLAM
2. Advanced obstacle avoidance
3. Automated mission planning
4. Terrain mapping
5. Multi-drone coordination
6. Gesture recognition
7. Object tracking
8. Precision landing

### Optimization Opportunities
1. Hardware acceleration for vision processing
2. Edge computing for SLAM
3. Compressed telemetry for bandwidth savings
4. Predictive failsafe systems
5. Machine learning for trajectory optimization

