"""
Configuration management for the drone control backend.
Supports environment-based configuration with sensible defaults.
"""

from pydantic import field_validator
from pydantic_settings import BaseSettings
from typing import Optional, List
from enum import Enum
import os


class EnvironmentType(str, Enum):
    """Environment types"""
    DEVELOPMENT = "development"
    PRODUCTION = "production"
    TESTING = "testing"


class DroneType(str, Enum):
    """Supported drone types"""
    PIXHAWK_PX4 = "pixhawk_px4"
    PIXHAWK_ARDUPILOT = "pixhawk_ardupilot"
    GENERIC_MAVLINK = "generic_mavlink"


class ConnectionType(str, Enum):
    """Connection types to flight controller"""
    SERIAL = "serial"
    UDP = "udp"
    TCP = "tcp"


class Settings(BaseSettings):
    """Application settings"""

    # Environment
    environment: EnvironmentType = EnvironmentType.DEVELOPMENT
    debug: bool = True

    @field_validator("debug", mode="before")
    @classmethod
    def parse_debug_flag(cls, value):
        """Accept common build-mode strings that may exist in the shell env."""
        if isinstance(value, str) and value.lower() in {"release", "prod", "production"}:
            return False
        return value

    # API Configuration
    api_title: str = "Drone AI Control Backend"
    api_version: str = "1.0.0"
    api_description: str = "AI-powered autonomous GPS-denied drone control"

    # Server Configuration
    host: str = "127.0.0.1"
    port: int = 8000
    reload: bool = True
    workers: int = 1

    # CORS Configuration
    cors_origins: List[str] = [
        "http://localhost:3000",
        "http://127.0.0.1:5500",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
        "null",
    ]
    cors_allow_credentials: bool = True
    cors_allow_methods: List[str] = ["*"]
    cors_allow_headers: List[str] = ["*"]

    # Database Configuration
    database_url: str = "sqlite:///./drone_control.db"
    database_echo: bool = False
    max_pool_size: int = 20

    # WebSocket Configuration
    websocket_max_connections: int = 10
    websocket_ping_interval: int = 30
    websocket_ping_timeout: int = 10

    # Drone/Hardware Configuration
    drone_type: DroneType = DroneType.PIXHAWK_PX4
    connection_type: ConnectionType = ConnectionType.UDP
    connection_port: str = "udp://127.0.0.1:14550"  # Default MAVLink UDP endpoint

    # Serial Configuration (if using serial connection)
    serial_port: str = "/dev/ttyUSB0"  # Linux/Mac: /dev/ttyUSB0, Windows: COM3
    serial_baudrate: int = 921600  # Pixhawk default baud rate
    
    # UDP Configuration
    udp_target_ip: str = "127.0.0.1"
    udp_target_port: int = 14550
    udp_listen_port: int = 14551

    # Telemetry Configuration
    telemetry_update_rate: int = 10  # Hz (updates per second)
    telemetry_buffer_size: int = 100
    telemetry_enable_imu: bool = True
    telemetry_enable_battery: bool = True
    telemetry_enable_gps: bool = False  # GPS-denied
    telemetry_enable_optical_flow: bool = True

    # Ground LLM (Gemma 4 served by Ollama, localhost-only)
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "gemma4:e4b"  # check the exact tag with `ollama list`
    ollama_timeout: int = 300
    llm_max_tokens: int = 2048

    # Bearer token for privileged operator actions (approve, cancel, flight actions, candidates)
    operator_token: str = ""

    # Mission planning hard limits (ground-side validation; the vehicle re-validates).
    # "indoor" profile (rooms, corridors, buildings)
    mission_max_altitude_m: float = 3.0
    mission_min_altitude_m: float = 0.3
    mission_geofence_radius_m: float = 15.0
    # "outdoor" profile (open ground, fields)
    outdoor_max_altitude_m: float = 30.0
    outdoor_geofence_radius_m: float = 100.0
    mission_max_steps: int = 20
    mission_ttl_sec: int = 300  # approved mission expires if not started by then
    mission_ack_timeout_sec: float = 5.0
    plan_min_interval_sec: float = 2.0  # rate limit for LLM planning requests

    # Secure transport to onboard mission_receiver (set both in .env)
    mission_signing_key: str = ""  # HMAC-SHA256 key shared with the drone
    drone_link_token: str = ""  # token the drone presents on /ws/drone

    # Direct flight commands (velocity, MAVSDK actions) bypass the onboard safety_supervisor
    allow_direct_control: bool = False

    # Swagger UI lists every endpoint; only enable on a trusted development machine
    expose_api_docs: bool = False

    # Safety Configuration
    safety_enabled: bool = True
    max_altitude_m: float = 100.0
    min_altitude_m: float = 0.5
    max_speed_ms: float = 20.0
    battery_critical_percent: float = 15.0
    battery_warning_percent: float = 25.0
    max_tilt_angle_deg: float = 45.0
    loss_signal_timeout_sec: float = 5.0
    max_geofence_radius_m: float = 500.0
    collision_avoidance_enabled: bool = True
    collision_detection_range_m: float = 5.0

    # SLAM Configuration
    slam_enabled: bool = True
    slam_update_rate: int = 20  # Hz
    slam_node_name: str = "slam_node"
    slam_map_frame: str = "map"
    slam_base_frame: str = "base_link"

    # Navigation Configuration
    navigation_enabled: bool = True
    path_following_tolerance_m: float = 0.5
    waypoint_acceptance_radius_m: float = 1.0
    obstacle_grid_resolution_m: float = 0.1
    obstacle_grid_size_m: float = 20.0

    # Logging Configuration
    log_level: str = "INFO"
    log_file: str = "logs/drone_control.log"
    log_telemetry: bool = True
    log_commands: bool = True
    log_errors: bool = True

    # Command Execution Configuration
    command_queue_size: int = 100
    command_timeout_sec: int = 30
    command_retry_attempts: int = 3

    # Sensor Failure Thresholds
    imu_health_threshold: float = 0.8  # 0-1 scale
    compass_health_threshold: float = 0.8
    gps_health_threshold: float = 0.7  # GPS-denied, so not critical
    battery_cell_voltage_min: float = 3.0

    class Config:
        """Pydantic config"""
        env_file = ".env"
        env_file_encoding = "utf-8"
        case_sensitive = False

    @property
    def is_production(self) -> bool:
        """Check if running in production"""
        return self.environment == EnvironmentType.PRODUCTION

    @property
    def is_development(self) -> bool:
        """Check if running in development"""
        return self.environment == EnvironmentType.DEVELOPMENT

    @property
    def is_testing(self) -> bool:
        """Check if running in testing"""
        return self.environment == EnvironmentType.TESTING


# Global settings instance
settings = Settings()
