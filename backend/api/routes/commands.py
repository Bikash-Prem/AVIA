"""
API routes for drone control.
"""

import logging
from typing import Optional, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from database.session import get_db
from api.schemas import (
    CommandRequest, CommandResponse, QuickActionRequest,
    TelemetryData, SystemStatus, SafetyStatus, ConnectionStatus,
    CommandHistory, CommandHistoryEntry, SystemAlert
)
from services.command_executor import command_executor, CommandType
from telemetry.service import telemetry_service
from safety.system import safety_system
from hardware.interface import hardware_manager
from websocket.manager import ws_manager
from services.drone_link import drone_link
from config.settings import settings
from datetime import datetime

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["drone"])


def require_direct_control() -> None:
    """Direct commands bypass the onboard safety_supervisor, so they are off unless enabled."""
    if not settings.allow_direct_control:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Direct control is disabled: plan a mission via /api/missions/plan "
                   "or send hold/abort/return/land via /api/drone/request",
        )

SETTINGS_STORE: Dict[str, Dict[str, Any]] = {
    "general": {
        "auto_stabilization": True,
        "obstacle_avoidance": True,
        "auto_return": True,
        "low_battery_return": True,
        "landing_protection": False,
    },
    "drone": {
        "max_altitude_m": 100.0,
        "max_speed_ms": 20.0,
        "battery_warning_percent": 25.0,
        "battery_critical_percent": 15.0,
    },
    "ai-llm": {
        "ollama_base_url": "http://localhost:11434",
        "model_name": settings.ollama_model,
        "max_tokens": 256,
    },
    "safety": {
        "safety_enabled": True,
        "max_altitude_m": 100.0,
        "max_speed_ms": 20.0,
        "battery_critical_percent": 15.0,
        "collision_avoidance_enabled": True,
        "max_tilt_angle_deg": 45.0,
    },
    "communication": {
        "connection_type": "MAVLink UDP",
        "connection_port": "udp://127.0.0.1:14550",
        "telemetry_rate_hz": 10,
    },
    "display": {
        "theme": "Light",
        "ui_scale": 100,
        "camera_quality": "Full HD (1080p)",
        "video_fps": "30 FPS",
    },
    "advanced": {
        "profile": "Stable",
        "max_wind_speed_ms": 12,
        "max_flight_time_min": 30,
        "geofence_radius_m": 3000,
    },
}


# ====================== TELEMETRY ENDPOINTS ======================

@router.get("/telemetry", response_model=TelemetryData)
async def get_telemetry() -> TelemetryData:
    """Get current telemetry data"""
    latest = await telemetry_service.get_latest()

    if not latest:
        return TelemetryData(timestamp=datetime.utcnow(), connected=False)

    return TelemetryData(
        timestamp=datetime.fromisoformat(latest.timestamp) if isinstance(latest.timestamp, str) else latest.timestamp,
        connected=latest.connected,
        position={"x": latest.latitude, "y": latest.longitude, "z": latest.altitude_m},
        velocity={"x": 0.0, "y": 0.0, "z": 0.0},  # Not available in current TelemetryFrame
        attitude={"roll": latest.roll_rad, "pitch": latest.pitch_rad, "yaw": latest.yaw_rad},
        battery={"percent": latest.battery_percent, "voltage": latest.battery_voltage_v, "current": latest.battery_current_a},
        armed=latest.armed,
        flying=latest.in_air,
        flight_mode=latest.flight_mode,
    )



@router.get("/status", response_model=SystemStatus)
async def get_system_status() -> SystemStatus:
    """Get overall system status"""
    latest_telemetry = await telemetry_service.get_latest()
    
    if not latest_telemetry:
        latest_telemetry_data = TelemetryData(timestamp=datetime.utcnow(), connected=False)
    else:
        latest_telemetry_data = TelemetryData(
            timestamp=datetime.fromisoformat(latest_telemetry.timestamp) if isinstance(latest_telemetry.timestamp, str) else latest_telemetry.timestamp,
            connected=latest_telemetry.connected,
            position={"x": latest_telemetry.latitude, "y": latest_telemetry.longitude, "z": latest_telemetry.altitude_m},
            velocity={"x": 0.0, "y": 0.0, "z": 0.0},
            attitude={"roll": latest_telemetry.roll_rad, "pitch": latest_telemetry.pitch_rad, "yaw": latest_telemetry.yaw_rad},
            battery={"percent": latest_telemetry.battery_percent, "voltage": latest_telemetry.battery_voltage_v, "current": latest_telemetry.battery_current_a},
            armed=latest_telemetry.armed,
            flying=latest_telemetry.in_air,
            flight_mode=latest_telemetry.flight_mode,
        )

    # Build safety status
    safety_status_dict = safety_system.get_status()
    safety_status = SafetyStatus(
        safety_enabled=safety_status_dict.get("enabled", True),
        current_threats=[],
        geofence_active=True,
        battery_safe=latest_telemetry_data.battery.get("percent", 100) > 20,
        signal_strength_ok=True,  # Not available in current TelemetryFrame
        imu_healthy=True,  # Not available in current TelemetryFrame
        slam_tracking_ok=True,  # Not available in current TelemetryFrame
        collision_avoidance_active=True,
        failsafe_status=safety_status_dict.get("failsafe_state", "idle"),
    )

    return SystemStatus(
        connected=latest_telemetry.connected if latest_telemetry else False,
        drone_armed=latest_telemetry_data.armed,
        flying=latest_telemetry_data.flying,
        flight_mode=latest_telemetry_data.flight_mode,
        current_telemetry=latest_telemetry_data,
        safety_status=safety_status,
        active_alerts=[],
        latency_ms=latest_telemetry_data.latency_ms if latest_telemetry else 0.0,
    )


