"""
Real-time telemetry service for drone monitoring.

Streams live telemetry data from hardware through WebSockets to frontend.
Only provides data when hardware is actually connected.

Telemetry Updates:
- Battery %, voltage, current
- Altitude, speed, position (local)
- Heading, attitude (pitch/roll/yaw)
- Armed state, flight mode
- Sensor health status
- CPU temperature, latency
"""

import asyncio
import logging
from typing import Dict, Any, Optional, List, Callable, Set
from datetime import datetime, timedelta
from dataclasses import dataclass, asdict
from enum import Enum

from hardware.interface import hardware_manager, SensorStatus
from config.settings import settings

logger = logging.getLogger(__name__)


@dataclass
class TelemetryFrame:
    """Single frame of telemetry data"""
    timestamp: str
    connected: bool
    
    # Position & Motion
    altitude_m: float = 0.0
    relative_altitude_m: float = 0.0
    latitude: float = 0.0
    longitude: float = 0.0
    speed_ms: float = 0.0
    heading_deg: float = 0.0
    
    # Battery
    battery_percent: float = 0.0
    battery_voltage_v: float = 0.0
    battery_current_a: float = 0.0
    
    # IMU
    accel_x: float = 0.0
    accel_y: float = 0.0
    accel_z: float = 0.0
    gyro_x: float = 0.0
    gyro_y: float = 0.0
    gyro_z: float = 0.0
    
    # Attitude
    pitch_rad: float = 0.0
    roll_rad: float = 0.0
    yaw_rad: float = 0.0
    
    # Status
    armed: bool = False
    flight_mode: str = "unknown"
    in_air: bool = False
    
    # Health
    imu_health: str = "not_available"
    battery_health: str = "unknown"
    sensor_health: Dict[str, str] = None
    
    # System
    cpu_temp_c: float = 0.0
    latency_ms: float = 0.0


