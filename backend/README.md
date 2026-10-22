# Avinya - AI-Powered Autonomous GPS-Denied Drone Control System

## Backend Overview

This is a production-grade backend system for autonomous drone control combining:
- **Natural Language AI** (Ollama) for human-to-drone command interpretation
- **Real-time telemetry** streaming via WebSocket
- **Multi-layer safety system** with failsafes and constraints
- **GPS-denied navigation** using local SLAM
- **Hardware abstraction** supporting MAVLink/MAVSDK
- **Asynchronous architecture** for high performance

## ⚡ Quick Start

### 1. Install Dependencies
```bash
cd backend
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Start Ollama LLM (separate terminal)
```bash
ollama pull neural-chat
ollama serve
```

### 3. Start Backend
```bash
python main.py
```

Backend runs at: **http://127.0.0.1:8000**

API docs: **http://127.0.0.1:8000/docs**

## 📋 Project Structure

```
backend/
├── api/                      # REST API routes
│   ├── routes/
│   │   ├── commands.py       # Command execution endpoints
│   │   └── __init__.py
│   ├── schemas.py            # Pydantic request/response models
│   └── __init__.py
│
├── config/                   # Configuration management
│   ├── settings.py           # Environment-based settings
│   └── __init__.py
│
├── database/                 # Data persistence
│   ├── models.py             # SQLAlchemy ORM models
│   ├── session.py            # Database connection & session mgmt
│   └── __init__.py
│
├── hardware/                 # Drone hardware integration
│   ├── interface.py          # MAVLink/MAVSDK abstraction
│   └── __init__.py
│
├── llm/                      # Natural language processing
│   ├── interpreter.py        # Ollama LLM integration
│   └── __init__.py
│
├── safety/                   # Safety & constraint system
│   ├── system.py             # Failsafes & validation
│   └── __init__.py
│
├── services/                 # Business logic services
│   ├── command_executor.py   # Command pipeline
│   └── __init__.py
│
├── telemetry/                # Real-time telemetry
│   ├── service.py            # Telemetry collection & streaming
│   └── __init__.py
│
├── websocket/                # Real-time communication
│   ├── manager.py            # WebSocket management
│   ├── handlers.py           # WebSocket endpoints
│   └── __init__.py
│
├── navigation/               # GPS-denied positioning
│   ├── manager.py            # Local navigation & path planning
│   └── __init__.py
│
├── utils/                    # Utilities
│   ├── logging.py            # Logging configuration
│   └── __init__.py
│
├── tests/                    # Test suite
│   └── __init__.py
│
├── main.py                   # FastAPI application entry point
├── requirements.txt          # Python dependencies
├── .env.example              # Configuration template
│
├── ARCHITECTURE.md           # System design documentation
├── SETUP.md                  # Installation & deployment guide
├── API.md                    # API specification & examples
└── README.md                 # This file
```

## 🏗️ Core Architecture

### Command Execution Pipeline
```
User Input (Natural Language)
    ↓
LLM Interpretation (Ollama)
    ↓
Safety Validation (Constraints)
    ↓
Hardware Check (Connected?)
    ↓
Action Execution (MAVLink Commands)
    ↓
Status Reporting (WebSocket)
    ↓