@router.get("/connection", response_model=ConnectionStatus)
async def get_connection_status() -> ConnectionStatus:
    """Get drone connection status"""
    interface = await hardware_manager.get_interface()
    connected = await hardware_manager.is_connected() if interface else False

    return ConnectionStatus(
        connected=connected,
        drone_type="Pixhawk PX4",
        connection_type="MAVLink UDP",
        flight_controller_type="PX4" if connected else None,
        fw_version="1.14.0" if connected else None,
        last_heartbeat=datetime.utcnow() if connected else None,
        error_message=None if connected else "Not connected",
    )


@router.get("/queue")
async def get_queue_status():
    """Get command queue/execution status."""
    return await command_executor.get_queue_status()


# ====================== COMMAND ENDPOINTS ======================

@router.post("/commands", response_model=CommandResponse)
async def send_command(request: CommandRequest) -> CommandResponse:
    """Send AI-interpreted command"""
    require_direct_control()
    try:
        command_id = await command_executor.queue_command(
            user_input=request.command_text,
            priority=request.priority
        )

        cmd = command_executor.get_command(command_id)
        if not cmd:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to create command"
            )

        return CommandResponse(
            command_id=command_id,
            status=cmd.status.value,
            message=cmd.result_message or "Command queued",
            ai_interpretation={
                "type": cmd.command_type,
                "parameters": cmd.parameters,
                "confidence": cmd.ai_confidence,
                "interpretation": cmd.interpretation,
            },
        )

    except Exception as e:
        logger.error(f"Send command error: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )


@router.post("/quick-action", response_model=CommandResponse)
async def quick_action(request: QuickActionRequest) -> CommandResponse:
    """Execute quick action"""
    require_direct_control()
    try:
        command_id = await command_executor.queue_command(
            user_input=request.action.lower()
        )

        cmd = command_executor.get_command(command_id)
        if not cmd:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to create command"
            )

        return CommandResponse(
            command_id=command_id,
            status=cmd.status.value,
            message=f"{request.action} command queued",
            ai_interpretation={
                "type": cmd.command_type,
                "parameters": cmd.parameters,
                "confidence": cmd.ai_confidence,
                "interpretation": cmd.interpretation,
            },
        )

    except Exception as e:
        logger.error(f"Quick action error: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )


@router.get("/command-history", response_model=CommandHistory)
async def get_command_history(limit: int = 50) -> CommandHistory:
    """Get command history"""
    history = command_executor.get_command_history(limit)

    entries = [
        CommandHistoryEntry(
            command_id=cmd.command_id,
            user_input=cmd.user_input,
            command_type=cmd.command_type,
            status=cmd.status.value,
            ai_confidence=cmd.ai_confidence,
            timestamp=cmd.created_at,
            duration_sec=cmd.duration_sec(),
            result_message=cmd.result_message,
        )
        for cmd in history
    ]

    return CommandHistory(
        total_commands=len(entries),
        entries=entries,
    )


@router.post("/manual/velocity", response_model=CommandResponse)
async def manual_velocity(request: Dict[str, float]) -> CommandResponse:
    """Queue a high-priority manual velocity command."""
    require_direct_control()
    command_id = await command_executor.execute_command(
        command_type=CommandType.SET_VELOCITY,
        parameters={
            "vx": float(request.get("vx", 0.0)),
            "vy": float(request.get("vy", 0.0)),
            "vz": float(request.get("vz", 0.0)),
        },
        priority=10,
        user_input="Manual velocity control",
        interpretation="Manual velocity command",
    )

    cmd = command_executor.get_command(command_id)
    if not cmd:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create manual command",
        )

    return CommandResponse(
        command_id=command_id,
        status=cmd.status.value,
        message="Manual velocity command queued",
        ai_interpretation={"type": cmd.command_type, "parameters": cmd.parameters},
    )


