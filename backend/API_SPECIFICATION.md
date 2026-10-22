# DRONE AI CONTROL BACKEND - API SPECIFICATION

## Base URL
```
http://localhost:8000
```

## Authentication
Currently no authentication. Add JWT if needed for production.

---

## REST API Endpoints

### System Health

#### GET /api/health
Get backend health status

**Response (200):**
```json
{
  "status": "healthy",
  "uptime_seconds": 3600,
  "backend_version": "1.0.0",
  "hardware_connected": true,
  "telemetry_active": true,
  "safety_enabled": true,
  "llm_available": true
}
```

---

### Hardware Status

#### GET /api/status/connection
Get hardware connection status

**Response (200):**
```json
{
  "connected": true,
  "connection_type": "udp",
  "last_heartbeat": "2026-05-08T10:30:45.123456",
  "heartbeat_age_sec": 0.5,
  "connection_string": "udp://192.168.4.2:14550"
}
```

#### GET /api/status/safety
Get safety system status

**Response (200):**
```json
{
  "enabled": true,
  "failsafe_state": "idle",
  "active_threats": [
    {
      "type": "low_battery",
      "severity": "warning",
      "message": "Battery 15%",
      "action": "return_to_home"
    }
  ],
  "total_violations": 5,
  "total_failsafe_triggers": 2,
  "altitude_limit_m": 100.0,
  "speed_limit_ms": 20.0,
  "geofence_radius_m": 100.0,
  "battery_critical_percent": 10.0
}
```

---

### Telemetry

#### GET /api/telemetry
Get latest telemetry frame

**Response (200):**
```json
{
  "connected": true,
  "timestamp": "2026-05-08T10:30:45.123456",
  "altitude_m": 5.2,
  "relative_altitude_m": 5.2,
  "latitude": 0.0,
  "longitude": 0.0,
  "speed_ms": 2.1,
  "heading_deg": 45.0,
  "battery_percent": 85.0,
  "battery_voltage_v": 11.2,
  "battery_current_a": 2.5,
  "accel_x": 0.1,
  "accel_y": -0.05,
  "accel_z": -9.8,
  "gyro_x": 0.01,
  "gyro_y": 0.02,
  "gyro_z": 0.0,
  "pitch_rad": 0.05,
  "roll_rad": -0.02,
  "yaw_rad": 0.785,
  "armed": true,
  "flight_mode": "GUIDED",
  "in_air": true,
  "imu_health": "ok",
  "battery_health": "ok",
  "sensor_health": {
    "imu": "ok",
    "battery": "ok",
    "barometer": "ok",
    "compass": "ok",
    "optical_flow": "not_available",
    "lidar": "not_available",
    "camera": "ok",
    "gps": "not_available"
  },
  "cpu_temp_c": 55.2,
  "latency_ms": 25.0
}
```

#### GET /api/telemetry/history?limit=50
Get telemetry history

**Query Parameters:**
- `limit` (int, optional): Number of frames (default: 50, max: 1000)

**Response (200):**
```json
{
  "frames": [
    { /* telemetry frame */ },
    { /* telemetry frame */ }
  ],
  "count": 50
}
```

#### GET /api/telemetry/statistics
Get telemetry statistics

**Response (200):**
```json
{
  "frames_collected": 10000,
  "update_rate_hz": 10,
  "buffer_size": 100,
  "subscribers": 5,
  "average_altitude_m": 2.5,
  "max_altitude_m": 10.5,
  "max_battery_observed": 100.0,
  "min_battery_observed": 45.0,
  "average_latency_ms": 22.0
}
```

---

### Commands

#### GET /api/commands/types
Get list of supported commands

**Response (200):**
```json
{
  "supported_commands": [
    {
      "type": "arm",
      "description": "Arm drone for flight",
      "parameters": {}
    },
    {
      "type": "disarm",
      "description": "Disarm drone",
      "parameters": {}
    },
    {
      "type": "takeoff",
      "description": "Takeoff to altitude",
      "parameters": {
        "altitude_m": {
          "type": "float",
          "min": 0.5,
          "max": 100.0,
          "default": 1.5
        }
      }
    },
    {
      "type": "move",
      "description": "Move to local position",
      "parameters": {
        "x": { "type": "float" },
        "y": { "type": "float" },
        "z": { "type": "float" }
      }
    }
  ]
}
```

#### POST /api/commands/validate
Validate command before execution

