# API SPECIFICATION & EXAMPLES

## Base URL
```
Development: http://127.0.0.1:8000
Production: https://api.drone-control.com
```

## Authentication (Future)
```
Headers: Authorization: Bearer <token>
```

---

## REST API ENDPOINTS

### Telemetry

#### GET /api/telemetry
Get current drone telemetry data.

**Response**:
```json
{
  "timestamp": "2024-05-07T10:30:45.123Z",
  "position": {
    "x": 0.5,
    "y": 0.3,
    "z": 1.5
  },
  "velocity": {
    "x": 0.0,
    "y": 0.0,
    "z": 0.0
  },
  "attitude": {
    "roll": 0.1,
    "pitch": -0.05,
    "yaw": 90.5
  },
  "battery": {
    "percent": 78.5,
    "voltage": 12.6,
    "current": 5.2
  },
  "armed": true,
  "flying": true,
  "flight_mode": "GUIDED",
  "sensor_health": {
    "imu": true,
    "compass": true,
    "gps": false,
    "optical_flow": true,
    "lidar": true
  },
  "slam": {
    "tracking": true,
    "confidence": 0.95,
    "map_points": 2847
  },
  "signal_strength_percent": 98.0,
  "latency_ms": 45.2
}
```

---

#### GET /api/status
Get overall system status.

**Response**:
```json
{
  "connected": true,
  "drone_armed": true,
  "flying": true,
  "flight_mode": "GUIDED",
  "current_telemetry": { /* ... */ },
  "safety_status": {
    "safety_enabled": true,
    "current_threats": [],
    "geofence_active": true,
    "battery_safe": true,
    "signal_strength_ok": true,
    "imu_healthy": true,
    "slam_tracking_ok": true,
    "collision_avoidance_active": true,
    "failsafe_status": "idle"
  },
  "active_alerts": [],
  "latency_ms": 45.2
}
```

---

#### GET /api/connection
Get drone connection status.

**Response**:
```json
{
  "connected": true,
  "drone_type": "Pixhawk PX4",
  "connection_type": "MAVLink UDP",
  "flight_controller_type": "PX4",
  "fw_version": "1.14.0",
  "last_heartbeat": "2024-05-07T10:30:45.123Z",
  "error_message": null
}
```

**Disconnected Response**:
```json
{
  "connected": false,
  "drone_type": "Pixhawk PX4",
  "connection_type": "MAVLink UDP",
  "flight_controller_type": null,
  "fw_version": null,
  "last_heartbeat": null,
  "error_message": "Unable to connect to 127.0.0.1:14550"
}
```

---

### Commands

#### POST /api/commands
Send AI-interpreted command.

**Request**:
```json
{
  "command_text": "Make a circle of radius 2 meters",
  "priority": 0
}
```

**Parameters**:
- `command_text` (required): Natural language command
- `priority` (optional): 0=normal, >0=high priority

**Response**:
```json
{
  "command_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "status": "queued",
  "message": "Command queued for execution",
  "ai_interpretation": {
    "type": "circle",
    "parameters": {
      "radius": 2.0,
      "height": 1.5
    }
  },
  "estimated_duration_sec": 45.0
}
```

**Example Requests**:
```bash
# Simple command
curl -X POST http://127.0.0.1:8000/api/commands \
  -H "Content-Type: application/json" \
  -d '{
    "command_text": "Takeoff to 2 meters"
  }'

# High priority command
curl -X POST http://127.0.0.1:8000/api/commands \
  -H "Content-Type: application/json" \
  -d '{
    "command_text": "Emergency land",
    "priority": 10
  }'
```

---

#### POST /api/quick-action
Execute quick action (no LLM interpretation).

**Request**:
```json
{
  "action": "Takeoff"
}
```

**Supported Actions**:
- Takeoff
- Land
- Hover
- RTL (Return to Launch)
- Emergency Stop

**Response**:
```json
{
  "command_id": "xyz789",
  "status": "queued",
  "message": "Takeoff command queued"
}
```

**Example**:
```bash
curl -X POST http://127.0.0.1:8000/api/quick-action \
  -H "Content-Type: application/json" \
  -d '{"action": "Takeoff"}'
```

