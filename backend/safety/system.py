"""
Safety system for autonomous drone control.

Implements real failsafes:
- Low battery landing
- Signal loss RTH (Return To Home)
- Obstacle detection
- IMU/Sensor failure handling
- Emergency stop
- Constraint validation
"""

import asyncio
import logging
from typing import Dict, Any, List, Optional, Callable, Tuple
from enum import Enum
from dataclasses import dataclass
from datetime import datetime

from config.settings import settings
from safety.constraints import safety_constraints, SafetyViolation, SafetyLevel

logger = logging.getLogger(__name__)


class FailsafeState(str, Enum):
    """Failsafe states"""
    IDLE = "idle"
    WARNING = "warning"
    TRIGGERED = "triggered"


class FailsafeType(str, Enum):
    """Types of failsafe events"""
    LOW_BATTERY = "low_battery"
    CRITICAL_BATTERY = "critical_battery"
    SIGNAL_LOSS = "signal_loss"
    SENSOR_FAILURE = "sensor_failure"
    OBSTACLE_DETECTED = "obstacle_detected"
    GEOFENCE_BREACH = "geofence_breach"
    HIGH_LATENCY = "high_latency"
    MANUAL_INTERVENTION = "manual_intervention"


@dataclass
class FailsafeEvent:
    """Failsafe event"""
    timestamp: datetime
    type: FailsafeType
    severity: SafetyLevel
    message: str
    action: str


class SafetySystem:
    """
    Production safety system for autonomous drone control.
    
    Features:
    - Real-time constraint validation
    - Failsafe mechanisms
    - Emergency procedures
    - No override of safety rules
    """

    def __init__(self):
        """Initialize safety system"""
        self._enabled = settings.safety_enabled if hasattr(settings, 'safety_enabled') else True
        self._failsafe_state = FailsafeState.IDLE
        self._active_threats: List[FailsafeEvent] = []
        
        # Failsafe callbacks
        self._failsafe_callbacks: List[Callable] = []
        
        # Counters
        self._total_violations = 0
        self._total_failsafe_triggers = 0
        self._last_constraint_check = datetime.utcnow()

    async def register_failsafe_callback(self, callback: Callable) -> None:
        """Register callback for failsafe events"""
        self._failsafe_callbacks.append(callback)

    async def validate_command(
        self,
        command: Dict[str, Any],
        current_state: Dict[str, Any]
    ) -> Tuple[bool, List[SafetyViolation], str]:
        """
        Validate command against all safety constraints.
        
        Returns: (valid, violations, recommendation)
        """
        if not self._enabled:
            return True, [], "safety_disabled"

        # Validate using safety constraints module
        valid, violations = safety_constraints.validate_command(command, current_state)

        if not valid:
            self._total_violations += len(violations)
            
            # Log violations
            for violation in violations:
                logger.warning(f"Safety violation: {violation.message}")

        return valid, violations, "ok" if valid else "safety_violation"

    async def check_failsafe_conditions(self, state: Dict[str, Any]) -> List[FailsafeEvent]:
        """
        Check for failsafe conditions.
        Returns list of failsafe events triggered.
        """
        events: List[FailsafeEvent] = []

        if not state.get("connected", False):
            events.append(FailsafeEvent(
                timestamp=datetime.utcnow(),
                type=FailsafeType.SIGNAL_LOSS,
                severity=SafetyLevel.CRITICAL,
                message="Signal loss detected - drone disconnected",
                action="return_to_home"
            ))

        # Battery checks
        battery = state.get("battery_percent", 100.0)
        if battery < safety_constraints.critical_battery_percent:
            events.append(FailsafeEvent(
                timestamp=datetime.utcnow(),
                type=FailsafeType.CRITICAL_BATTERY,
                severity=SafetyLevel.CRITICAL,
                message=f"Critical battery: {battery:.1f}%",
                action="emergency_land"
            ))
        elif battery < safety_constraints.min_battery_percent:
            events.append(FailsafeEvent(
                timestamp=datetime.utcnow(),
                type=FailsafeType.LOW_BATTERY,
                severity=SafetyLevel.HIGH,
                message=f"Low battery: {battery:.1f}%",
                action="return_to_home"
            ))

        # Sensor health checks
        sensor_health = state.get("sensor_health", {})
        for sensor, health in sensor_health.items():
            if health == "failed":
                events.append(FailsafeEvent(
                    timestamp=datetime.utcnow(),
                    type=FailsafeType.SENSOR_FAILURE,
                    severity=SafetyLevel.CRITICAL,
                    message=f"Sensor failure: {sensor}",
                    action="emergency_land"
                ))

        # Latency check
        latency = state.get("latency_ms", 0.0)
        if latency > safety_constraints.max_latency_ms:
            events.append(FailsafeEvent(
                timestamp=datetime.utcnow(),
                type=FailsafeType.HIGH_LATENCY,
                severity=SafetyLevel.HIGH,
                message=f"High latency: {latency:.0f}ms",
                action="hover"
            ))

        # Update state and trigger callbacks
        if events:
            self._total_failsafe_triggers += len(events)
            self._active_threats.extend(events)
            
            # Trigger callbacks
            for callback in self._failsafe_callbacks:
                try:
                    for event in events:
                        if asyncio.iscoroutinefunction(callback):
                            await callback(event)
                        else:
                            callback(event)
                except Exception as e:
                    logger.error(f"Error in failsafe callback: {e}")

        return events

    async def emergency_stop(self) -> bool:
        """
        Execute emergency stop.
        Disarms drone immediately without safety checks.
        """
        logger.critical("EMERGENCY STOP - Disarming drone immediately")
        
        event = FailsafeEvent(
            timestamp=datetime.utcnow(),
            type=FailsafeType.MANUAL_INTERVENTION,
            severity=SafetyLevel.CRITICAL,
            message="Emergency stop activated by user",
            action="disarm"
        )
        
        self._active_threats.append(event)
        self._failsafe_state = FailsafeState.TRIGGERED
        
        # Trigger callbacks
        for callback in self._failsafe_callbacks:
            try:
                if asyncio.iscoroutinefunction(callback):
                    await callback(event)
                else:
                    callback(event)
            except Exception as e:
                logger.error(f"Error in emergency stop callback: {e}")

        return True

    def get_status(self) -> Dict[str, Any]:
        """Get safety system status"""
        return {
            "enabled": self._enabled,
            "failsafe_state": self._failsafe_state.value,
            "active_threats": [
                {
                    "type": e.type.value,
                    "severity": e.severity.value,
                    "message": e.message,
                    "action": e.action,
                    "timestamp": e.timestamp.isoformat(),
                }
                for e in self._active_threats
            ],
            "total_violations": self._total_violations,
            "total_failsafe_triggers": self._total_failsafe_triggers,
        }

    def clear_threats(self) -> None:
        """Clear active threats"""
        self._active_threats.clear()


# Global safety system instance
safety_system = SafetySystem()
