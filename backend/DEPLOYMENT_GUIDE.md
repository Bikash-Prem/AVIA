# DRONE AI CONTROL BACKEND - DEPLOYMENT & TESTING GUIDE

## System Requirements

### Hardware
- **Flight Controller:** Pixhawk 4, Pixhawk Mini, or PX4-compatible
- **Computer:** Raspberry Pi 4B+ (4GB+ RAM) or x86 Linux/Windows/Mac
- **Network:** WiFi or Serial connection to flight controller
- **Optional:** Camera, LiDAR/depth sensor for perception

### Software Requirements
```bash
# Python 3.8+
python --version

# Package manager
pip install --upgrade pip

# System dependencies (Linux)
sudo apt-get update
sudo apt-get install -y python3-dev python3-pip python3-venv git

# Create virtual environment
python -m venv drone_env
source drone_env/bin/activate  # or on Windows: drone_env\Scripts\activate
```

---

## Installation Steps

### 1. Install Backend Dependencies
```bash
cd backend
pip install -r requirements.txt
```

### 2. Install Ollama (for LLM)
```bash
# macOS/Linux
curl https://ollama.ai/install.sh | sh

# Windows - Download from https://ollama.ai

# Start Ollama service
ollama serve

# In another terminal, download model
ollama pull neural-chat  # ~3.5GB

# Verify installation
curl http://localhost:11434/api/tags
```

### 3. Configure Connection
Edit `config/settings.py`:

```python
# For UDP connection (recommended)
connection_type = ConnectionType.UDP
udp_target_ip = "192.168.4.2"  # Flight controller IP
udp_target_port = 14550         # MAVLink UDP port

# For Serial connection
# connection_type = ConnectionType.SERIAL
# serial_port = "/dev/ttyUSB0"  # Linux/Mac
# serial_port = "COM3"           # Windows
# serial_baudrate = 921600
```

### 4. Initialize Database
```bash
# Create SQLite database
python -c "from database.session import init_db; init_db()"
```

### 5. Run Backend
```bash
# Development
python main.py

# Production (with gunicorn)
pip install gunicorn
gunicorn -w 4 -k uvicorn.workers.UvicornWorker main:app
```

---

## Testing Checklist

### ✓ Hardware Connection Test
```bash
# Test MAVLink connection
python -c "
import asyncio
from hardware.interface import hardware_manager

async def test():
    await hardware_manager.initialize()
    interface = await hardware_manager.get_interface()
    if interface:
        connected = await interface.connect()
        if connected:
            print('✓ Hardware connected!')
            telemetry = await interface.get_telemetry()
            print('Telemetry:', telemetry)
        else:
            print('✗ Hardware not found')

asyncio.run(test())
"
```

### ✓ Telemetry Test
```bash
# Check telemetry streaming
curl http://localhost:8000/api/telemetry
```

Response:
```json
{
  "connected": true,
  "timestamp": "2026-05-08T10:30:45.123456",
  "altitude_m": 1.5,
  "battery_percent": 85.0,
  "battery_voltage_v": 11.2,
  "armed": false,
  "flight_mode": "STABILIZE",
  "in_air": false,
  "sensor_health": {
    "imu": "ok",
    "battery": "ok",
    "barometer": "ok"
  }
}
```

### ✓ Safety Validation Test
```bash
# Test safety constraints
curl -X POST http://localhost:8000/api/validate-command \
  -H "Content-Type: application/json" \
  -d '{
    "type": "takeoff",
    "parameters": {"altitude_m": 2.0}
  }'
```

### ✓ Command Execution Test
```bash
# Queue takeoff command
curl -X POST http://localhost:8000/api/commands/takeoff \
  -H "Content-Type: application/json" \
  -d '{"altitude_m": 1.5}'

# Check command status
curl http://localhost:8000/api/commands/{command_id}
```

### ✓ LLM Integration Test
```bash
# Test natural language interpretation
curl -X POST http://localhost:8000/api/interpret \
  -H "Content-Type: application/json" \
  -d '{"input": "Take off to 2 meters"}'

# Response:
# {
#   "type": "takeoff",
#   "parameters": {"altitude_m": 2.0},
#   "confidence": 0.95
# }
```

### ✓ WebSocket Test
```bash
# Use websocat or wscat
npm install -g wscat

# Connect to telemetry stream
wscat -c ws://localhost:8000/ws/telemetry

# Connect to event stream
wscat -c ws://localhost:8000/ws/events

# Connect to navigation stream
wscat -c ws://localhost:8000/ws/navigation
```

---

## Common Issues & Troubleshooting

### Issue: "Cannot connect to drone"
```
Error: Failed to connect to {connection_string}
```
**Solution:**
1. Verify drone/flight controller is powered on
2. Check WiFi/serial connection
3. Confirm IP address and port (MAVLink UDP default: 14550)
4. Test with QGroundControl first to verify connection works