Logging & History (Database)
```

### Real Hardware Only Policy
- **NO fake telemetry** - only streams real sensor data when connected
- **NO simulated battery** - returns 0 if hardware disconnected
- **NO GPS faking** - GPS-denied, uses SLAM instead
- **NO motor simulation** - only commands real hardware

### Multi-Layer Safety
1. **Pre-execution** - Validate against constraints
2. **Runtime** - Monitor telemetry for violations
3. **Failsafe** - Automatic recovery on signal loss
4. **Manual override** - Pilot always in control
5. **Emergency stop** - Immediate disarm without delay

## 🚀 Key Features

### 1. Natural Language Commands
```
User: "Make a circle of radius 2 meters at 1.5 meters altitude"
↓
LLM interprets → {type: "circle", radius: 2, height: 1.5}
↓
Safety checks → constraints OK
↓
Executed → drone flies circle
```

### 2. Real-Time Telemetry Streaming
- Position, velocity, attitude
- Battery, IMU, compass, optical flow
- SLAM tracking status
- Signal strength & latency
- 10 Hz update rate (configurable)

### 3. Safety System
**Constraints**:
- Max altitude: 100m
- Max speed: 20 m/s
- Battery critical: 15%
- Tilt angle: 45°
- SLAM tracking required

**Failsafes**:
- Battery critical → Land
- Signal loss → Return to launch
- IMU unstable → Level aircraft
- Sensor failure → Alert & hover

### 4. GPS-Denied Navigation
- Local coordinate system (x, y, z)
- SLAM-based localization
- Obstacle mapping
- Waypoint path planning
- Area scanning (lawn-mower pattern)

### 5. WebSocket Real-Time Communication
- Telemetry streaming
- Command status updates
- System alerts & warnings
- Manual control input
- SLAM map updates

## 📡 API Endpoints

### REST API
```
GET    /api/telemetry              - Current telemetry
GET    /api/status                 - System status
POST   /api/commands               - Send AI command
POST   /api/quick-action           - Quick actions
GET    /api/command-history        - Command history
GET    /api/connection             - Connection status
POST   /api/connect                - Connect to drone
POST   /api/disconnect             - Disconnect
GET    /api/safety/status          - Safety status
POST   /api/emergency-stop         - Emergency disarm
GET    /api/health                 - Health check
```

### WebSocket Endpoints
```
WS     /ws/telemetry               - Telemetry stream
WS     /ws/events                  - System events
WS     /ws/control                 - Manual control
```

## 🔧 Configuration

### Environment Variables (.env)
```env
# Server
ENVIRONMENT=development
HOST=127.0.0.1
PORT=8000

# Hardware
CONNECTION_TYPE=udp
UDP_TARGET_IP=127.0.0.1
UDP_TARGET_PORT=14550

# LLM
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=neural-chat

# Safety
MAX_ALTITUDE_M=100.0
MAX_SPEED_MS=20.0
BATTERY_CRITICAL_PERCENT=15.0

# Database
DATABASE_URL=sqlite:///./drone_control.db

# Logging
LOG_LEVEL=INFO
```

See `.env.example` for all options.

## 🔌 Hardware Connection

### Option 1: UDP (Testing/Simulation)
```bash
# Terminal 1: Start backend
python main.py

# Terminal 2: Run MAVProxy simulator
mavproxy.py --master udp:127.0.0.1:14550 --out 127.0.0.1:14551
```

### Option 2: Serial (Real Drone)
```env
CONNECTION_TYPE=serial
SERIAL_PORT=/dev/ttyUSB0  # Linux/Mac
SERIAL_BAUDRATE=921600
```

### Option 3: TCP
```env
CONNECTION_TYPE=tcp
UDP_TARGET_IP=192.168.1.100  # Drone IP
UDP_TARGET_PORT=5760
```

## 🤖 LLM Setup (Ollama)

### Installation
```bash
# macOS/Linux
brew install ollama
ollama serve

# Windows
# Download from ollama.ai
```

### Pull Model
```bash
ollama pull neural-chat  # Recommended - 3.8B
# or
ollama pull mistral       # More capable - 7B
```

### Test
```bash
curl http://localhost:11434/api/tags
```

## 📊 Database

### SQLite (Development)
- Automatic setup
- No configuration needed
- File: `drone_control.db`

### PostgreSQL (Production)
```env
DATABASE_URL=postgresql://user:password@localhost/drone_control
```

**Tables**:
- `flight_sessions` - Flight records
- `commands` - Command history
- `telemetry_logs` - Sensor data
- `system_alerts` - Warnings & errors
- `safety_parameters` - Constraint values
- `drone_config` - Drone settings

## 🧪 Testing

### Health Check
```bash
curl http://127.0.0.1:8000/api/health
```

### Test Command
```bash
curl -X POST http://127.0.0.1:8000/api/commands \
  -H "Content-Type: application/json" \
  -d '{"command_text":"Takeoff to 2 meters"}'
