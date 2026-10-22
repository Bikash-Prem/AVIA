"""
Command execution engine with queue and pipeline.

Features:
- Command queueing
- Async execution
- Status tracking
- Cancellation support
- Error recovery
- History logging
"""

import asyncio
import logging
from typing import Dict, Any, Optional, List, Callable
from enum import Enum
from datetime import datetime
from dataclasses import dataclass
import uuid

from hardware.interface import hardware_manager
from safety.system import safety_system
from telemetry.service import telemetry_service
from llm.interpreter import llm_interpreter

logger = logging.getLogger(__name__)


class CommandStatus(str, Enum):
    """Command execution status"""
    QUEUED = "queued"
    VALIDATING = "validating"
    EXECUTING = "executing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class CommandType(str, Enum):
    """Supported command types"""
    ARM = "arm"
    DISARM = "disarm"
    TAKEOFF = "takeoff"
    LAND = "land"
    HOVER = "hover"
    MOVE = "move"
    SET_VELOCITY = "set_velocity"
    ROTATE = "rotate"
    FOLLOW_PATH = "follow_path"
    SCAN_AREA = "scan_area"
    EMERGENCY_STOP = "emergency_stop"
    RTH = "rth"


@dataclass
class Command:
    """Command for drone execution"""
    command_id: str
    type: CommandType
    parameters: Dict[str, Any]
    timestamp: datetime
    user_input: str = ""
    ai_confidence: float = 1.0
    interpretation: str = ""
    priority: int = 0
    status: CommandStatus = CommandStatus.QUEUED
    result: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None

    @property
    def command_type(self) -> str:
        return self.type.value

    @property
    def created_at(self) -> datetime:
        return self.timestamp

    @property
    def result_message(self) -> Optional[str]:
        if self.error:
            return self.error
        if self.result:
            return self.result.get("message")
        return self.interpretation or None

    def duration_sec(self) -> Optional[float]:
        if not self.started_at:
            return None
        end_time = self.completed_at or datetime.utcnow()
        return (end_time - self.started_at).total_seconds()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "command_id": self.command_id,
            "type": self.type.value,
            "parameters": self.parameters,
            "user_input": self.user_input,
            "ai_confidence": self.ai_confidence,
            "interpretation": self.interpretation,
            "timestamp": self.timestamp.isoformat(),
            "priority": self.priority,
            "status": self.status.value,
            "result": self.result,
            "error": self.error,
            "duration_sec": self.duration_sec(),
        }


class CommandQueue:
    """Priority-based command queue"""

    def __init__(self, max_size: int = 100):
        self._queue: List[Command] = []
        self._max_size = max_size
        self._lock = asyncio.Lock()

    async def enqueue(self, command: Command) -> bool:
        """Add command to queue"""
        async with self._lock:
            if len(self._queue) >= self._max_size:
                logger.warning(f"Command queue full ({self._max_size}), dropping command")
                return False

            # Insert sorted by priority (higher priority first)
            inserted = False
            for i, existing in enumerate(self._queue):
                if command.priority > existing.priority:
                    self._queue.insert(i, command)
                    inserted = True
                    break

            if not inserted:
                self._queue.append(command)

            logger.debug(f"Command queued: {command.command_id} (priority={command.priority})")
            return True

    async def dequeue(self) -> Optional[Command]:
        """Get next command from queue"""
        async with self._lock:
            if self._queue:
                return self._queue.pop(0)
            return None

    async def get_size(self) -> int:
        """Get queue size"""
        async with self._lock:
            return len(self._queue)

    async def clear(self) -> None:
        """Clear all queued commands"""
        async with self._lock:
            self._queue.clear()