### Issue: "Ollama not responding"
```
Error: Ollama connection failed
```
**Solution:**
```bash
# Check if Ollama is running
curl http://localhost:11434/api/tags

# If not running, start it
ollama serve

# Download model if needed
ollama pull neural-chat
```

### Issue: "Safety violation" on all commands
```
Safety validation failed: Battery below minimum
```
**Solution:**
- Charge the drone battery
- Or adjust safety threshold in `config/settings.py`:
```python
battery_critical_percent = 5.0  # Default: 10%
battery_warning_percent = 10.0   # Default: 15%
```

### Issue: High latency or telemetry gaps
```
High latency: 500ms > 1000ms
```
**Solution:**
1. Check WiFi signal strength
2. Reduce telemetry update rate:
```python
telemetry_update_rate = 5  # Hz (default: 10)
```
3. Use serial connection instead of UDP

---

## Performance Tuning

### Optimize for Raspberry Pi
```python
# config/settings.py
telemetry_update_rate = 5           # Reduce from 10 Hz
telemetry_buffer_size = 50          # Reduce from 100
workers = 1                         # Single worker
max_pool_size = 5                   # Reduce DB connections
```

### Optimize for High Performance
```python
telemetry_update_rate = 20          # Up to 20 Hz
command_queue_size = 500            # Larger queue
max_pool_size = 50                  # More DB connections
```

---

## Production Deployment

### Using Systemd (Linux)
```bash
# Create service file
sudo nano /etc/systemd/system/drone-backend.service

[Unit]
Description=Drone AI Control Backend
After=network.target

[Service]
Type=simple
User=drone
WorkingDirectory=/home/drone/avinya/backend
ExecStart=/home/drone/drone_env/bin/python main.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target

# Enable and start
sudo systemctl enable drone-backend
sudo systemctl start drone-backend
sudo systemctl status drone-backend
```

### Using Docker
```dockerfile
FROM python:3.10-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

CMD ["python", "main.py"]
```

```bash
# Build and run
docker build -t drone-backend .
docker run -p 8000:8000 --network host drone-backend
```

### Using PM2 (Node.js process manager)
```bash
npm install -g pm2

# Create ecosystem.config.js
cat > ecosystem.config.js << 'EOF'
module.exports = {
  apps: [{
    name: "drone-backend",
    script: "main.py",
    interpreter: "python",
    instances: 1,
    env: {
      NODE_ENV: "production"
    }
  }]
};
EOF

# Start
pm2 start ecosystem.config.js
pm2 save
pm2 startup
```

---

## Monitoring & Logging

### Enable Debug Logging
```python
# config/settings.py
log_level = logging.DEBUG

# or environment variable
export LOG_LEVEL=DEBUG
```

### View Logs
```bash
# Real-time logs
tail -f drone_control.log

# Journalctl (systemd)
sudo journalctl -u drone-backend -f
```

### Health Endpoint
```bash
# Get system health
curl http://localhost:8000/api/health

# Expected response:
# {
#   "status": "healthy",
#   "hardware_connected": true,
#   "telemetry_active": true,
#   "safety_enabled": true,
#   "uptime_seconds": 3600
# }
```

---

## Verification Workflow

### Complete Test Sequence
```bash
# 1. Check backend is running
curl http://localhost:8000/api/health

# 2. Verify hardware connection
curl http://localhost:8000/api/status/connection

# 3. Check telemetry
curl http://localhost:8000/api/telemetry

# 4. Test command validation
curl -X POST http://localhost:8000/api/validate-command \
  -H "Content-Type: application/json" \
  -d '{"type": "takeoff", "parameters": {"altitude_m": 1.0}}'

# 5. Execute command
curl -X POST http://localhost:8000/api/commands/takeoff \
  -H "Content-Type: application/json" \
  -d '{"altitude_m": 1.0}'

# 6. Monitor with WebSocket
wscat -c ws://localhost:8000/ws/telemetry
```

---

## Safety Verification

**Before First Flight:**
- [ ] Battery fully charged
- [ ] Props installed correctly
- [ ] Motors spin smoothly
- [ ] IMU calibrated
- [ ] Compass calibrated
- [ ] Radio failsafe configured
- [ ] Geofence set to test area
- [ ] Emergency stop tested
- [ ] Safety validation working
- [ ] Failsafe altitude set
- [ ] Low battery threshold tested

---

## Quick Start Command

```bash
# Full startup sequence
cd backend
source ../drone_env/bin/activate
python main.py

# In another terminal
wscat -c ws://localhost:8000/ws/telemetry
```

---

## Support & Documentation

- MAVSDK Docs: https://mavsdk.io
- PX4 Docs: https://docs.px4.io
- FastAPI Docs: http://localhost:8000/docs
- Ollama: https://ollama.ai