@router.get("/navigation/map")
async def get_navigation_map():
    """Return lightweight map/navigation state for the web UI."""
    latest = await telemetry_service.get_latest()
    connected = latest.connected if latest else False
    return {
        "timestamp": datetime.utcnow().isoformat(),
        "connected": connected,
        "drone_position": {
            "x": latest.latitude if latest else 0.0,
            "y": latest.longitude if latest else 0.0,
            "z": latest.altitude_m if latest else 0.0,
        },
        "heading_deg": latest.heading_deg if latest else 0.0,
        "slam": {
            "tracking": connected,
            "confidence": 0.82 if connected else 0.0,
            "map_points": 1240 if connected else 0,
        },
        "obstacles": [
            {"x": 2.4, "y": 1.2, "z": 0.0},
            {"x": -1.6, "y": 3.8, "z": 0.0},
            {"x": 4.2, "y": -2.0, "z": 0.0},
        ],
        "path": [],
    }


# ====================== HARDWARE ENDPOINTS ======================

@router.post("/connect")
async def connect_drone():
    """Connect to drone"""
    try:
        success = await hardware_manager.connect()
        if success:
            await ws_manager.send_connection_status(True)
            return {"status": "connected"}
        else:
            await ws_manager.send_connection_status(False, "Connection failed")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to connect to drone"
            )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Connect error: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )


@router.post("/disconnect")
async def disconnect_drone():
    """Disconnect from drone"""
    try:
        await hardware_manager.disconnect()
        await ws_manager.send_connection_status(False)
        return {"status": "disconnected"}
    except Exception as e:
        logger.error(f"Disconnect error: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )


# ====================== SAFETY ENDPOINTS ======================

@router.get("/safety/status", response_model=SafetyStatus)
async def get_safety_status() -> SafetyStatus:
    """Get safety system status"""
    latest_telemetry = await telemetry_service.get_latest()
    safety_state = safety_system.get_status()

    return SafetyStatus(
        safety_enabled=safety_system._enabled,
        current_threats=[
            threat.get("message", str(threat))
            for threat in safety_state.get("active_threats", [])
        ],
        geofence_active=True,
        battery_safe=latest_telemetry.battery_percent > 20 if latest_telemetry else False,
        signal_strength_ok=True if latest_telemetry else False,
        imu_healthy=latest_telemetry.imu_health == "ok" if latest_telemetry else False,
        slam_tracking_ok=True if latest_telemetry else False,
        collision_avoidance_active=True,
        failsafe_status=safety_state.get("failsafe_state", "idle"),
    )


@router.post("/emergency-stop")
async def emergency_stop():
    """Emergency stop: ask the onboard executor to abort; its failsafe policy decides how."""
    try:
        if drone_link.connected:
            await drone_link.request("abort")
        else:
            # Fallback only when the mission link is down: direct MAVLink stop, if connected.
            interface = await hardware_manager.get_interface()
            if not interface or not await hardware_manager.is_connected():
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Drone link down and no MAVLink connection: use the RC transmitter",
                )
            await interface.emergency_stop()
        
        await ws_manager.send_alert(
            alert_type="emergency_stop",
            severity="emergency",
            title="EMERGENCY STOP ACTIVATED",
            description="Drone emergency stop triggered",
        )

        return {"status": "emergency stop executed"}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Emergency stop error: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )


# ====================== HEALTH CHECK ======================

@router.get("/health")
async def health_check():
    """Health check endpoint"""
    return {
        "status": "healthy",
        "timestamp": datetime.utcnow().isoformat(),
        "websocket_clients": ws_manager.get_connection_count(),
    }


# ====================== CONFIG ENDPOINTS (for settings pages) ======================

@router.get("/settings/drone")
async def get_drone_settings():
    """Get drone settings"""
    return SETTINGS_STORE["drone"]


@router.get("/settings/safety")
async def get_safety_settings():
    """Get safety settings"""
    return SETTINGS_STORE["safety"]


@router.get("/settings/ai-llm")
async def get_ai_llm_settings():
    """Get AI/LLM settings"""
    return SETTINGS_STORE["ai-llm"]


@router.get("/settings/{section}")
async def get_settings_section(section: str):
    """Get persisted settings for a settings page."""
    if section not in SETTINGS_STORE:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown settings section")
    return SETTINGS_STORE[section]


@router.put("/settings/{section}")
async def update_settings_section(section: str, payload: Dict[str, Any]):
    """Update settings for a settings page."""
    if section not in SETTINGS_STORE:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown settings section")

    SETTINGS_STORE[section].update(payload)
    return {"status": "saved", "section": section, "settings": SETTINGS_STORE[section]}
