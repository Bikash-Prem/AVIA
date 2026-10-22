# BACKEND SETUP & DEPLOYMENT GUIDE

## Quick Start

### Prerequisites
- Python 3.9+
- pip or conda
- Ollama running locally (for LLM)
- Optional: MAVSDK/MAVProxy for drone simulation

### Installation (Local Development)

1. **Clone and navigate to backend directory**
```bash
cd Avinya/backend
```

2. **Create virtual environment**
```bash
python -m venv venv

# Activate (Windows)
venv\Scripts\activate

# Activate (Linux/Mac)
source venv/bin/activate
```

3. **Install dependencies**
```bash
pip install -r requirements.txt
```

4. **Configure environment**
```bash
cp .env.example .env
# Edit .env with your settings
```

5. **Start Ollama LLM service** (separate terminal)
```bash
ollama pull neural-chat
ollama serve
```

6. **Start backend**
```bash
python main.py
```

Backend will be available at `http://127.0.0.1:8000`

**API Documentation**: http://127.0.0.1:8000/docs

---

## Hardware Connection

### Option 1: UDP Connection (Recommended for Testing)

**Requirements**:
- MAVProxy or Ardupilot SITL simulator

**Start MAVProxy**:
```bash
mavproxy.py --master udp:127.0.0.1:14550 --out 127.0.0.1:14551
```

**Configuration (.env)**:
```env
CONNECTION_TYPE=udp
UDP_TARGET_IP=127.0.0.1
UDP_TARGET_PORT=14550
```

### Option 2: Serial Connection (Real Hardware)

**Pixhawk/PX4 Flight Controller**:

**Linux/Mac**:
```env
CONNECTION_TYPE=serial
SERIAL_PORT=/dev/ttyUSB0
SERIAL_BAUDRATE=921600
```

**Windows**:
```env
CONNECTION_TYPE=serial
SERIAL_PORT=COM3
SERIAL_BAUDRATE=921600
```

**Find serial port**:
```bash
# Linux/Mac
ls /dev/tty*

# Windows (PowerShell)
Get-PnpDevice -PresentOnly | Where-Object {$_.Class -eq "Ports"}
```

### Option 3: TCP Connection

```env
CONNECTION_TYPE=tcp
UDP_TARGET_IP=192.168.1.100  # Drone IP
UDP_TARGET_PORT=5760
```

---

## LLM Setup

### Ollama Installation

**Download**: https://ollama.ai

**Start Ollama service**:
```bash
# macOS/Linux (runs as daemon)
ollama serve

# Windows (runs in background)
ollama serve
```

**Pull neural-chat model**:
```bash
ollama pull neural-chat
```

**Test**:
```bash
curl http://localhost:11434/api/generate -d '{"model":"neural-chat","prompt":"Takeoff"}'
```

### Alternative Models

- `neural-chat` (3.8B) - Recommended, balanced
- `mistral` (7B) - More capable, requires more resources
- `openhermes` (7B) - Good for command parsing
- `tinyllama` (1.1B) - Minimal resources, less accurate

**Switch model** in `.env`:
```env
OLLAMA_MODEL=mistral
```

---

## Database Setup

### SQLite (Default - Development)

No setup needed. Database created automatically:
```
backend/drone_control.db
```

### PostgreSQL (Production)

1. **Install PostgreSQL**
```bash
# macOS
brew install postgresql

# Linux
sudo apt-get install postgresql

# Windows
# Download from postgresql.org
```

2. **Create database**
```bash
psql postgres
CREATE DATABASE drone_control;
\q
```

3. **Update .env**
```env
DATABASE_URL=postgresql://user:password@localhost/drone_control
```

---

## Testing

### Health Check
```bash
curl http://127.0.0.1:8000/api/health
```

**Expected response**:
```json
{
  "status": "healthy",
  "timestamp": "2024-05-07T10:30:45.123Z",
  "websocket_clients": 0
}
```

### Test Command
```bash
curl -X POST http://127.0.0.1:8000/api/commands \
  -H "Content-Type: application/json" \
  -d '{"command_text":"Takeoff to 2 meters"}'
```

### Test WebSocket
```bash
# Install wscat
npm install -g wscat

# Connect to telemetry stream
wscat -c ws://127.0.0.1:8000/ws/telemetry
```

---

## Troubleshooting

### Error: "Drone not connected"

**Cause**: Hardware not available

**Solutions**:
1. Check MAVProxy is running (UDP)
2. Check serial port is correct (Serial)
3. Check USB cable connection (Serial)
4. Verify baud rate matches FC settings

### Error: "LLM unavailable"

**Cause**: Ollama service not running

**Solution**:
```bash
# Start Ollama
ollama serve

# Or test connection
curl http://localhost:11434/api/tags
```

### Error: "Import error for MAVSDK"

**Solution**:
```bash
pip install --upgrade mavsdk
```

### Telemetry shows zeros/disconnected

**Cause**: Hardware really is disconnected

**This is correct behavior** - no fake data generated

**Verify**:
- Hardware connected
- Connection string correct in .env
- Flight controller powered on
- Firmware flashed

### Database errors

**Solution**:
```bash
# Reset database (loses all data)
rm drone_control.db

# Restart backend - will recreate schema
python main.py
```

