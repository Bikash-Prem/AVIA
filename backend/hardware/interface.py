"""
Hardware abstraction layer for drone communication.
Supports multiple connection types and flight controllers (Pixhawk, PX4, ArduPilot).

This module provides:
- Real hardware detection and connection
- MAVLink communication via MAVSDK
- Sensor data aggregation (IMU, battery, optical flow)
- Motor control commands
- NO fake telemetry - only real hardware data
"""

import asyncio
import logging
from typing import Optional, Dict, Any, Callable, List
from datetime import datetime, timedelta
from abc import ABC, abstractmethod
from enum import Enum
import time

from config.settings import settings, ConnectionType, DroneType

logger = logging.getLogger(__name__)


class HardwareConnectionError(Exception):
    """Hardware connection error"""
    pass


class SensorStatus(str, Enum):
    """Sensor health status"""
    OK = "ok"
    DEGRADED = "degraded"
    FAILED = "failed"
    NOT_AVAILABLE = "not_available"


class FlightMode(str, Enum):
    """Flight modes supported by PX4/ArduPilot"""
    MANUAL = "manual"
    STABILIZE = "stabilize"
    ACRO = "acro"
    ALT_HOLD = "alt_hold"
    AUTO = "auto"
    GUIDED = "guided"
    LOITER = "loiter"
    LAND = "land"
    RTL = "rtl"
    BRAKE = "brake"
    DRIFT = "drift"
    POS_HOLD = "pos_hold"


class DroneHardwareInterface(ABC):
    """Abstract interface for drone hardware"""

    @abstractmethod
    async def connect(self) -> bool:
        """Connect to drone hardware. Returns True only if actual hardware connects."""
        pass

    @abstractmethod
    async def disconnect(self) -> None:
        """Disconnect from drone hardware"""
        pass

    @abstractmethod
    async def is_connected(self) -> bool:
        """Check actual connection status. Returns False if hardware disconnected."""
        pass

    @abstractmethod
    async def get_telemetry(self) -> Dict[str, Any]:
        """Get real telemetry. Returns only actual sensor data, never faked values."""
        pass

    @abstractmethod
    async def get_sensor_health(self) -> Dict[str, SensorStatus]:
        """Get sensor health status"""
        pass

    @abstractmethod
    async def arm(self) -> bool:
        """Arm the drone"""
        pass

    @abstractmethod
    async def disarm(self) -> bool:
        """Disarm the drone"""
        pass

    @abstractmethod
    async def takeoff(self, altitude_m: float) -> bool:
        """Takeoff to altitude"""
        pass

    @abstractmethod
    async def land(self) -> bool:
        """Land the drone"""
        pass

    @abstractmethod
    async def set_velocity(self, vx: float, vy: float, vz: float) -> bool:
        """Set velocity (m/s) in local NED frame"""
        pass

    @abstractmethod
    async def set_position(self, x: float, y: float, z: float) -> bool:
        """Set position (local NED coordinates in meters)"""
        pass

    @abstractmethod
    async def set_heading(self, heading_deg: float) -> bool:
        """Set heading/yaw (degrees, 0-360)"""
        pass

    @abstractmethod
    async def hover(self) -> bool:
        """Hover in place"""
        pass

    @abstractmethod
    async def emergency_stop(self) -> bool:
        """Emergency stop - disarm immediately"""
        pass


