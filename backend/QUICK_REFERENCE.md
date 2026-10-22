# QUICK REFERENCE - DRONE BACKEND API

## Import Singletons
```python
from hardware.interface import hardware_manager
from telemetry.service import telemetry_service
from services.command_executor import command_executor
from safety.system import safety_system
from llm.interpreter import llm_interpreter
from navigation.manager import navigation_manager
from websocket.handlers import ws_manager
```

## Common Operations

### Initialize Services
```python
import asyncio
from hardware.interface import hardware_manager
from telemetry.service import telemetry_service

async def startup():
    # Initialize hardware
    await hardware_manager.initialize()
    interface = await hardware_manager.get_interface()
    connected = await interface.connect()
    
    # Start telemetry
    await telemetry_service.start()

asyncio.run(startup())
```

### Get Latest Telemetry
```python
async def get_state():
    frame = await telemetry_service.get_latest()
    print(f"Altitude: {frame.altitude_m}m")
    print(f"Battery: {frame.battery_percent}%")
    print(f"Connected: {frame.connected}")
```

### Execute Command
```python
from services.command_executor import CommandType

async def takeoff():
    cmd_id = await command_executor.execute_command(
        CommandType.TAKEOFF,
        {"altitude_m": 1.5}
    )
    return cmd_id
```

### Validate Before Execute
```python
async def validate_and_execute(cmd_type, params):
    # Validate command
    valid, violations, rec = await safety_system.validate_command(
        {"type": cmd_type, "parameters": params},
        {}  # current state
    )
    
    if not valid:
        print(f"Safety violation: {violations}")
        return None
    
    # Execute if valid
    return await command_executor.execute_command(cmd_type, params)
```

### Subscribe to Telemetry
```python
async def monitor_telemetry():
    async def on_telemetry(frame):
        if frame.altitude_m > 10:
            print("High altitude detected!")
    
    await telemetry_service.subscribe(on_telemetry)
```

### Handle Failsafes
```python
async def setup_failsafe_handling():
    async def on_failsafe(event):
        print(f"Failsafe: {event.type.value} - {event.message}")
        # Execute response
        if event.type.name == "LOW_BATTERY":
            await command_executor.execute_command(
                CommandType.LAND,
                {}
            )
    
    await safety_system.register_failsafe_callback(on_failsafe)
```

### Emergency Stop
```python
async def emergency_stop():
    await hardware_manager.emergency_stop()
```

### Interpret Natural Language
```python
async def chat(user_input):
    action, confidence, explanation = await llm_interpreter.interpret_command(
        user_input
    )
    print(f"Action: {action}")
    print(f"Confidence: {confidence}")
    return action
```

### Get Navigation Data
```python
async def get_position():
    nav_data = navigation_manager.get_navigation_data()
    print(f"Position: ({nav_data['current_position']['x']}, {nav_data['current_position']['y']}, {nav_data['current_position']['z']})")
    print(f"Distance to home: {nav_data['distance_to_origin_m']:.1f}m")
```

### Return to Home
```python
async def return_home():
    rth_cmd = navigation_manager.get_return_to_home_command()
    await command_executor.execute_command(
        CommandType.MOVE,
        rth_cmd
    )
```

---

## Command Types
```python
from services.command_executor import CommandType

# Available commands
CommandType.ARM              # Arm for flight
CommandType.DISARM          # Disarm motors
CommandType.TAKEOFF         # parameters: {"altitude_m": 1.5}
CommandType.LAND            # Land at current position
CommandType.HOVER           # Hover in place
CommandType.MOVE            # parameters: {"x": 10, "y": 5, "z": 2}
CommandType.SET_VELOCITY    # parameters: {"vx": 1, "vy": 0, "vz": -1}
CommandType.ROTATE          # parameters: {"heading_deg": 90}
CommandType.FOLLOW_PATH     # parameters: {"path_type": "circle", "radius_m": 5}
CommandType.SCAN_AREA       # parameters: {"corners": [[0,0], [10,0], [10,10], [0,10]]}
CommandType.EMERGENCY_STOP  # Immediate disarm
CommandType.RTH             # Return to home
```

---

## Safety Constraints
```python
from safety.constraints import safety_constraints

# Validate specific constraints
valid, msg = await safety_constraints.validate_altitude(2.5)
valid, msg = await safety_constraints.validate_speed(10.0, 0.5, -1.0)
valid, msg = await safety_constraints.validate_battery(75.0)
valid, msg = await safety_constraints.validate_geofence(5.0, 3.0)

# Full validation
violations = await safety_constraints.validate_command(
    {"type": "takeoff", "parameters": {"altitude_m": 2.0}},
    {"battery_percent": 85.0, "altitude_m": 0.1}
)
```

---

## Configuration
```python
from config.settings import settings

# Access settings
print(settings.max_altitude_m)           # 100.0
print(settings.max_speed_ms)             # 20.0
print(settings.battery_critical_percent) # 10.0
print(settings.telemetry_update_rate)    # 10 Hz
print(settings.drone_type)               # pixhawk_px4
print(settings.connection_type)          # "udp"
```

---

## Error Handling

### Try Catch Pattern
```python
try:
    await interface.connect()
except Exception as e:
    print(f"Connection failed: {e}")
```

### Command Status Check
```python
async def check_command(cmd_id):
    history = await command_executor.get_history(1)
    for cmd in history:
        if cmd.command_id == cmd_id:
            if cmd.status == "completed":
                return "success"
            elif cmd.status == "failed":
                return f"error: {cmd.error}"
            else:
                return f"status: {cmd.status}"
```