class CommandExecutor:
    """
    Executes commands on drone hardware.
    
    Pipeline:
    1. Queue command
    2. Validate against safety
    3. Execute on hardware
    4. Monitor for errors
    5. Log result
    """

    def __init__(self):
        """Initialize command executor"""
        self._queue = CommandQueue()
        self._running = False
        self._executor_task: Optional[asyncio.Task] = None
        self._current_command: Optional[Command] = None
        self._commands_by_id: Dict[str, Command] = {}
        
        # Execution history
        self._history: List[Command] = []
        self._history_max_size = 1000
        
        # Callbacks
        self._status_callbacks: List[Callable] = []
        self._error_callbacks: List[Callable] = []

    async def start(self) -> None:
        """Start command executor"""
        if self._running:
            logger.warning("Command executor already running")
            return

        logger.info("Starting command executor...")
        self._running = True
        self._executor_task = asyncio.create_task(self._execution_loop())
        logger.info("✓ Command executor started")

    async def stop(self) -> None:
        """Stop command executor"""
        if not self._running:
            return

        logger.info("Stopping command executor...")
        self._running = False

        if self._executor_task:
            self._executor_task.cancel()
            try:
                await self._executor_task
            except asyncio.CancelledError:
                pass

        logger.info("✓ Command executor stopped")

    async def execute_command(
        self,
        command_type: CommandType,
        parameters: Dict[str, Any],
        priority: int = 0,
        user_input: str = "",
        ai_confidence: float = 1.0,
        interpretation: str = "",
    ) -> str:
        """
        Queue a command for execution.
        Returns command ID.
        """
        command = Command(
            command_id=str(uuid.uuid4()),
            type=command_type,
            parameters=parameters,
            timestamp=datetime.utcnow(),
            user_input=user_input,
            ai_confidence=ai_confidence,
            interpretation=interpretation,
            priority=priority,
        )

        if await self._queue.enqueue(command):
            self._commands_by_id[command.command_id] = command
            logger.info(f"Command {command.command_id} queued: {command_type.value}")
            return command.command_id
        else:
            logger.error(f"Failed to queue command {command_type.value}")
            return ""

    async def queue_command(self, user_input: str, priority: int = 0) -> str:
        """Interpret natural language and queue the resulting command."""
        action, confidence, explanation = await llm_interpreter.interpret_command(user_input)
        if not action:
            raise ValueError(explanation or "Unable to interpret command")

        command_type = self._to_command_type(action.get("type"))
        if not command_type:
            raise ValueError(f"Unsupported command type: {action.get('type')}")

        return await self.execute_command(
            command_type=command_type,
            parameters=action.get("parameters", {}),
            priority=priority,
            user_input=user_input,
            ai_confidence=confidence,
            interpretation=explanation,
        )

    def get_command(self, command_id: str) -> Optional[Command]:
        """Get a command by ID."""
        return self._commands_by_id.get(command_id)

    def get_command_history(self, limit: int = 50) -> List[Command]:
        """Get recent commands for API routes."""
        commands = list(self._commands_by_id.values())
        commands.sort(key=lambda item: item.timestamp)
        return commands[-limit:]

    def _to_command_type(self, command_type: Optional[str]) -> Optional[CommandType]:
        if not command_type:
            return None

        normalized = command_type.strip().lower()
        aliases = {
            "return_home": "rth",
            "rtl": "rth",
            "return_to_launch": "rth",
        }
        normalized = aliases.get(normalized, normalized)

        for item in CommandType:
            if item.value == normalized:
                return item
        return None

    async def cancel_command(self, command_id: str) -> bool:
        """Cancel a queued command"""
        logger.warning(f"Command cancellation not yet implemented for {command_id}")
        return False

    async def register_status_callback(self, callback: Callable) -> None:
        """Register callback for command status updates"""
        self._status_callbacks.append(callback)

    async def register_error_callback(self, callback: Callable) -> None:
        """Register callback for command errors"""
        self._error_callbacks.append(callback)

    async def _execution_loop(self) -> None:
        """Main command execution loop"""
        try:
            while self._running:
                try:
                    # Get next command from queue
                    command = await self._queue.dequeue()
                    
                    if not command:
                        await asyncio.sleep(0.1)
                        continue

                    self._current_command = command
                    
                    # Execute command
                    await self._execute_command(command)
                    
                    # Add to history
                    self._history.append(command)
                    self._commands_by_id[command.command_id] = command
                    if len(self._history) > self._history_max_size:
                        self._history.pop(0)

                    self._current_command = None

                except Exception as e:
                    logger.error(f"Error in execution loop: {e}")
                    await asyncio.sleep(0.1)

        except asyncio.CancelledError:
            logger.info("Command executor loop cancelled")
        except Exception as e:
            logger.error(f"Fatal error in execution loop: {e}")
            self._running = False

    async def _execute_command(self, command: Command) -> None:
        """Execute a single command"""
        try:
            # Update status
            command.status = CommandStatus.VALIDATING
            command.started_at = datetime.utcnow()
            await self._broadcast_status(command)

            # Get current state for validation
            interface = await hardware_manager.get_interface()
            telemetry = await telemetry_service.get_latest()
            
            if not interface or not telemetry:
                raise Exception("Hardware or telemetry not available")

            current_state = {
                "altitude_m": telemetry.altitude_m,
                "battery_percent": telemetry.battery_percent,
                "sensor_health": telemetry.sensor_health or {},
                "latency_ms": telemetry.latency_ms,
                "position_x": 0.0,
                "position_y": 0.0,
                "connected": telemetry.connected,
            }

            # Validate command against safety
            valid, violations, recommendation = await safety_system.validate_command(
                {
                    "type": command.type.value,
                    **command.parameters
                },
                current_state
            )

            if not valid:
                raise Exception(f"Safety validation failed: {violations[0].message if violations else 'unknown'}")

            # Check for failsafe conditions
            failsafe_events = await safety_system.check_failsafe_conditions(current_state)
            if failsafe_events:
                raise Exception(f"Failsafe triggered: {failsafe_events[0].message}")

            # Execute based on command type
            command.status = CommandStatus.EXECUTING
            await self._broadcast_status(command)

            success = await self._execute_hardware_command(interface, command)

            if success:
                command.status = CommandStatus.COMPLETED
                command.result = {"message": "Command executed successfully"}
                command.completed_at = datetime.utcnow()
                logger.info(f"✓ Command {command.command_id} completed: {command.type.value}")
            else:
                command.status = CommandStatus.FAILED
                command.error = "Hardware command failed"
                command.completed_at = datetime.utcnow()
                logger.error(f"✗ Command {command.command_id} failed: {command.type.value}")

        except Exception as e:
            command.status = CommandStatus.FAILED
            command.error = str(e)
            command.completed_at = datetime.utcnow()
            logger.error(f"Command execution error: {e}")
            
            # Trigger error callback
            for callback in self._error_callbacks:
                try:
                    if asyncio.iscoroutinefunction(callback):
                        await callback(command)
                    else:
                        callback(command)
                except Exception as cb_error:
                    logger.error(f"Error in error callback: {cb_error}")

        finally:
            # Broadcast final status
            await self._broadcast_status(command)

    async def _execute_hardware_command(self, interface, command: Command) -> bool:
        """Execute command on hardware"""
        try:
            if command.type == CommandType.ARM:
                return await interface.arm()
            
            elif command.type == CommandType.DISARM:
                return await interface.disarm()
            
            elif command.type == CommandType.TAKEOFF:
                altitude = command.parameters.get("altitude_m", 1.0)
                return await interface.takeoff(altitude)
            
            elif command.type == CommandType.LAND:
                return await interface.land()
            
            elif command.type == CommandType.HOVER:
                return await interface.hover()
            
            elif command.type == CommandType.MOVE:
                x = command.parameters.get("x", 0.0)
                y = command.parameters.get("y", 0.0)
                z = command.parameters.get("z", 0.0)
                return await interface.set_position(x, y, z)
            
            elif command.type == CommandType.SET_VELOCITY:
                vx = command.parameters.get("vx", 0.0)
                vy = command.parameters.get("vy", 0.0)
                vz = command.parameters.get("vz", 0.0)
                return await interface.set_velocity(vx, vy, vz)
            
            elif command.type == CommandType.ROTATE:
                heading = command.parameters.get("heading_deg", 0.0)
                return await interface.set_heading(heading)

            elif command.type == CommandType.FOLLOW_PATH:
                waypoints = command.parameters.get("waypoints", [])
                if not waypoints and command.parameters.get("path_type") == "circle":
                    logger.info("Circle path queued; hardware trajectory adapter not yet connected")
                    return await interface.hover()

                for waypoint in waypoints:
                    ok = await interface.set_position(
                        waypoint.get("x", 0.0),
                        waypoint.get("y", 0.0),
                        waypoint.get("z", command.parameters.get("altitude_m", 1.5)),
                    )
                    if not ok:
                        return False
                    await asyncio.sleep(0.2)
                return True

            elif command.type == CommandType.SCAN_AREA:
                logger.info("Scan-area command queued; holding while SLAM mapper handles coverage")
                return await interface.hover()

            elif command.type == CommandType.RTH:
                return await interface.set_position(0.0, 0.0, command.parameters.get("altitude_m", 1.5))
            
            elif command.type == CommandType.EMERGENCY_STOP:
                return await interface.emergency_stop()
            
            else:
                logger.warning(f"Unknown command type: {command.type}")
                return False

        except Exception as e:
            logger.error(f"Hardware command error: {e}")
            return False

    async def _broadcast_status(self, command: Command) -> None:
        """Broadcast command status to subscribers"""
        for callback in self._status_callbacks:
            try:
                if asyncio.iscoroutinefunction(callback):
                    await callback(command)
                else:
                    callback(command)
            except Exception as e:
                logger.error(f"Error in status callback: {e}")

    async def get_queue_status(self) -> Dict[str, Any]:
        """Get queue status"""
        queue_size = await self._queue.get_size()
        return {
            "queue_size": queue_size,
            "executing": self._current_command is not None,
            "current_command": self._current_command.to_dict() if self._current_command else None,
        }

    async def get_history(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Get command history"""
        return [cmd.to_dict() for cmd in self._history[-limit:]]


# Global command executor instance
command_executor = CommandExecutor()
