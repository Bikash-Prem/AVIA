"""
Navigation and SLAM (Simultaneous Localization and Mapping) manager.

For GPS-denied autonomous flight:
- Visual SLAM tracking
- Local coordinate mapping
- Occupancy grid (obstacle map)
- Trajectory recording
- Return-to-origin calculation
"""

import asyncio
import logging
from typing import Dict, Any, List, Optional, Tuple
from datetime import datetime
from dataclasses import dataclass
import math

logger = logging.getLogger(__name__)


@dataclass
class LocalPosition:
    """Position in local NED (North-East-Down) frame"""
    x: float  # meters (North)
    y: float  # meters (East)
    z: float  # meters (Down/altitude)
    timestamp: datetime

    def distance_to(self, other: 'LocalPosition') -> float:
        """Calculate Euclidean distance"""
        return math.sqrt((self.x - other.x)**2 + (self.y - other.y)**2 + (self.z - other.z)**2)


@dataclass
class MapCell:
    """Occupancy grid cell"""
    x: int
    y: int
    confidence: float  # 0.0-1.0 occupancy probability
    last_update: datetime


class SLAMTracker:
    """
    SLAM (Visual Odometry + Mapping) tracker.
    
    Maintains:
    - Current position estimate
    - Occupancy grid
    - Explored area map
    - Drone trajectory
    - Return-to-home reference point
    """

    def __init__(self, grid_resolution: float = 0.1):
        """
        Initialize SLAM tracker
        
        Args:
            grid_resolution: Grid cell size in meters
        """
        self._origin_position = LocalPosition(0, 0, 0, datetime.utcnow())
        self._current_position = LocalPosition(0, 0, 0, datetime.utcnow())
        self._last_position = LocalPosition(0, 0, 0, datetime.utcnow())
        
        # Grid mapping
        self._grid_resolution = grid_resolution
        self._grid: Dict[Tuple[int, int], MapCell] = {}
        self._grid_size = 1000  # 1000x1000 meters
        
        # Trajectory tracking
        self._trajectory: List[LocalPosition] = []
        self._max_trajectory_size = 10000
        
        # Health
        self._slam_tracking = False
        self._tracking_quality = 0.0  # 0.0-1.0
        self._covariance: Dict[str, float] = {
            "x": 0.0,
            "y": 0.0,
            "z": 0.0,
        }

    async def update_position(self, x: float, y: float, z: float) -> None:
        """Update drone position from SLAM/odometry"""
        self._last_position = self._current_position
        self._current_position = LocalPosition(x, y, z, datetime.utcnow())
        
        # Add to trajectory
        self._trajectory.append(self._current_position)
        if len(self._trajectory) > self._max_trajectory_size:
            self._trajectory.pop(0)

        # Update occupancy grid if moving
        if self._last_position.distance_to(self._current_position) > 0.1:
            await self._update_occupancy_grid()

    async def _update_occupancy_grid(self) -> None:
        """Update occupancy grid based on sensor data"""
        if not self._current_position:
            return

        try:
            # Mark current position in grid
            grid_x = int(self._current_position.x / self._grid_resolution)
            grid_y = int(self._current_position.y / self._grid_resolution)

            # Mark cells as free (explored)
            for dx in range(-5, 6):
                for dy in range(-5, 6):
                    cell_x = grid_x + dx
                    cell_y = grid_y + dy
                    
                    # Skip cells too far from current position
                    distance = math.sqrt(dx**2 + dy**2)
                    if distance > 5:
                        continue

                    key = (cell_x, cell_y)
                    if key not in self._grid:
                        self._grid[key] = MapCell(
                            x=cell_x,
                            y=cell_y,
                            confidence=0.1,
                            last_update=datetime.utcnow()
                        )
                    else:
                        # Decrease occupancy (mark as free)
                        self._grid[key].confidence *= 0.95
                        self._grid[key].last_update = datetime.utcnow()

            # Prune old cells
            current_time = datetime.utcnow()
            keys_to_remove = [
                k for k, v in self._grid.items()
                if (current_time - v.last_update).total_seconds() > 300  # 5 minutes
            ]
            for k in keys_to_remove:
                del self._grid[k]

        except Exception as e:
            logger.error(f"Error updating occupancy grid: {e}")

    def get_current_position(self) -> LocalPosition:
        """Get current drone position"""
        return self._current_position

    def get_distance_to_origin(self) -> float:
        """Get distance from origin"""
        return self._origin_position.distance_to(self._current_position)

    def get_heading_to_origin(self) -> float:
        """Get heading to return to origin (degrees)"""
        dx = self._origin_position.x - self._current_position.x
        dy = self._origin_position.y - self._current_position.y
        heading_rad = math.atan2(dy, dx)
        heading_deg = math.degrees(heading_rad)
        return (heading_deg + 360) % 360

    def reset_origin(self) -> None:
        """Reset home/origin point to current position"""
        self._origin_position = LocalPosition(
            self._current_position.x,
            self._current_position.y,
            self._current_position.z,
            datetime.utcnow()
        )
        logger.info(f"Origin reset to ({self._origin_position.x}, {self._origin_position.y})")

    def get_map_data(self) -> Dict[str, Any]:
        """Get current map/grid data"""
        # Convert grid to array format for UI
        grid_array = []
        if self._grid:
            min_x = min(cell.x for cell in self._grid.values())
            max_x = max(cell.x for cell in self._grid.values())
            min_y = min(cell.y for cell in self._grid.values())
            max_y = max(cell.y for cell in self._grid.values())

            for x in range(min_x, max_x + 1):
                row = []
                for y in range(min_y, max_y + 1):
                    cell = self._grid.get((x, y))
                    if cell:
                        row.append(cell.confidence)
                    else:
                        row.append(0.0)  # Unknown
                grid_array.append(row)

        return {
            "grid": grid_array,
            "grid_resolution_m": self._grid_resolution,
            "current_position": {
                "x": self._current_position.x,
                "y": self._current_position.y,
                "z": self._current_position.z,
            },
            "origin_position": {
                "x": self._origin_position.x,
                "y": self._origin_position.y,
                "z": self._origin_position.z,
            },
            "distance_to_origin_m": self.get_distance_to_origin(),
            "heading_to_origin_deg": self.get_heading_to_origin(),
            "slam_tracking": self._slam_tracking,
            "tracking_quality": self._tracking_quality,
        }

    def get_trajectory(self) -> List[Dict[str, float]]:
        """Get recorded trajectory"""
        return [
            {
                "x": pos.x,
                "y": pos.y,
                "z": pos.z,
                "timestamp": pos.timestamp.isoformat(),
            }
            for pos in self._trajectory
        ]

    def mark_obstacle(self, x: float, y: float, confidence: float = 1.0) -> None:
        """Mark grid cell as occupied (obstacle)"""
        grid_x = int(x / self._grid_resolution)
        grid_y = int(y / self._grid_resolution)
        
        key = (grid_x, grid_y)
        if key not in self._grid:
            self._grid[key] = MapCell(
                x=grid_x,
                y=grid_y,
                confidence=confidence,
                last_update=datetime.utcnow()
            )
        else:
            # Increase occupancy
            self._grid[key].confidence = min(1.0, self._grid[key].confidence + confidence * 0.1)

    def get_statistics(self) -> Dict[str, Any]:
        """Get SLAM statistics"""
        occupied_cells = sum(1 for cell in self._grid.values() if cell.confidence > 0.5)
        explored_cells = len(self._grid)

        return {
            "tracking": self._slam_tracking,
            "tracking_quality": self._tracking_quality,
            "trajectory_length": len(self._trajectory),
            "grid_cells": explored_cells,
            "occupied_cells": occupied_cells,
            "covariance": self._covariance,
        }


