"""
SQLAlchemy database models for drone control system.
"""

from datetime import datetime
from sqlalchemy import (
    Column, String, Float, Integer, Boolean, DateTime,
    Text, JSON, ForeignKey, Enum, UniqueConstraint
)
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship
import enum

Base = declarative_base()


class CommandStatusEnum(str, enum.Enum):
    """Command execution status"""
    QUEUED = "queued"
    EXECUTING = "executing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class AlertSeverityEnum(str, enum.Enum):
    """Alert severity levels"""
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"
    EMERGENCY = "emergency"


class FlightMode(str, enum.Enum):
    """Flight modes"""
    STABILIZE = "stabilize"
    ACRO = "acro"
    ALT_HOLD = "alt_hold"
    AUTO = "auto"
    GUIDED = "guided"
    LOITER = "loiter"
    LAND = "land"
    DRIFT = "drift"
    SPORT = "sport"
    RTL = "rtl"
    BRAKE = "brake"
    THROW = "throw"
    POS_HOLD = "pos_hold"


class FlightSession(Base):
    """Flight session record"""
    __tablename__ = "flight_sessions"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String(36), unique=True, index=True)
    
    # Timestamps
    start_time = Column(DateTime, default=datetime.utcnow, index=True)
    end_time = Column(DateTime, nullable=True)
    
    # Flight statistics
    total_distance_m = Column(Float, default=0.0)
    max_altitude_m = Column(Float, default=0.0)
    max_speed_ms = Column(Float, default=0.0)
    flight_duration_sec = Column(Integer, default=0)
    
    # Energy
    battery_start_percent = Column(Float)
    battery_end_percent = Column(Float, nullable=True)
    energy_consumed_wh = Column(Float, default=0.0)
    
    # Safety
    emergency_stops = Column(Integer, default=0)
    failsafe_triggers = Column(Integer, default=0)
    collisions_detected = Column(Integer, default=0)
    
    # Notes
    notes = Column(Text, nullable=True)
    
    # Relationships
    commands = relationship("Command", back_populates="session")
    telemetry_logs = relationship("TelemetryLog", back_populates="session")
    alerts = relationship("SystemAlert", back_populates="session")


class Command(Base):
    """Command history and execution log"""
    __tablename__ = "commands"

    id = Column(Integer, primary_key=True, index=True)
    command_id = Column(String(36), unique=True, index=True)
    session_id = Column(String(36), ForeignKey("flight_sessions.session_id"), index=True)
    
    # Command details
    user_input = Column(Text)  # Original user input
    command_type = Column(String(50), index=True)  # takeoff, land, hover, move, etc.
    parameters = Column(JSON)  # Command parameters
    
    # LLM interpretation
    llm_interpretation = Column(JSON)  # What LLM understood
    ai_confidence = Column(Float, default=0.0)  # 0-1 scale
    
    # Safety validation
    safety_validated = Column(Boolean, default=False)
    safety_notes = Column(Text, nullable=True)
    
    # Execution
    status = Column(Enum(CommandStatusEnum), default=CommandStatusEnum.QUEUED, index=True)
    queued_time = Column(DateTime, default=datetime.utcnow)
    start_time = Column(DateTime, nullable=True)
    end_time = Column(DateTime, nullable=True)
    execution_duration_sec = Column(Float, nullable=True)
    
    # Results
    result_code = Column(Integer, nullable=True)
    result_message = Column(Text, nullable=True)
    error_details = Column(JSON, nullable=True)
    
    # Relationships
    session = relationship("FlightSession", back_populates="commands")