### Connection Verification
```python
async def ensure_connected():
    interface = await hardware_manager.get_interface()
    if not interface or not await interface.is_connected():
        raise Exception("Hardware not connected")
```

---

## Debugging

### Check System Health
```bash
curl http://localhost:8000/api/health
```

### Monitor Telemetry
```bash
watch -n 0.1 'curl -s http://localhost:8000/api/telemetry | jq'
```

### WebSocket Debug
```bash
# Install websocat
cargo install websocat

# Connect to telemetry stream
websocat ws://localhost:8000/ws/telemetry

# Send ping
echo '{"type": "ping"}' | websocat ws://localhost:8000/ws/telemetry
```

### Check Logs
```bash
tail -f backend/drone_control.log
```

### Hardware Debug
```python
import asyncio
from hardware.interface import hardware_manager

async def debug():
    await hardware_manager.initialize()
    interface = await hardware_manager.get_interface()
    
    if await interface.is_connected():
        telemetry = await interface.get_telemetry()
        print("Telemetry:", telemetry)
    else:
        print("Not connected")

asyncio.run(debug())
```

---

## Performance Tips

### Reduce Telemetry Load
```python
# Decrease update rate
settings.telemetry_update_rate = 5  # Hz
settings.telemetry_buffer_size = 50  # Frames

# Reduce subscribers
# Only subscribe where needed
```

### Optimize LLM
```python
# Use faster model
settings.ollama_model = "neural-chat"
settings.ollama_timeout = 10  # seconds

# Cache interpretations
# Keep history limited
```

### Database Optimization
```python
# Use connection pool
settings.db_pool_size = 10
settings.db_pool_pre_ping = True

# Index frequent queries
# Implement table partitioning for large datasets
```

---

## Testing Examples

### Test Hardware Connection
```bash
python -c "
import asyncio
from hardware.interface import hardware_manager

async def test():
    await hardware_manager.initialize()
    interface = await hardware_manager.get_interface()
    if await interface.connect():
        print('✓ Connected')
    else:
        print('✗ Not connected')

asyncio.run(test())
"
```

### Test Telemetry
```bash
python -c "
import asyncio
from telemetry.service import telemetry_service

async def test():
    await telemetry_service.start()
    await asyncio.sleep(1)
    frame = await telemetry_service.get_latest()
    print(f'Altitude: {frame.altitude_m}m')
    print(f'Battery: {frame.battery_percent}%')
    await telemetry_service.stop()

asyncio.run(test())
"
```

### Test Command Queue
```bash
python -c "
import asyncio
from services.command_executor import command_executor, CommandType

async def test():
    await command_executor.start()
    
    cmd_id = await command_executor.execute_command(
        CommandType.TAKEOFF,
        {'altitude_m': 1.5}
    )
    
    print(f'Command queued: {cmd_id}')
    await asyncio.sleep(5)
    await command_executor.stop()

asyncio.run(test())
"
```

---

## Common Patterns

### Async Context Manager
```python
from contextlib import asynccontextmanager

@asynccontextmanager
async def drone_session():
    await telemetry_service.start()
    try:
        yield
    finally:
        await telemetry_service.stop()

# Usage
async with drone_session():
    frame = await telemetry_service.get_latest()
    print(frame)
```

### Command Callback
```python
async def execute_with_callback(cmd_type, params):
    async def on_status(cmd):
        if cmd.status == "completed":
            print("Command done!")
        elif cmd.status == "failed":
            print(f"Command failed: {cmd.error}")
    
    await command_executor.register_status_callback(on_status)
    return await command_executor.execute_command(cmd_type, params)
```

### Failsafe Handler
```python
async def setup_safety():
    async def on_failsafe(event):
        print(f"Failsafe triggered: {event.type.value}")
        
        if event.type.name == "LOW_BATTERY":
            await command_executor.execute_command(
                CommandType.LAND,
                {}
            )
    
    await safety_system.register_failsafe_callback(on_failsafe)
```

---

## REST API Quick Reference

```bash
# Health check
curl http://localhost:8000/api/health

# Get telemetry
curl http://localhost:8000/api/telemetry

# Validate command
curl -X POST http://localhost:8000/api/commands/validate \
  -H "Content-Type: application/json" \
  -d '{"type": "takeoff", "parameters": {"altitude_m": 1.5}}'

# Execute command
curl -X POST http://localhost:8000/api/commands/takeoff \
  -H "Content-Type: application/json" \
  -d '{"altitude_m": 1.5}'

# Check command status
curl http://localhost:8000/api/commands/{command_id}

# Get command history
curl http://localhost:8000/api/commands/history?limit=10

# Get navigation map
curl http://localhost:8000/api/navigation/map

# Interpret NL
curl -X POST http://localhost:8000/api/interpret \
  -H "Content-Type: application/json" \
  -d '{"input": "Take off to 2 meters"}'

# Emergency stop
curl -X POST http://localhost:8000/api/commands/emergency-stop
```

---

## Documentation Links
- Full API: [API_SPECIFICATION.md](API_SPECIFICATION.md)
- Architecture: [COMPLETE_ARCHITECTURE.md](COMPLETE_ARCHITECTURE.md)
- Setup: [DEPLOYMENT_GUIDE.md](DEPLOYMENT_GUIDE.md)
- Implementation: [IMPLEMENTATION_GUIDE.md](IMPLEMENTATION_GUIDE.md)