**Request:**
```json
{
  "type": "takeoff",
  "parameters": {
    "altitude_m": 2.0
  }
}
```

**Response (200 - Valid):**
```json
{
  "valid": true,
  "violations": [],
  "message": "Command is safe to execute"
}
```

**Response (400 - Invalid):**
```json
{
  "valid": false,
  "violations": [
    {
      "level": "high",
      "constraint": "max_altitude",
      "message": "Altitude 150m exceeds maximum 100m",
      "value": 150.0,
      "limit": 100.0,
      "action": "hover"
    }
  ],
  "message": "Safety validation failed"
}
```

#### POST /api/commands/arm
Arm drone for flight

**Response (200):**
```json
{
  "command_id": "550e8400-e29b-41d4-a716-446655440000",
  "type": "arm",
  "status": "queued",
  "timestamp": "2026-05-08T10:30:45.123456"
}
```

#### POST /api/commands/takeoff
Queue takeoff command

**Request:**
```json
{
  "altitude_m": 1.5
}
```

**Response (200):**
```json
{
  "command_id": "550e8400-e29b-41d4-a716-446655440000",
  "type": "takeoff",
  "status": "queued",
  "timestamp": "2026-05-08T10:30:45.123456"
}
```

#### POST /api/commands/land
Land drone

**Response (200):**
```json
{
  "command_id": "550e8400-e29b-41d4-a716-446655440000",
  "type": "land",
  "status": "queued",
  "timestamp": "2026-05-08T10:30:45.123456"
}
```

#### POST /api/commands/hover
Hover in place

**Response (200):**
```json
{
  "command_id": "550e8400-e29b-41d4-a716-446655440000",
  "type": "hover",
  "status": "queued",
  "timestamp": "2026-05-08T10:30:45.123456"
}
```

#### POST /api/commands/move
Move to position

**Request:**
```json
{
  "x": 10.0,
  "y": 5.0,
  "z": 2.0
}
```

**Response (200):**
```json
{
  "command_id": "550e8400-e29b-41d4-a716-446655440000",
  "type": "move",
  "status": "queued",
  "timestamp": "2026-05-08T10:30:45.123456"
}
```

#### POST /api/commands/emergency-stop
Emergency stop (disarm immediately)

**Response (200):**
```json
{
  "command_id": "550e8400-e29b-41d4-a716-446655440000",
  "type": "emergency_stop",
  "status": "queued",
  "timestamp": "2026-05-08T10:30:45.123456"
}
```

#### GET /api/commands/{command_id}
Get command status

**Response (200):**
```json
{
  "command_id": "550e8400-e29b-41d4-a716-446655440000",
  "type": "takeoff",
  "parameters": {
    "altitude_m": 1.5
  },
  "status": "completed",
  "timestamp": "2026-05-08T10:30:45.123456",
  "result": {
    "message": "Takeoff successful"
  },
  "error": null
}
```

#### GET /api/commands/history?limit=50
Get command execution history

**Query Parameters:**
- `limit` (int, optional): Number of commands (default: 50, max: 500)

**Response (200):**
```json
{
  "commands": [
    { /* command object */ },
    { /* command object */ }
  ],
  "count": 50
}
```

#### GET /api/commands/queue
Get command queue status

**Response (200):**
```json
{
  "queue_size": 2,
  "executing": true,
  "current_command": {
    "command_id": "550e8400-e29b-41d4-a716-446655440000",
    "type": "takeoff",
    "status": "executing"
  }
}
```

---

### Navigation & SLAM

#### GET /api/navigation/map
Get occupancy grid and map data

**Response (200):**
```json
{
  "grid": [
    [0.0, 0.0, 0.1],
    [0.0, 0.5, 0.1],
    [0.1, 0.1, 0.0]
  ],
  "grid_resolution_m": 0.1,
  "current_position": {
    "x": 0.0,
    "y": 0.0,
    "z": 5.0
  },
  "origin_position": {
    "x": 0.0,
    "y": 0.0,
    "z": 0.0
  },
  "distance_to_origin_m": 5.0,
  "heading_to_origin_deg": 180.0,
  "slam_tracking": true,
  "tracking_quality": 0.85
}
```

#### GET /api/navigation/trajectory
Get recorded flight trajectory

**Response (200):**
```json
{
  "trajectory": [
    { "x": 0.0, "y": 0.0, "z": 0.0, "timestamp": "2026-05-08T10:30:00" },
    { "x": 0.5, "y": 0.0, "z": 0.5, "timestamp": "2026-05-08T10:30:05" },
    { "x": 1.0, "y": 0.0, "z": 1.0, "timestamp": "2026-05-08T10:30:10" }
  ]
}
```