---

#### GET /api/command-history
Get command execution history.

**Query Parameters**:
- `limit` (optional): Number of recent commands to return (default: 50)

**Response**:
```json
{
  "total_commands": 5,
  "entries": [
    {
      "command_id": "cmd001",
      "user_input": "Takeoff",
      "command_type": "takeoff",
      "status": "completed",
      "ai_confidence": 0.99,
      "timestamp": "2024-05-07T10:30:00Z",
      "duration_sec": 3.2,
      "result_message": "Takeoff successful"
    },
    {
      "command_id": "cmd002",
      "user_input": "Make a circle",
      "command_type": "circle",
      "status": "executing",
      "ai_confidence": 0.92,
      "timestamp": "2024-05-07T10:30:03Z",
      "duration_sec": null,
      "result_message": null
    }
  ]
}
```

---

### Hardware Control

#### POST /api/connect
Connect to drone.

**Response**:
```json
{
  "status": "connected"
}
```

**Example**:
```bash
curl -X POST http://127.0.0.1:8000/api/connect
```

---

#### POST /api/disconnect
Disconnect from drone (graceful).

**Response**:
```json
{
  "status": "disconnected"
}
```

---

### Safety

#### GET /api/safety/status
Get safety system status.

**Response**:
```json
{
  "safety_enabled": true,
  "current_threats": [
    "battery_warning"
  ],
  "geofence_active": true,
  "battery_safe": false,
  "signal_strength_ok": true,
  "imu_healthy": true,
  "slam_tracking_ok": true,
  "collision_avoidance_active": true,
  "failsafe_status": "warning"
}
```

**Threat Types**:
- `battery_critical` - Battery < 15%
- `battery_warning` - Battery < 25%
- `signal_loss` - Signal < 10%
- `slam_loss` - SLAM tracking lost
- `imu_unstable` - IMU health < 0.8
- `high_latency` - Latency > 500ms

---

#### POST /api/emergency-stop
Emergency disarm (immediate).

**Response**:
```json
{
  "status": "emergency stop executed"
}
```

**Important**: This is irreversible and requires manual re-arming.

```bash
curl -X POST http://127.0.0.1:8000/api/emergency-stop
```

---

### Settings

#### GET /api/settings/drone
Get drone settings.

**Response**:
```json
{
  "max_altitude_m": 100.0,
  "max_speed_ms": 20.0,
  "battery_warning_percent": 25.0,
  "battery_critical_percent": 15.0
}
```

---

#### GET /api/settings/safety
Get safety settings.

**Response**:
```json
{
  "safety_enabled": true,
  "max_altitude_m": 100.0,
  "max_speed_ms": 20.0,
  "battery_critical_percent": 15.0,
  "collision_avoidance_enabled": true,
  "max_tilt_angle_deg": 45.0
}
```

---

#### GET /api/settings/ai-llm
Get AI/LLM settings.

**Response**:
```json
{
  "ollama_base_url": "http://localhost:11434",
  "model_name": "neural-chat",
  "max_tokens": 256
}
```

---

### Health

#### GET /api/health
Health check endpoint.

**Response**:
```json
{
  "status": "healthy",
  "timestamp": "2024-05-07T10:30:45.123Z",
  "websocket_clients": 2
}
```

---

## WEBSOCKET ENDPOINTS

### WS /ws/telemetry
Real-time telemetry stream.

**Message Type**: `telemetry`

**Example message**:
```json
{
  "type": "telemetry",
  "timestamp": "2024-05-07T10:30:45.123Z",
  "data": {
    "position": {"x": 0.5, "y": 0.3, "z": 1.5},
    "velocity": {"x": 0.0, "y": 0.0, "z": 0.0},
    "attitude": {"roll": 0.1, "pitch": -0.05, "yaw": 90.5},
    "battery": {"percent": 78.5, "voltage": 12.6},
    "armed": true,
    "flying": true,
    "flight_mode": "GUIDED",
    "sensor_health": {"imu": true, "compass": true, "gps": false},
    "slam": {"tracking": true, "confidence": 0.95},
    "signal_strength_percent": 98.0,
    "latency_ms": 45.2,
    "connected": true
  }
}
```