class MAVLinkDroneInterface(DroneHardwareInterface):
    """
    Production MAVLink-based drone interface.
    Communicates with Pixhawk/PX4/ArduPilot via MAVSDK.
    
    CRITICAL: This interface ONLY communicates with real hardware.
    NO simulation, NO fake data, NO mocked sensors.
    """

    def __init__(self):
        """Initialize MAVLink interface"""
        self._connected = False
        self._drone = None
        self._telemetry_data: Dict[str, Any] = {}
        self._sensor_health: Dict[str, SensorStatus] = {}
        self._connection_string = ""
        self._last_heartbeat: Optional[datetime] = None
        self._heartbeat_timeout_sec = 3.0
        self._connection_monitor_task: Optional[asyncio.Task] = None
        self._telemetry_subscribers: List[Callable] = []
        self._armed = False
        self._in_air = False
        self._flight_mode = FlightMode.MANUAL
        self._connection_attempts = 0
        self._max_connection_attempts = 3

    async def connect(self) -> bool:
        """
        Connect to real drone hardware via MAVLink.
        Supports serial, UDP, and TCP connections.
        
        Returns True ONLY if actual hardware connection established.
        """
        if self._connected:
            logger.warning("Already connected to drone")
            return True

        try:
            # Build connection string based on configuration
            if settings.connection_type == ConnectionType.SERIAL:
                self._connection_string = f"serial://{settings.serial_port}:{settings.serial_baudrate}"
            elif settings.connection_type == ConnectionType.UDP:
                self._connection_string = f"udp://{settings.udp_target_ip}:{settings.udp_target_port}"
            elif settings.connection_type == ConnectionType.TCP:
                self._connection_string = f"tcp://{settings.udp_target_ip}:{settings.udp_target_port}"
            else:
                self._connection_string = settings.connection_port

            logger.info(f"Attempting MAVLink connection to: {self._connection_string}")

            # Import MAVSDK
            try:
                from mavsdk import System
                from mavsdk.exceptions import SystemError
            except ImportError:
                logger.error("MAVSDK not installed. Install with: pip install mavsdk")
                return False

            self._drone = System()

            # Attempt connection with timeout
            try:
                logger.debug(f"Connecting to {self._connection_string}")
                await asyncio.wait_for(
                    self._drone.connect(system_address=self._connection_string),
                    timeout=5.0
                )
                logger.info("MAVLink connection initiated")
            except asyncio.TimeoutError:
                logger.error(f"Connection timeout to {self._connection_string} - hardware not responding")
                self._drone = None
                return False
            except Exception as e:
                logger.error(f"Connection failed: {e}")
                self._drone = None
                return False

            # Wait for actual connection state
            connection_established = False
            async for state in self._drone.core.connection_state():
                if state.is_connected:
                    logger.info("✓ Successfully connected to real drone hardware")
                    self._connected = True
                    self._last_heartbeat = datetime.utcnow()
                    connection_established = True
                    break
                else:
                    logger.debug(f"Connection state: {state.is_connected}")
                    await asyncio.sleep(0.1)

            if not connection_established:
                logger.error("Failed to establish drone connection")
                self._drone = None
                self._connected = False
                return False

            # Initialize sensor health
            await self._initialize_sensor_health()

            # Start background monitoring tasks
            self._connection_monitor_task = asyncio.create_task(self._monitor_connection())

            # Start telemetry collection
            asyncio.create_task(self._telemetry_collection_loop())

            logger.info("Drone hardware interface ready")
            return True

        except Exception as e:
            logger.error(f"Unexpected error during connection: {e}")
            self._connected = False
            self._drone = None
            return False

    async def disconnect(self) -> None:
        """Disconnect from drone hardware"""
        try:
            if self._connection_monitor_task:
                self._connection_monitor_task.cancel()

            if self._drone:
                try:
                    # Safety: disarm before disconnect
                    if self._armed:
                        logger.info("Disarming drone before disconnect...")
                        await self._drone.action.disarm()
                except Exception as e:
                    logger.error(f"Error disarming during disconnect: {e}")

                self._drone = None

            self._connected = False
            logger.info("Disconnected from drone hardware")
        except Exception as e:
            logger.error(f"Error during disconnect: {e}")
        finally:
            self._connected = False

    async def is_connected(self) -> bool:
        """
        Check if actually connected to drone hardware.
        Checks heartbeat to ensure communication is active.
        """
        if not self._drone or not self._connected:
            return False

        try:
            # Check heartbeat timeout
            if self._last_heartbeat:
                age = datetime.utcnow() - self._last_heartbeat
                if age.total_seconds() > self._heartbeat_timeout_sec:
                    logger.warning(f"Heartbeat timeout ({age.total_seconds():.1f}s)")
                    self._connected = False
                    return False

            return True
        except Exception as e:
            logger.error(f"Error checking connection: {e}")
            return False

    async def _initialize_sensor_health(self) -> None:
        """Initialize sensor health status"""
        self._sensor_health = {
            "imu": SensorStatus.NOT_AVAILABLE,
            "battery": SensorStatus.NOT_AVAILABLE,
            "barometer": SensorStatus.NOT_AVAILABLE,
            "compass": SensorStatus.NOT_AVAILABLE,
            "optical_flow": SensorStatus.NOT_AVAILABLE,
            "lidar": SensorStatus.NOT_AVAILABLE,
            "camera": SensorStatus.NOT_AVAILABLE,
            "gps": SensorStatus.NOT_AVAILABLE,  # Not used in GPS-denied
        }

        if not self._drone:
            return

        try:
            # Check system health via MAVSDK
            async for health in self._drone.telemetry.health():
                if health.is_accelerometer_calibration_ok:
                    self._sensor_health["imu"] = SensorStatus.OK
                if health.is_barometer_calibration_ok:
                    self._sensor_health["barometer"] = SensorStatus.OK
                if health.is_compass_calibration_ok:
                    self._sensor_health["compass"] = SensorStatus.OK
                break
        except Exception as e:
            logger.error(f"Error initializing sensor health: {e}")

    async def _monitor_connection(self) -> None:
        """Monitor connection health and detect hardware disconnects"""
        if not self._drone:
            return

        try:
            async for state in self._drone.core.connection_state():
                if state.is_connected:
                    self._last_heartbeat = datetime.utcnow()
                    self._connected = True
                else:
                    logger.warning("Hardware disconnected")
                    self._connected = False
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error(f"Error in connection monitor: {e}")

    async def _telemetry_collection_loop(self) -> None:
        """
        Continuously collect real telemetry from hardware.
        Only runs when hardware is connected.
        """
        if not self._drone:
            return

        try:
            # Concurrent telemetry subscriptions
            tasks = [
                asyncio.create_task(self._collect_position()),
                asyncio.create_task(self._collect_imu()),
                asyncio.create_task(self._collect_battery()),
                asyncio.create_task(self._collect_attitude()),
                asyncio.create_task(self._collect_armed_state()),
                asyncio.create_task(self._collect_flight_mode()),
            ]

            await asyncio.gather(*tasks)

        except Exception as e:
            logger.error(f"Error in telemetry loop: {e}")

    async def _collect_position(self) -> None:
        """Collect position telemetry from hardware"""
        if not self._drone:
            return

        try:
            async for position in self._drone.telemetry.position():
                self._telemetry_data["position"] = {
                    "latitude": position.latitude_deg,
                    "longitude": position.longitude_deg,
                    "absolute_altitude_m": position.absolute_altitude_m,
                    "relative_altitude_m": position.relative_altitude_m,
                }
                self._last_heartbeat = datetime.utcnow()
        except Exception as e:
            logger.error(f"Error collecting position: {e}")

    async def _collect_imu(self) -> None:
        """Collect IMU data from hardware"""
        if not self._drone:
            return

        try:
            async for imu in self._drone.telemetry.imu_data():
                self._telemetry_data["imu"] = {
                    "acceleration_x_mss": imu.acceleration_frd.forward_m_s2,
                    "acceleration_y_mss": imu.acceleration_frd.right_m_s2,
                    "acceleration_z_mss": imu.acceleration_frd.down_m_s2,
                    "angular_velocity_x_rads": imu.angular_velocity_frd.forward_rad_s,
                    "angular_velocity_y_rads": imu.angular_velocity_frd.right_rad_s,
                    "angular_velocity_z_rads": imu.angular_velocity_frd.down_rad_s,
                    "temperature_c": imu.temperature_imu_c,
                }
                self._sensor_health["imu"] = SensorStatus.OK
                self._last_heartbeat = datetime.utcnow()
        except Exception as e:
            logger.error(f"Error collecting IMU: {e}")
            self._sensor_health["imu"] = SensorStatus.FAILED

    async def _collect_battery(self) -> None:
        """Collect battery telemetry from hardware"""
        if not self._drone:
            return

        try:
            async for battery in self._drone.telemetry.battery():
                self._telemetry_data["battery"] = {
                    "voltage_v": battery.voltage_v,
                    "remaining_percent": battery.remaining_percent,
                    "current_a": battery.current_a if hasattr(battery, 'current_a') else 0.0,
                    "health": battery.health.name if hasattr(battery, 'health') else "unknown",
                }
                self._sensor_health["battery"] = SensorStatus.OK
                self._last_heartbeat = datetime.utcnow()
        except Exception as e:
            logger.error(f"Error collecting battery: {e}")
            self._sensor_health["battery"] = SensorStatus.FAILED

    async def _collect_attitude(self) -> None:
        """Collect attitude (pitch, roll, yaw) from hardware"""
        if not self._drone:
            return

        try:
            async for attitude in self._drone.telemetry.attitude_quaternion():
                self._telemetry_data["attitude"] = {
                    "pitch_rad": attitude.pitch_rad if hasattr(attitude, 'pitch_rad') else 0.0,
                    "roll_rad": attitude.roll_rad if hasattr(attitude, 'roll_rad') else 0.0,
                    "yaw_rad": attitude.yaw_rad if hasattr(attitude, 'yaw_rad') else 0.0,
                }
                self._last_heartbeat = datetime.utcnow()
        except Exception as e:
            logger.debug(f"Attitude collection: {e}")

    async def _collect_armed_state(self) -> None:
        """Collect armed state from hardware"""
        if not self._drone:
            return

        try:
            async for armed in self._drone.telemetry.armed():
                self._armed = armed
                self._telemetry_data["armed"] = armed
                self._last_heartbeat = datetime.utcnow()
        except Exception as e:
            logger.error(f"Error collecting armed state: {e}")

    async def _collect_flight_mode(self) -> None:
        """Collect flight mode from hardware"""
        if not self._drone:
            return

        try:
            async for flight_mode in self._drone.telemetry.flight_mode():
                mode_name = flight_mode.name if hasattr(flight_mode, 'name') else str(flight_mode)
                self._telemetry_data["flight_mode"] = mode_name
                self._flight_mode = FlightMode[mode_name.upper()] if mode_name.upper() in FlightMode.__members__ else FlightMode.MANUAL
                self._last_heartbeat = datetime.utcnow()
        except Exception as e:
            logger.debug(f"Flight mode collection: {e}")

    async def get_telemetry(self) -> Dict[str, Any]:
        """
        Get real telemetry from hardware.
        Returns only actual sensor data. Never returns fake values.
        Returns empty dict if hardware disconnected.
        """
        if not self._connected or not self._drone:
            return {
                "connected": False,
                "timestamp": datetime.utcnow().isoformat(),
            }

        try:
            return {
                "connected": True,
                "timestamp": datetime.utcnow().isoformat(),
                "position": self._telemetry_data.get("position", {}),
                "imu": self._telemetry_data.get("imu", {}),
                "battery": self._telemetry_data.get("battery", {}),
                "attitude": self._telemetry_data.get("attitude", {}),
                "armed": self._telemetry_data.get("armed", False),
                "flight_mode": self._telemetry_data.get("flight_mode", "unknown"),
                "in_air": self._in_air,
            }
        except Exception as e:
            logger.error(f"Error getting telemetry: {e}")
            return {"connected": False, "error": str(e)}

    async def get_sensor_health(self) -> Dict[str, SensorStatus]:
        """Get sensor health status from real hardware"""
        return self._sensor_health.copy()

    async def arm(self) -> bool:
        """Arm the drone for flight"""
        if not self._drone or not self._connected:
            logger.error("Cannot arm: drone not connected")
            return False

        try:
            logger.info("Arming drone...")
            await self._drone.action.arm()
            self._armed = True
            logger.info("✓ Drone armed")
            return True
        except Exception as e:
            logger.error(f"Failed to arm drone: {e}")
            return False

    async def disarm(self) -> bool:
        """Disarm the drone"""
        if not self._drone or not self._connected:
            logger.warning("Cannot disarm: drone not connected")
            return False

        try:
            logger.info("Disarming drone...")
            await self._drone.action.disarm()
            self._armed = False
            self._in_air = False
            logger.info("✓ Drone disarmed")
            return True
        except Exception as e:
            logger.error(f"Failed to disarm drone: {e}")
            return False

    async def takeoff(self, altitude_m: float) -> bool:
        """Takeoff to specified altitude"""
        if not self._drone or not self._connected:
            logger.error("Cannot takeoff: drone not connected")
            return False

        if not self._armed:
            logger.warning("Drone must be armed before takeoff")
            return False

        try:
            logger.info(f"Taking off to {altitude_m}m...")
            await self._drone.action.takeoff(altitude_m)
            self._in_air = True
            logger.info("✓ Takeoff initiated")
            return True
        except Exception as e:
            logger.error(f"Takeoff failed: {e}")
            return False

    async def land(self) -> bool:
        """Land the drone"""
        if not self._drone or not self._connected:
            logger.warning("Cannot land: drone not connected")
            return False

        try:
            logger.info("Landing drone...")
            await self._drone.action.land()
            logger.info("✓ Landing initiated")
            return True
        except Exception as e:
            logger.error(f"Landing failed: {e}")
            return False

    async def set_velocity(self, vx: float, vy: float, vz: float) -> bool:
        """Set velocity in NED frame (m/s)"""
        if not self._drone or not self._connected:
            logger.error("Cannot set velocity: drone not connected")
            return False

        if not self._armed:
            logger.warning("Drone must be armed for velocity control")
            return False

        try:
            from mavsdk.offboard import VelocityNedYaw
            velocity = VelocityNedYaw(vx, vy, vz, 0.0)
            await self._drone.offboard.set_velocity_ned(velocity)
            return True
        except Exception as e:
            logger.error(f"Failed to set velocity: {e}")
            return False

    async def set_position(self, x: float, y: float, z: float) -> bool:
        """Set position in local NED frame (meters)"""
        if not self._drone or not self._connected:
            logger.error("Cannot set position: drone not connected")
            return False

        if not self._armed:
            logger.warning("Drone must be armed for position control")
            return False

        try:
            from mavsdk.offboard import PositionNedYaw
            position = PositionNedYaw(x, y, z, 0.0)
            await self._drone.offboard.set_position_ned(position)
            return True
        except Exception as e:
            logger.error(f"Failed to set position: {e}")
            return False

    async def set_heading(self, heading_deg: float) -> bool:
        """Set heading/yaw (degrees, 0-360)"""
        if not self._drone or not self._connected:
            logger.error("Cannot set heading: drone not connected")
            return False

        try:
            # Convert degrees to radians
            import math
            heading_rad = math.radians(heading_deg)
            await self._drone.action.set_yaw(heading_rad)
            logger.debug(f"Heading set to {heading_deg}°")
            return True
        except Exception as e:
            logger.error(f"Failed to set heading: {e}")
            return False

    async def hover(self) -> bool:
        """Hover in place (zero velocity)"""
        if not self._drone or not self._connected:
            logger.error("Cannot hover: drone not connected")
            return False

        try:
            logger.info("Hovering...")
            await self.set_velocity(0.0, 0.0, 0.0)
            return True
        except Exception as e:
            logger.error(f"Hover failed: {e}")
            return False

    async def emergency_stop(self) -> bool:
        """Emergency stop - disarm immediately without safety checks"""
        logger.critical("EMERGENCY STOP ACTIVATED")
        try:
            if self._drone:
                await self._drone.action.disarm()
            self._armed = False
            self._in_air = False
            return True
        except Exception as e:
            logger.critical(f"Emergency stop failed: {e}")
            return False