---

## Performance Tuning

### Increase Telemetry Rate
```env
TELEMETRY_UPDATE_RATE=20  # 20 Hz instead of 10
```

### Increase Buffer Size
```env
TELEMETRY_BUFFER_SIZE=200  # Keep 200 samples instead of 100
```

### Adjust Database
```env
DATABASE_ECHO=false  # Disable SQL query logging
MAX_POOL_SIZE=20    # Connection pool size
```

### Command Timeout
```env
COMMAND_TIMEOUT_SEC=60  # Increase for slower operations
```

---

## Logging

### Log Levels

Set in `.env`:
```env
LOG_LEVEL=DEBUG    # Most verbose
LOG_LEVEL=INFO     # Normal
LOG_LEVEL=WARNING  # Only warnings
LOG_LEVEL=ERROR    # Only errors
```

### Log Files

Location: `logs/drone_control.log`

**Automatically rotates** when file reaches 10MB (keeps 5 backups)

### Disable Telemetry Logging (verbose)

```env
LOG_TELEMETRY=false
LOG_COMMANDS=false
```

---

## Production Deployment

### Using Gunicorn + Uvicorn

1. **Install Gunicorn**
```bash
pip install gunicorn
```

2. **Run with multiple workers**
```bash
gunicorn -w 4 -k uvicorn.workers.UvicornWorker \
  --bind 0.0.0.0:8000 \
  --timeout 120 \
  main:app
```

### Using Docker

1. **Create Dockerfile** (if not present)
```dockerfile
FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
```

2. **Build image**
```bash
docker build -t drone-control-backend .
```

3. **Run container**
```bash
docker run -p 8000:8000 \
  -e DATABASE_URL=sqlite:///./drone_control.db \
  -e OLLAMA_BASE_URL=http://host.docker.internal:11434 \
  drone-control-backend
```

### Using systemd (Linux)

Create `/etc/systemd/system/drone-control.service`:
```ini
[Unit]
Description=Drone Control Backend
After=network.target

[Service]
Type=simple
User=drone
WorkingDirectory=/home/drone/Avinya/backend
ExecStart=/home/drone/Avinya/backend/venv/bin/python main.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

Enable and start:
```bash
sudo systemctl enable drone-control
sudo systemctl start drone-control
sudo journalctl -u drone-control -f
```

---

## Security Configuration

### For Production/Public Deployment

1. **Enable Authentication** (add to main.py)
```python
from fastapi.security import HTTPBearer
security = HTTPBearer()

@app.get("/api/protected")
async def protected_route(credentials: HTTPAuthCredentials = Depends(security)):
    # Validate token
    pass
```

2. **Enable HTTPS**
```bash
# Use nginx as reverse proxy
# Configure SSL certificates
# Forward to localhost:8000
```

3. **Environment Secrets**
```bash
# Use .env for secrets, never commit to git
echo ".env" >> .gitignore
```

4. **CORS Settings**
```env
CORS_ORIGINS=["https://your-domain.com"]
```

---

## Monitoring

### API Status Dashboard
```
GET /api/health
```

### Real-time Monitoring
```bash
# Stream logs
tail -f logs/drone_control.log

# Monitor processes
ps aux | grep python

# Check port
lsof -i :8000
```

### Prometheus Metrics (Future)
```
GET /metrics
```

---

## Backup & Recovery

### Backup Database
```bash
# SQLite
cp drone_control.db drone_control.db.backup

# PostgreSQL
pg_dump drone_control > backup.sql
```

### Restore Database
```bash
# SQLite
cp drone_control.db.backup drone_control.db

# PostgreSQL
psql drone_control < backup.sql
```

---

## Configuration Reference

See `.env.example` and `config/settings.py` for all available options.

**Key settings**:
- `ENVIRONMENT` - development/production
- `CONNECTION_TYPE` - serial/udp/tcp
- `MAX_ALTITUDE_M` - Safety limit (default 100)
- `MAX_SPEED_MS` - Safety limit (default 20)
- `BATTERY_CRITICAL_PERCENT` - Failsafe trigger (default 15)
- `OLLAMA_MODEL` - LLM model to use
- `TELEMETRY_UPDATE_RATE` - Hz (default 10)
- `LOG_LEVEL` - DEBUG/INFO/WARNING/ERROR

---

## API Documentation

Full interactive API docs available after startup:

- **Swagger UI**: http://127.0.0.1:8000/docs
- **ReDoc**: http://127.0.0.1:8000/redoc

---

## Support & Troubleshooting

### Check Backend Logs
```bash
tail -f logs/drone_control.log
```

### Test Individual Components

**Test hardware connection**:
```python
# In Python REPL
import asyncio
from hardware.interface import hardware_manager

async def test():
    connected = await hardware_manager.connect()
    print(f"Connected: {connected}")

asyncio.run(test())
```

**Test LLM**:
```python
from llm.interpreter import llm_interpreter

result = llm_interpreter.interpret_command("Takeoff to 2 meters")
print(result)
```

### Debug Mode

Enable more logging:
```env
LOG_LEVEL=DEBUG
DATABASE_ECHO=true
```

Then tail logs while operating:
```bash
tail -f logs/drone_control.log | grep -i error
```