class TelemetryService:
    """
    Real-time telemetry aggregation and streaming service.
    
    Features:
    - Collects data from hardware interface
    - Buffers recent telemetry
    - Streams to WebSocket subscribers
    - Detects anomalies and triggers alerts
    - NO fake data - only streams when hardware connected
    """

    def __init__(self, update_rate_hz: int = None):
        """Initialize telemetry service"""
        self._update_rate_hz = update_rate_hz or (settings.telemetry_update_rate if hasattr(settings, 'telemetry_update_rate') else 10)
        self._update_interval = 1.0 / self._update_rate_hz
        self._running = False
        self._task: Optional[asyncio.Task] = None
        
        # Telemetry buffer
        self._current_frame: Optional[TelemetryFrame] = None
        self._frame_buffer: List[TelemetryFrame] = []
        self._buffer_size = settings.telemetry_buffer_size if hasattr(settings, 'telemetry_buffer_size') else 100
        
        # Subscriptions
        self._subscribers: Set[Callable] = set()
        self._subscriber_lock = asyncio.Lock()
        
        # Statistics
        self._frames_collected = 0
        self._last_update_time = datetime.utcnow()
        self._last_battery_percent = 100.0
        
        # Anomaly detection
        self._anomaly_callbacks: List[Callable] = []

    async def start(self) -> None:
        """Start telemetry service"""
        if self._running:
            logger.warning("Telemetry service already running")
            return

        logger.info("Starting telemetry service...")
        self._running = True
        self._task = asyncio.create_task(self._telemetry_loop())
        logger.info("✓ Telemetry service started")

    async def stop(self) -> None:
        """Stop telemetry service"""
        if not self._running:
            return

        logger.info("Stopping telemetry service...")
        self._running = False

        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

        logger.info("✓ Telemetry service stopped")

    async def subscribe(self, callback: Callable) -> None:
        """
        Subscribe to telemetry updates.
        Callback will be called with TelemetryFrame when data available.
        """
        async with self._subscriber_lock:
            self._subscribers.add(callback)
            logger.debug(f"Telemetry subscriber added (total: {len(self._subscribers)})")

    async def unsubscribe(self, callback: Callable) -> None:
        """Unsubscribe from telemetry updates"""
        async with self._subscriber_lock:
            self._subscribers.discard(callback)
            logger.debug(f"Telemetry subscriber removed (total: {len(self._subscribers)})")

    async def register_anomaly_callback(self, callback: Callable) -> None:
        """Register callback for anomaly detection"""
        self._anomaly_callbacks.append(callback)

    async def get_latest(self) -> Optional[TelemetryFrame]:
        """Get latest telemetry frame"""
        return self._current_frame

    async def get_buffer(self) -> List[TelemetryFrame]:
        """Get buffered telemetry history"""
        return self._frame_buffer.copy()

    async def _telemetry_loop(self) -> None:
        """Main telemetry collection loop"""
        try:
            while self._running:
                try:
                    # Get hardware interface
                    interface = await hardware_manager.get_interface()
                    
                    if not interface:
                        logger.warning("No hardware interface available")
                        await asyncio.sleep(self._update_interval)
                        continue

                    # Check connection
                    is_connected = await interface.is_connected()

                    if is_connected:
                        # Collect real telemetry from hardware
                        frame = await self._collect_telemetry(interface)
                    else:
                        # Hardware disconnected - send disconnect frame
                        frame = self._create_disconnected_frame()

                    # Update current frame
                    self._current_frame = frame

                    # Add to buffer
                    self._frame_buffer.append(frame)
                    if len(self._frame_buffer) > self._buffer_size:
                        self._frame_buffer.pop(0)

                    self._frames_collected += 1

                    # Check for anomalies
                    await self._check_anomalies(frame)

                    # Broadcast to subscribers
                    await self._broadcast_frame(frame)

                    # Update timing
                    self._last_update_time = datetime.utcnow()

                    # Sleep for update interval
                    await asyncio.sleep(self._update_interval)

                except Exception as e:
                    logger.error(f"Error in telemetry loop: {e}")
                    await asyncio.sleep(self._update_interval)

        except asyncio.CancelledError:
            logger.info("Telemetry loop cancelled")
        except Exception as e:
            logger.error(f"Fatal error in telemetry loop: {e}")
            self._running = False

    async def _collect_telemetry(self, interface) -> TelemetryFrame:
        """Collect real telemetry from hardware interface"""
        try:
            hw_telemetry = await interface.get_telemetry()
            sensor_health = await interface.get_sensor_health()

            # Extract data from hardware telemetry
            position = hw_telemetry.get("position", {})
            imu = hw_telemetry.get("imu", {})
            battery = hw_telemetry.get("battery", {})
            attitude = hw_telemetry.get("attitude", {})

            # Calculate speed (simplified - would normally come from hardware)
            speed_ms = 0.0
            if imu:
                # Calculate from acceleration (very rough)
                accel_total = (
                    imu.get("acceleration_x_mss", 0) ** 2 +
                    imu.get("acceleration_y_mss", 0) ** 2
                ) ** 0.5
                speed_ms = min(accel_total, 50.0)  # Cap at 50 m/s

            # Calculate heading from attitude
            heading_deg = 0.0
            if attitude and attitude.get("yaw_rad"):
                import math
                heading_deg = math.degrees(attitude["yaw_rad"]) % 360

            # Create frame
            frame = TelemetryFrame(
                timestamp=datetime.utcnow().isoformat(),
                connected=True,
                
                # Position
                altitude_m=position.get("absolute_altitude_m", 0.0),
                relative_altitude_m=position.get("relative_altitude_m", 0.0),
                latitude=position.get("latitude", 0.0),
                longitude=position.get("longitude", 0.0),
                speed_ms=speed_ms,
                heading_deg=heading_deg,
                
                # Battery
                battery_percent=battery.get("remaining_percent", 0.0),
                battery_voltage_v=battery.get("voltage_v", 0.0),
                battery_current_a=battery.get("current_a", 0.0),
                
                # IMU
                accel_x=imu.get("acceleration_x_mss", 0.0),
                accel_y=imu.get("acceleration_y_mss", 0.0),
                accel_z=imu.get("acceleration_z_mss", 0.0),
                gyro_x=imu.get("angular_velocity_x_rads", 0.0),
                gyro_y=imu.get("angular_velocity_y_rads", 0.0),
                gyro_z=imu.get("angular_velocity_z_rads", 0.0),
                
                # Attitude
                pitch_rad=attitude.get("pitch_rad", 0.0),
                roll_rad=attitude.get("roll_rad", 0.0),
                yaw_rad=attitude.get("yaw_rad", 0.0),
                
                # Status
                armed=hw_telemetry.get("armed", False),
                flight_mode=hw_telemetry.get("flight_mode", "unknown"),
                in_air=hw_telemetry.get("in_air", False),
                
                # Health
                imu_health=sensor_health.get("imu", SensorStatus.NOT_AVAILABLE).value,
                battery_health=battery.get("health", "unknown"),
                sensor_health={k: v.value for k, v in sensor_health.items()},
                
                # System
                cpu_temp_c=imu.get("temperature_c", 0.0),
                latency_ms=self._calculate_latency(),
            )

            self._last_battery_percent = frame.battery_percent
            return frame

        except Exception as e:
            logger.error(f"Error collecting telemetry: {e}")
            return self._create_error_frame(str(e))

    def _create_disconnected_frame(self) -> TelemetryFrame:
        """Create frame when hardware disconnected"""
        return TelemetryFrame(
            timestamp=datetime.utcnow().isoformat(),
            connected=False,
        )

    def _create_error_frame(self, error: str) -> TelemetryFrame:
        """Create frame with error"""
        return TelemetryFrame(
            timestamp=datetime.utcnow().isoformat(),
            connected=False,
        )

    def _calculate_latency(self) -> float:
        """Calculate system latency in ms"""
        try:
            age = datetime.utcnow() - self._last_update_time
            return age.total_seconds() * 1000
        except:
            return 0.0

    async def _check_anomalies(self, frame: TelemetryFrame) -> None:
        """Detect anomalies and trigger callbacks"""
        if not frame.connected:
            return

        try:
            anomalies = []

            # Low battery alert
            if frame.battery_percent < 20 and self._last_battery_percent >= 20:
                anomalies.append({
                    "type": "low_battery",
                    "severity": "warning",
                    "value": frame.battery_percent,
                    "threshold": 20,
                })

            # Critical battery
            if frame.battery_percent < 10:
                anomalies.append({
                    "type": "critical_battery",
                    "severity": "critical",
                    "value": frame.battery_percent,
                    "threshold": 10,
                })

            # IMU failure
            if frame.imu_health == "failed":
                anomalies.append({
                    "type": "imu_failure",
                    "severity": "critical",
                })

            # High temperature
            if frame.cpu_temp_c > 80:
                anomalies.append({
                    "type": "high_temperature",
                    "severity": "warning",
                    "value": frame.cpu_temp_c,
                })

            # High latency
            if frame.latency_ms > 500:
                anomalies.append({
                    "type": "high_latency",
                    "severity": "warning",
                    "value": frame.latency_ms,
                })

            # Trigger callbacks
            for anomaly in anomalies:
                for callback in self._anomaly_callbacks:
                    try:
                        await callback(anomaly)
                    except Exception as e:
                        logger.error(f"Error in anomaly callback: {e}")

        except Exception as e:
            logger.error(f"Error checking anomalies: {e}")

    async def _broadcast_frame(self, frame: TelemetryFrame) -> None:
        """Broadcast frame to all subscribers"""
        async with self._subscriber_lock:
            subscribers = self._subscribers.copy()

        for subscriber in subscribers:
            try:
                if asyncio.iscoroutinefunction(subscriber):
                    await subscriber(frame)
                else:
                    subscriber(frame)
            except Exception as e:
                logger.error(f"Error broadcasting to subscriber: {e}")

    def get_statistics(self) -> Dict[str, Any]:
        """Get telemetry service statistics"""
        return {
            "running": self._running,
            "update_rate_hz": self._update_rate_hz,
            "frames_collected": self._frames_collected,
            "buffer_size": len(self._frame_buffer),
            "subscribers": len(self._subscribers),
        }


# Global telemetry service instance
telemetry_service = TelemetryService()