class TelemetryLog(Base):
    """Raw telemetry data logging"""
    __tablename__ = "telemetry_logs"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String(36), ForeignKey("flight_sessions.session_id"), index=True)
    
    timestamp = Column(DateTime, default=datetime.utcnow, index=True)
    
    # Position (local coordinates, GPS-denied)
    pos_x_m = Column(Float)
    pos_y_m = Column(Float)
    pos_z_m = Column(Float)  # Altitude
    
    # Velocity
    vel_x_ms = Column(Float)
    vel_y_ms = Column(Float)
    vel_z_ms = Column(Float)
    
    # Attitude
    roll_deg = Column(Float)
    pitch_deg = Column(Float)
    yaw_deg = Column(Float)
    
    # IMU
    accel_x_mss = Column(Float)
    accel_y_mss = Column(Float)
    accel_z_mss = Column(Float)
    gyro_x_radps = Column(Float)
    gyro_y_radps = Column(Float)
    gyro_z_radps = Column(Float)
    
    # Battery
    battery_percent = Column(Float)
    battery_voltage_v = Column(Float)
    battery_current_a = Column(Float)
    battery_remaining_time_sec = Column(Float, nullable=True)
    
    # Flight info
    armed = Column(Boolean)
    flying = Column(Boolean)
    flight_mode = Column(Enum(FlightMode))
    
    # Sensor health
    imu_healthy = Column(Boolean)
    compass_healthy = Column(Boolean)
    gps_healthy = Column(Boolean)
    optical_flow_healthy = Column(Boolean)
    lidar_healthy = Column(Boolean)
    
    # SLAM
    slam_tracking = Column(Boolean)
    slam_confidence = Column(Float, nullable=True)
    slam_map_points = Column(Integer, default=0)
    
    # Communication
    signal_strength_percent = Column(Float)
    latency_ms = Column(Float)
    
    # Relationships
    session = relationship("FlightSession", back_populates="telemetry_logs")


class SystemAlert(Base):
    """System alerts and warnings"""
    __tablename__ = "system_alerts"

    id = Column(Integer, primary_key=True, index=True)
    alert_id = Column(String(36), unique=True, index=True)
    session_id = Column(String(36), ForeignKey("flight_sessions.session_id"), index=True)
    
    # Alert info
    timestamp = Column(DateTime, default=datetime.utcnow, index=True)
    severity = Column(Enum(AlertSeverityEnum), index=True)
    alert_type = Column(String(100), index=True)
    title = Column(String(255))
    description = Column(Text)
    
    # Additional context
    extra_data = Column(JSON, nullable=True)
    
    # Resolution
    acknowledged = Column(Boolean, default=False)
    resolved = Column(Boolean, default=False)
    resolution_time = Column(DateTime, nullable=True)
    
    # Relationships
    session = relationship("FlightSession", back_populates="alerts")


class SensorCalibration(Base):
    """Sensor calibration data"""
    __tablename__ = "sensor_calibration"

    id = Column(Integer, primary_key=True, index=True)
    sensor_name = Column(String(100), index=True)
    calibration_type = Column(String(50))  # IMU, compass, etc.
    
    # Calibration data
    calibration_data = Column(JSON)
    calibration_date = Column(DateTime, default=datetime.utcnow)
    last_used = Column(DateTime, nullable=True)
    
    # Status
    is_valid = Column(Boolean, default=True)
    validity_notes = Column(Text, nullable=True)
    
    __table_args__ = (
        UniqueConstraint('sensor_name', 'calibration_type', name='unique_calibration'),
    )


class SafetyParameter(Base):
    """Safety parameters and constraints"""
    __tablename__ = "safety_parameters"

    id = Column(Integer, primary_key=True, index=True)
    parameter_name = Column(String(100), unique=True, index=True)
    
    # Value
    value_float = Column(Float, nullable=True)
    value_int = Column(Integer, nullable=True)
    value_bool = Column(Boolean, nullable=True)
    value_string = Column(String(255), nullable=True)
    
    # Description
    description = Column(Text)
    unit = Column(String(50), nullable=True)
    
    # Status
    is_active = Column(Boolean, default=True)
    last_updated = Column(DateTime, default=datetime.utcnow)
    updated_by = Column(String(100), nullable=True)


class DroneConfig(Base):
    """Drone configuration"""
    __tablename__ = "drone_config"

    id = Column(Integer, primary_key=True, index=True)
    param_name = Column(String(100), unique=True, index=True)
    
    # Value
    value = Column(JSON)
    
    # Description
    description = Column(Text)
    data_type = Column(String(50))
    
    # Status
    last_synced = Column(DateTime, nullable=True)
    requires_reboot = Column(Boolean, default=False)
    last_updated = Column(DateTime, default=datetime.utcnow)