#### POST /api/navigation/mark-home
Mark current position as home

**Response (200):**
```json
{
  "home_position": {
    "x": 0.5,
    "y": 1.2,
    "z": 2.0
  },
  "message": "Home marked"
}
```

#### GET /api/navigation/return-to-home
Get return-to-home command

**Response (200):**
```json
{
  "type": "return_to_home",
  "destination_x": 0.0,
  "destination_y": 0.0,
  "destination_z": 0.0,
  "current_distance_m": 5.2,
  "heading_deg": 225.0,
  "estimated_time_s": 1.04
}
```

---

### AI/LLM

#### POST /api/interpret
Interpret natural language command

**Request:**
```json
{
  "input": "Make a circle of radius 2 meters"
}
```

**Response (200):**
```json
{
  "type": "follow_path",
  "parameters": {
    "path_type": "circle",
    "radius_m": 2.0,
    "altitude_m": 1.5
  },
  "confidence": 0.92,
  "explanation": "Interpreted as circular path at 1.5m altitude"
}
```

**Response (400 - Interpretation Failed):**
```json
{
  "error": "Could not interpret command",
  "message": "LLM failed to understand input"
}
```

---

## WebSocket Endpoints

### Connection
```javascript
// Telemetry stream
const telemWs = new WebSocket('ws://localhost:8000/ws/telemetry');

// Event stream  
const eventWs = new WebSocket('ws://localhost:8000/ws/events');

// Navigation stream
const navWs = new WebSocket('ws://localhost:8000/ws/navigation');
```

### Event Messages

#### telemetry_update
Real-time telemetry frame (10 Hz)

```json
{
  "type": "telemetry_update",
  "timestamp": "2026-05-08T10:30:45.123456",
  "data": { /* telemetry frame */ }
}
```

#### command_status
Command execution status change

```json
{
  "type": "command_status",
  "timestamp": "2026-05-08T10:30:45.123456",
  "data": {
    "command_id": "550e8400-e29b-41d4-a716-446655440000",
    "status": "executing",
    "type": "takeoff"
  }
}
```

#### failsafe_event
Safety system failsafe triggered

```json
{
  "type": "failsafe_event",
  "timestamp": "2026-05-08T10:30:45.123456",
  "data": {
    "type": "low_battery",
    "severity": "warning",
    "message": "Battery 15%",
    "action": "return_to_home"
  }
}
```

#### navigation_update
SLAM/map update (1 Hz)

```json
{
  "type": "navigation_update",
  "timestamp": "2026-05-08T10:30:45.123456",
  "data": { /* navigation data */ }
}
```

#### connection_change
Hardware connection status change

```json
{
  "type": "connection_change",
  "timestamp": "2026-05-08T10:30:45.123456",
  "data": {
    "connected": true,
    "timestamp": "2026-05-08T10:30:45.123456"
  }
}
```

---

## Error Responses

### 400 Bad Request
```json
{
  "detail": "Invalid request parameters"
}
```

### 404 Not Found
```json
{
  "detail": "Resource not found"
}
```

### 500 Internal Server Error
```json
{
  "detail": "Internal server error",
  "error_id": "550e8400-e29b-41d4-a716-446655440000"
}
```

---

## Rate Limiting

- **Telemetry:** 100 req/min
- **Commands:** 10 req/min
- **WebSocket:** 1 connection per client

---

## Examples

### Example: Complete Takeoff Sequence
```bash
# 1. Get status
curl http://localhost:8000/api/health

# 2. Check safety
curl http://localhost:8000/api/status/safety

# 3. Validate command
curl -X POST http://localhost:8000/api/commands/validate \
  -H "Content-Type: application/json" \
  -d '{"type": "arm", "parameters": {}}'

# 4. Arm drone
curl -X POST http://localhost:8000/api/commands/arm

# 5. Validate takeoff
curl -X POST http://localhost:8000/api/commands/validate \
  -H "Content-Type: application/json" \
  -d '{"type": "takeoff", "parameters": {"altitude_m": 1.5}}'

# 6. Takeoff
curl -X POST http://localhost:8000/api/commands/takeoff \
  -H "Content-Type: application/json" \
  -d '{"altitude_m": 1.5}'

# 7. Monitor telemetry
wscat -c ws://localhost:8000/ws/telemetry
```