```

### Interactive API Docs
```
http://127.0.0.1:8000/docs
```

## 📈 Performance

- **Telemetry rate**: 10 Hz (configurable)
- **Command latency**: 100-500 ms
- **WebSocket connections**: 10+ concurrent
- **Memory usage**: ~100-200 MB
- **Database growth**: ~1 KB per second of logging

## 🔒 Security

### Current (Local Development)
- No authentication
- CORS: localhost only
- HTTP/WS (unencrypted)

### Production
- Add JWT authentication
- Enable HTTPS/WSS
- Rate limiting
- Environment secrets
- SQL injection prevention (built-in)

## 📚 Documentation

- **[ARCHITECTURE.md](ARCHITECTURE.md)** - System design & module breakdown
- **[SETUP.md](SETUP.md)** - Installation & deployment guide
- **[API.md](API.md)** - API specification with examples

## 🛠️ Troubleshooting

### Drone Not Connecting
```
✓ Check MAVProxy is running (UDP)
✓ Check USB cable (Serial)
✓ Check serial port number
✓ Check baud rate (usually 921600)
```

### LLM Not Available
```bash
✓ Start Ollama: ollama serve
✓ Check: curl http://localhost:11434/api/tags
```

### Telemetry Showing Zeros
```
✓ Hardware really is disconnected (correct behavior!)
✓ Check hardware connection
✓ Verify flight controller is powered
```

### Database Errors
```bash
# Reset database (loses data)
rm drone_control.db
python main.py  # Recreates schema
```

## 🚀 Deployment

### Local Development
```bash
python main.py
```

### Production with Gunicorn
```bash
gunicorn -w 4 -k uvicorn.workers.UvicornWorker \
  --bind 0.0.0.0:8000 main:app
```

### Docker
```bash
docker build -t drone-control .
docker run -p 8000:8000 drone-control
```

### systemd (Linux)
```bash
sudo systemctl enable drone-control
sudo systemctl start drone-control
```

## 🔄 Integration Flow

```
Frontend ←→ REST API ←→ Backend Services ←→ Drone Hardware
           ←→ WebSocket ←→
```

**Frontend receives**:
- Real-time telemetry (10 Hz)
- Command status updates
- System alerts & warnings
- Connection status changes

**Frontend sends**:
- AI commands (text)
- Quick actions
- Manual control input
- Settings changes

## 🎯 Supported Flight Actions

- `takeoff` - Ascend to altitude
- `land` - Descend to ground
- `hover` - Stop in place
- `move` - Translate to position
- `rotate` - Change heading
- `circle` - Fly circular path
- `scan_area` - Area survey pattern
- `rtl` - Return to origin
- `emergency_stop` - Immediate disarm

## 📝 Logging

- Console output: Immediate feedback
- File logging: `logs/drone_control.log`
- Rotation: 10 MB files, 5 backups
- Level: DEBUG, INFO, WARNING, ERROR

```bash
# Tail logs in real-time
tail -f logs/drone_control.log
```

## 🔗 Integration with Frontend

Frontend is in parent directory (`../`). Backend serves as API server.

**Connection**:
```javascript
// Frontend JS
const response = await fetch('http://127.0.0.1:8000/api/telemetry');
const telemetry = await response.json();

// WebSocket
const ws = new WebSocket('ws://127.0.0.1:8000/ws/telemetry');
ws.onmessage = (event) => { console.log(JSON.parse(event.data)); };
```

## 📦 Dependencies

- **FastAPI** - Web framework
- **MAVSDK** - Drone communication
- **Ollama** - Local LLM
- **SQLAlchemy** - Database ORM
- **Pydantic** - Data validation
- **Uvicorn** - ASGI server

See `requirements.txt` for complete list.

## 🤝 Contributing

1. Follow PEP 8 style guide
2. Add docstrings to functions
3. Write tests for new features
4. Update documentation
5. Test with real hardware if possible

## 📄 License

See LICENSE file.

## 📞 Support

- Check logs: `tail -f logs/drone_control.log`
- Read docs: ARCHITECTURE.md, SETUP.md, API.md
- Test endpoints: http://127.0.0.1:8000/docs
- Debug code: Enable `LOG_LEVEL=DEBUG` in .env

---

## Quick Reference

| Task | Command |
|------|---------|
| Install deps | `pip install -r requirements.txt` |
| Start backend | `python main.py` |
| Start Ollama | `ollama serve` |
| API docs | `http://127.0.0.1:8000/docs` |
| Health check | `curl http://127.0.0.1:8000/api/health` |
| View logs | `tail -f logs/drone_control.log` |
| Database reset | `rm drone_control.db && python main.py` |
| Test command | `curl -X POST http://127.0.0.1:8000/api/commands ...` |

---

**Built with ❤️ for autonomous drone control**