class NavigationManager:
    """
    GPS-denied navigation system.
    
    Manages SLAM, trajectory, and return-to-home.
    """

    def __init__(self):
        """Initialize navigation manager"""
        self._slam = SLAMTracker(grid_resolution=0.1)
        self._running = False
        self._update_task: Optional[asyncio.Task] = None

    async def start(self) -> None:
        """Start navigation system"""
        if self._running:
            return

        logger.info("Starting navigation manager...")
        self._running = True
        logger.info("✓ Navigation manager started")

    async def stop(self) -> None:
        """Stop navigation system"""
        self._running = False
        logger.info("✓ Navigation manager stopped")

    async def update_position(self, x: float, y: float, z: float) -> None:
        """Update drone position"""
        await self._slam.update_position(x, y, z)

    def get_navigation_data(self) -> Dict[str, Any]:
        """Get navigation and map data"""
        return self._slam.get_map_data()

    def get_return_to_home_command(self) -> Dict[str, Any]:
        """Get RTH command (position + heading)"""
        distance = self._slam.get_distance_to_origin()
        heading = self._slam.get_heading_to_origin()
        origin = self._slam._origin_position

        return {
            "type": "return_to_home",
            "destination_x": origin.x,
            "destination_y": origin.y,
            "destination_z": origin.z,
            "current_distance_m": distance,
            "heading_deg": heading,
            "estimated_time_s": distance / 5.0,  # Assume 5 m/s cruising speed
        }

    def mark_home(self) -> None:
        """Mark current position as home"""
        self._slam.reset_origin()

    def get_trajectory(self) -> List[Dict[str, float]]:
        """Get flight trajectory"""
        return self._slam.get_trajectory()

    def get_statistics(self) -> Dict[str, Any]:
        """Get navigation statistics"""
        return self._slam.get_statistics()


# Global navigation manager
navigation_manager = NavigationManager()
