"""
Pydantic schemas for API requests and responses
"""

from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from datetime import datetime
from enum import Enum


# ====================== TELEMETRY SCHEMAS ======================

class TelemetryData(BaseModel):
    """Real-time telemetry data"""
    timestamp: datetime
    connected: bool = False
    
    # Position (local GPS-denied coordinates)
    position: Dict[str, float] = Field(
        default_factory=lambda: {"x": 0.0, "y": 0.0, "z": 0.0},
        description="Position in meters (x, y, z/altitude)"
    )
    
    # Velocity
    velocity: Dict[str, float] = Field(
        default_factory=lambda: {"x": 0.0, "y": 0.0, "z": 0.0},
        description="Velocity in m/s"
    )
    
    # Attitude
    attitude: Dict[str, float] = Field(
        default_factory=lambda: {"roll": 0.0, "pitch": 0.0, "yaw": 0.0},
        description="Attitude in degrees"
    )
    
    # Battery
    battery: Dict[str, float] = Field(
        default_factory=lambda: {"percent": 100.0, "voltage": 12.6, "current": 0.0},
        description="Battery state"
    )
    
    # Flight state
    armed: bool = False
    flying: bool = False
    flight_mode: str = "STABILIZE"
    
    # Sensor health
    sensor_health: Dict[str, bool] = Field(
        default_factory=lambda: {
            "imu": True,
            "compass": True,
            "gps": True,
            "optical_flow": True,
            "lidar": True
        },
        description="Sensor health status"
    )
    
    # SLAM
    slam: Dict[str, Any] = Field(
        default_factory=lambda: {
            "tracking": False,
            "confidence": 0.0,
            "map_points": 0
        },
        description="SLAM tracking status"
    )
    
    # Communication
    signal_strength_percent: float = 100.0
    latency_ms: float = 0.0


class ConnectionStatus(BaseModel):
    """Connection status"""
    connected: bool
    drone_type: str
    connection_type: str
    flight_controller_type: Optional[str] = None
    fw_version: Optional[str] = None
    last_heartbeat: Optional[datetime] = None
    error_message: Optional[str] = None


# ====================== COMMAND SCHEMAS ======================

class CommandRequest(BaseModel):
    """User command request"""
    command_text: str = Field(..., description="Natural language command")
    priority: int = Field(default=0, description="Command priority (0=normal, >0=high)")


class CommandResponse(BaseModel):
    """Command response"""
    command_id: str
    status: str
    message: str
    ai_interpretation: Optional[Dict[str, Any]] = None
    estimated_duration_sec: Optional[float] = None


class QuickActionRequest(BaseModel):
    """Quick action request"""
    action: str = Field(..., description="Takeoff, Land, Hover, RTL, Emergency Stop, etc.")


# ====================== NAVIGATION SCHEMAS ======================

class Position3D(BaseModel):
    """3D position"""
    x: float
    y: float
    z: float
    

class Waypoint(BaseModel):
    """Navigation waypoint"""
    id: int
    position: Position3D
    wait_time_sec: Optional[float] = None
    action: Optional[str] = None


class NavigationPath(BaseModel):
    """Flight path"""
    path_id: str
    waypoints: List[Waypoint]
    type: str = Field(default="waypoint", description="waypoint, line, circle, etc.")


class MapData(BaseModel):
    """Local map data for visualization"""
    timestamp: datetime
    drone_position: Position3D
    drone_heading: float
    
    # SLAM occupancy grid
    occupancy_grid: Optional[Dict[str, Any]] = None
    
    # Explored area
    explored_area: Optional[List[List[float]]] = None
    
    # Obstacles
    obstacles: Optional[List[Position3D]] = None
    
    # Waypoints
    waypoints: Optional[List[Waypoint]] = None


# ====================== ALERT SCHEMAS ======================

class SystemAlert(BaseModel):
    """System alert"""
    alert_id: str
    timestamp: datetime
    severity: str  # info, warning, critical, emergency
    alert_type: str
    title: str
    description: str
    metadata: Optional[Dict[str, Any]] = None


# ====================== SAFETY SCHEMAS ======================

class SafetyStatus(BaseModel):
    """Safety system status"""
    safety_enabled: bool
    current_threats: List[str] = []
    geofence_active: bool
    battery_safe: bool
    signal_strength_ok: bool
    imu_healthy: bool
    slam_tracking_ok: bool
    collision_avoidance_active: bool
    failsafe_status: str  # idle, armed, triggered


# ====================== SETTINGS SCHEMAS ======================

class DroneSettings(BaseModel):
    """Drone settings"""
    max_altitude_m: float
    max_speed_ms: float
    battery_warning_percent: float
    battery_critical_percent: float


class SafetySettings(BaseModel):
    """Safety settings"""
    safety_enabled: bool
    max_altitude_m: float
    max_speed_ms: float
    battery_critical_percent: float
    collision_avoidance_enabled: bool
    max_tilt_angle_deg: float


class AILLMSettings(BaseModel):
    """AI/LLM settings"""
    ollama_base_url: str
    model_name: str
    max_tokens: int


class CommunicationSettings(BaseModel):
    """Communication settings"""
    connection_type: str
    connection_port: str
    telemetry_rate_hz: int


# ====================== COMMAND HISTORY SCHEMAS ======================

class CommandHistoryEntry(BaseModel):
    """Single command history entry"""
    command_id: str
    user_input: str
    command_type: str
    status: str
    ai_confidence: float
    timestamp: datetime
    duration_sec: Optional[float] = None
    result_message: Optional[str] = None


class CommandHistory(BaseModel):
    """Command history"""
    total_commands: int
    entries: List[CommandHistoryEntry]


# ====================== STATUS SCHEMAS ======================

class SystemStatus(BaseModel):
    """Overall system status"""
    connected: bool
    drone_armed: bool
    flying: bool
    flight_mode: str
    current_telemetry: TelemetryData
    safety_status: SafetyStatus
    active_alerts: List[SystemAlert]
    latency_ms: float