**Connection Example (JavaScript)**:
```javascript
const ws = new WebSocket('ws://127.0.0.1:8000/ws/telemetry');

ws.onmessage = (event) => {
  const message = JSON.parse(event.data);
  if (message.type === 'telemetry') {
    console.log('Telemetry:', message.data);
    // Update UI with telemetry
  }
};

ws.onerror = (error) => {
  console.error('WebSocket error:', error);
};
```

---

### WS /ws/events
System events (commands, alerts, status changes).

**Message Types**:

**Command Status**:
```json
{
  "type": "command_status",
  "timestamp": "2024-05-07T10:30:45.123Z",
  "data": {
    "command_id": "abc123",
    "status": "executing",
    "command_type": "circle",
    "user_input": "Make a circle",
    "ai_confidence": 0.92,
    "result_message": null,
    "duration_sec": 2.5,
    "created_at": "2024-05-07T10:30:40Z",
    "started_at": "2024-05-07T10:30:42Z",
    "completed_at": null
  }
}
```

**Alert**:
```json
{
  "type": "alert",
  "timestamp": "2024-05-07T10:30:45.123Z",
  "data": {
    "alert_type": "battery_warning",
    "severity": "warning",
    "title": "Battery Low",
    "description": "Battery level at 25%",
    "metadata": {
      "battery_percent": 25.0,
      "estimated_time_remaining": 420
    }
  }
}
```

**Connection Status**:
```json
{
  "type": "connection_status",
  "timestamp": "2024-05-07T10:30:45.123Z",
  "data": {
    "connected": false,
    "error": "Connection timeout"
  }
}
```

---

### WS /ws/control
Manual control input (joystick, velocity commands).

**Send velocity command**:
```json
{
  "type": "velocity",
  "vx": 1.0,
  "vy": 0.5,
  "vz": -0.2
}
```

**Send joystick input**:
```json
{
  "type": "joystick",
  "roll": 0.5,
  "pitch": 0.0,
  "yaw": 0.2,
  "throttle": 0.7
}
```

**Expected ACK response**:
```json
{
  "type": "ack",
  "status": "velocity_received"
}
```

---

## ERROR RESPONSES

### HTTP Error Codes

- `400 Bad Request` - Invalid input
- `401 Unauthorized` - Auth required (future)
- `404 Not Found` - Endpoint not found
- `500 Internal Server Error` - Server error

**Error Response Format**:
```json
{
  "detail": "Error description"
}
```

### Example Error

```json
{
  "detail": "Drone not connected"
}
```

---

## RATE LIMITING (Future)

```
Default: 100 requests per minute per IP
WebSocket: 1000 messages per minute per connection
```

---

## CORS CONFIGURATION

**Allowed Origins** (development):
- http://localhost:3000
- http://127.0.0.1:5500

**Methods**: GET, POST, PUT, DELETE, OPTIONS

**Headers**: Content-Type, Authorization

---

## Response Examples by Language

### JavaScript/Fetch
```javascript
// Send command
const response = await fetch('/api/commands', {
  method: 'POST',
  headers: {'Content-Type': 'application/json'},
  body: JSON.stringify({command_text: 'Takeoff'})
});
const data = await response.json();
console.log(data);
```

### Python/Requests
```python
import requests

# Send command
response = requests.post(
    'http://127.0.0.1:8000/api/commands',
    json={'command_text': 'Takeoff'}
)
print(response.json())
```

### cURL
```bash
# Get telemetry
curl http://127.0.0.1:8000/api/telemetry

# Send command
curl -X POST http://127.0.0.1:8000/api/commands \
  -H "Content-Type: application/json" \
  -d '{"command_text":"Takeoff"}'
```

---

## Testing Checklist

- [ ] Connection status returns correctly
- [ ] Telemetry updates at configured rate
- [ ] Commands are queued and executed
- [ ] Safety constraints block invalid commands
- [ ] WebSocket connects and receives updates
- [ ] Emergency stop executes immediately
- [ ] Command history shows all executed commands
- [ ] Alerts are generated for safety issues
- [ ] Error messages are descriptive