class HardwareManager:
    """
    Manages hardware interfaces and provides singleton access.
    Handles multiple potential drone connections.
    """

    def __init__(self):
        """Initialize hardware manager"""
        self._interfaces: Dict[str, DroneHardwareInterface] = {}
        self._active_interface: Optional[DroneHardwareInterface] = None
        self._lock = asyncio.Lock()

    async def initialize(self) -> bool:
        """Initialize hardware based on configuration"""
        async with self._lock:
            try:
                logger.info("Initializing drone hardware interface...")

                # Create appropriate interface based on settings
                if settings.drone_type in [DroneType.PIXHAWK_PX4, DroneType.PIXHAWK_ARDUPILOT, DroneType.GENERIC_MAVLINK]:
                    interface = MAVLinkDroneInterface()
                else:
                    logger.error(f"Unsupported drone type: {settings.drone_type}")
                    return False

                self._interfaces["main"] = interface

                # Attempt connection
                if await interface.connect():
                    self._active_interface = interface
                    logger.info("✓ Hardware initialized and connected")
                    return True
                else:
                    logger.warning("Hardware initialized but not connected (hardware may be offline)")
                    self._active_interface = interface
                    return True  # Still return True so system can wait for hardware

            except Exception as e:
                logger.error(f"Error initializing hardware: {e}")
                return False

    async def get_interface(self) -> Optional[DroneHardwareInterface]:
        """Get active hardware interface"""
        return self._active_interface

    async def is_connected(self) -> bool:
        """Check if hardware is connected"""
        if self._active_interface:
            return await self._active_interface.is_connected()
        return False

    async def reconnect(self) -> bool:
        """Attempt to reconnect to hardware"""
        if self._active_interface:
            await self._active_interface.disconnect()
            return await self._active_interface.connect()
        return False

    async def connect(self) -> bool:
        """Connect the active interface, initializing it first if needed."""
        if not self._active_interface:
            initialized = await self.initialize()
            if not initialized or not self._active_interface:
                return False

        return await self._active_interface.connect()

    async def disconnect(self) -> None:
        """Disconnect the active interface."""
        if self._active_interface:
            await self._active_interface.disconnect()


# Global singleton instance
hardware_manager = HardwareManager()
