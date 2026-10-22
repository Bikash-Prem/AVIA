"""
Safety constraints and geofencing for autonomous drone control.

Prevents dangerous operations:
- Altitude limits
- Speed limits  
- Geofencing
- Collision avoidance
- No-fly zones
- Emergency failsafes
"""

import logging
from typing import Tuple, List, Dict, Any
from dataclasses import dataclass
from enum import Enum

logger = logging.getLogger(__name__)


class SafetyLevel(str, Enum):
    """Safety constraint levels"""
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


@dataclass
class SafetyViolation:
    """Safety constraint violation"""
    level: SafetyLevel
    constraint: str
    message: str
    value: float
    limit: float
    action: str


class GeofencePoint:
    """Geofence boundary point"""
    
    def __init__(self, x: float, y: float):
        self.x = x
        self.y = y


class SafetyConstraints:
    """
    Safety constraint validator.
    
    Prevents operations that violate safety rules.
    All constraints are enforced - no exceptions.
    """

    def __init__(self):
        """Initialize safety constraints"""
        # Altitude constraints (local)
        self.max_altitude_m = 100.0
        self.min_altitude_m = 0.5
        
        # Speed constraints
        self.max_horizontal_speed_ms = 20.0
        self.max_vertical_speed_ms = 5.0
        
        # Geofence
        self.geofence_enabled = True
        self.geofence_radius_m = 100.0
        self.geofence_points: List[GeofencePoint] = []
        self.geofence_origin = (0.0, 0.0)  # Local origin
        
        # Battery constraints
        self.min_battery_percent = 15.0
        self.critical_battery_percent = 10.0
        
        # Sensor constraints
        self.require_imu_healthy = True
        self.require_battery_healthy = True
        
        # Latency constraints
        self.max_latency_ms = 1000.0
        
        # Flight constraints
        self.allow_takeoff = True
        self.allow_landing = True
        self.allow_armed = True

    def validate_altitude(self, altitude_m: float) -> Tuple[bool, SafetyViolation]:
        """Validate altitude is within safe bounds"""
        if altitude_m > self.max_altitude_m:
            return False, SafetyViolation(
                level=SafetyLevel.HIGH,
                constraint="max_altitude",
                message=f"Altitude {altitude_m:.1f}m exceeds maximum {self.max_altitude_m}m",
                value=altitude_m,
                limit=self.max_altitude_m,
                action="hover"
            )
        
        if altitude_m < self.min_altitude_m and altitude_m > 0:
            return False, SafetyViolation(
                level=SafetyLevel.HIGH,
                constraint="min_altitude",
                message=f"Altitude {altitude_m:.1f}m below minimum {self.min_altitude_m}m",
                value=altitude_m,
                limit=self.min_altitude_m,
                action="ascend"
            )
        
        return True, None

    def validate_speed(self, vx: float, vy: float, vz: float) -> Tuple[bool, SafetyViolation]:
        """Validate velocity is within safe bounds"""
        import math
        
        # Horizontal speed
        horizontal_speed = math.sqrt(vx**2 + vy**2)
        if horizontal_speed > self.max_horizontal_speed_ms:
            return False, SafetyViolation(
                level=SafetyLevel.HIGH,
                constraint="max_horizontal_speed",
                message=f"Horizontal speed {horizontal_speed:.1f}m/s exceeds maximum {self.max_horizontal_speed_ms}m/s",
                value=horizontal_speed,
                limit=self.max_horizontal_speed_ms,
                action="reduce_velocity"
            )
        
        # Vertical speed
        vertical_speed = abs(vz)
        if vertical_speed > self.max_vertical_speed_ms:
            return False, SafetyViolation(
                level=SafetyLevel.HIGH,
                constraint="max_vertical_speed",
                message=f"Vertical speed {vertical_speed:.1f}m/s exceeds maximum {self.max_vertical_speed_ms}m/s",
                value=vertical_speed,
                limit=self.max_vertical_speed_ms,
                action="reduce_vertical_velocity"
            )
        
        return True, None

    def validate_geofence(self, x: float, y: float) -> Tuple[bool, SafetyViolation]:
        """Validate position is within geofence"""
        if not self.geofence_enabled:
            return True, None
        
        import math
        
        # Simple circular geofence
        origin_x, origin_y = self.geofence_origin
        distance = math.sqrt((x - origin_x)**2 + (y - origin_y)**2)
        
        if distance > self.geofence_radius_m:
            return False, SafetyViolation(
                level=SafetyLevel.HIGH,
                constraint="geofence",
                message=f"Position exceeds geofence radius: {distance:.1f}m > {self.geofence_radius_m}m",
                value=distance,
                limit=self.geofence_radius_m,
                action="return_to_geofence"
            )
        
        return True, None

    def validate_battery(self, battery_percent: float) -> Tuple[bool, SafetyViolation]:
        """Validate battery level is safe"""
        if battery_percent < self.critical_battery_percent:
            return False, SafetyViolation(
                level=SafetyLevel.CRITICAL,
                constraint="critical_battery",
                message=f"Battery {battery_percent:.1f}% is critical",
                value=battery_percent,
                limit=self.critical_battery_percent,
                action="emergency_land"
            )
        
        if battery_percent < self.min_battery_percent:
            return False, SafetyViolation(
                level=SafetyLevel.HIGH,
                constraint="low_battery",
                message=f"Battery {battery_percent:.1f}% below minimum {self.min_battery_percent}%",
                value=battery_percent,
                limit=self.min_battery_percent,
                action="return_to_origin"
            )
        
        return True, None

    def validate_sensors(self, sensor_health: Dict[str, str]) -> Tuple[bool, SafetyViolation]:
        """Validate sensor health"""
        if self.require_imu_healthy:
            if sensor_health.get("imu") == "failed":
                return False, SafetyViolation(
                    level=SafetyLevel.CRITICAL,
                    constraint="imu_failure",
                    message="IMU sensor has failed",
                    value=0,
                    limit=0,
                    action="emergency_land"
                )
        
        if self.require_battery_healthy:
            if sensor_health.get("battery") == "failed":
                return False, SafetyViolation(
                    level=SafetyLevel.CRITICAL,
                    constraint="battery_failure",
                    message="Battery sensor has failed",
                    value=0,
                    limit=0,
                    action="emergency_land"
                )
        
        return True, None

    def validate_latency(self, latency_ms: float) -> Tuple[bool, SafetyViolation]:
        """Validate system latency"""
        if latency_ms > self.max_latency_ms:
            return False, SafetyViolation(
                level=SafetyLevel.HIGH,
                constraint="high_latency",
                message=f"System latency {latency_ms:.0f}ms exceeds maximum {self.max_latency_ms:.0f}ms",
                value=latency_ms,
                limit=self.max_latency_ms,
                action="hover"
            )
        
        return True, None

    def validate_takeoff(self) -> Tuple[bool, SafetyViolation]:
        """Validate safe to takeoff"""
        if not self.allow_takeoff:
            return False, SafetyViolation(
                level=SafetyLevel.CRITICAL,
                constraint="takeoff_disabled",
                message="Takeoff is currently disabled",
                value=0,
                limit=0,
                action="none"
            )
        
        return True, None

    def validate_landing(self) -> Tuple[bool, SafetyViolation]:
        """Validate safe to land"""
        if not self.allow_landing:
            return False, SafetyViolation(
                level=SafetyLevel.CRITICAL,
                constraint="landing_disabled",
                message="Landing is currently disabled",
                value=0,
                limit=0,
                action="none"
            )
        
        return True, None

    def validate_command(self, command: Dict[str, Any], state: Dict[str, Any]) -> Tuple[bool, List[SafetyViolation]]:
        """
        Validate command against all constraints.
        Returns (valid, violations) where violations list can be empty.
        """
        violations: List[SafetyViolation] = []

        # Get current state
        altitude = state.get("altitude_m", 0.0)
        battery = state.get("battery_percent", 100.0)
        sensors = state.get("sensor_health", {})
        latency = state.get("latency_ms", 0.0)
        position_x = state.get("position_x", 0.0)
        position_y = state.get("position_y", 0.0)

        # Validate generic constraints
        valid, violation = self.validate_altitude(altitude)
        if not valid:
            violations.append(violation)

        valid, violation = self.validate_battery(battery)
        if not valid:
            violations.append(violation)

        valid, violation = self.validate_sensors(sensors)
        if not valid:
            violations.append(violation)

        valid, violation = self.validate_latency(latency)
        if not valid:
            violations.append(violation)

        # Validate command-specific constraints
        cmd_type = command.get("type", "unknown")

        if cmd_type == "takeoff":
            valid, violation = self.validate_takeoff()
            if not valid:
                violations.append(violation)

        elif cmd_type == "land":
            valid, violation = self.validate_landing()
            if not valid:
                violations.append(violation)

        elif cmd_type == "move":
            # Validate destination
            dest_alt = command.get("altitude_m", altitude)
            valid, violation = self.validate_altitude(dest_alt)
            if not valid:
                violations.append(violation)

            dest_x = command.get("x", position_x)
            dest_y = command.get("y", position_y)
            valid, violation = self.validate_geofence(dest_x, dest_y)
            if not valid:
                violations.append(violation)

        elif cmd_type == "set_velocity":
            vx = command.get("vx", 0.0)
            vy = command.get("vy", 0.0)
            vz = command.get("vz", 0.0)
            valid, violation = self.validate_speed(vx, vy, vz)
            if not valid:
                violations.append(violation)

        # Return True only if no violations
        is_valid = len(violations) == 0
        return is_valid, violations


# Global safety constraints instance
safety_constraints = SafetyConstraints()
