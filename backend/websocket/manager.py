"""
Shared WebSocket manager for browser <-> backend real-time communication.
"""

import logging
from datetime import datetime
from typing import Any, Dict, Optional, Set

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class WebSocketManager:
    """Tracks active WebSocket clients and broadcasts platform events."""

    def __init__(self):
        self._active_connections: Set[WebSocket] = set()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self._active_connections.add(websocket)
        logger.info("WebSocket connected. Total: %s", len(self._active_connections))

    def disconnect(self, websocket: WebSocket) -> None:
        self._active_connections.discard(websocket)
        logger.info("WebSocket disconnected. Total: %s", len(self._active_connections))

    async def send(self, websocket: WebSocket, event_type: str, data: Dict[str, Any]) -> None:
        await websocket.send_json({
            "type": event_type,
            "timestamp": datetime.utcnow().isoformat(),
            "data": data,
        })

    async def broadcast(self, event_type: str, data: Dict[str, Any]) -> None:
        if not self._active_connections:
            return

        message = {
            "type": event_type,
            "timestamp": datetime.utcnow().isoformat(),
            "data": data,
        }

        disconnected = set()
        for websocket in self._active_connections:
            try:
                await websocket.send_json(message)
            except Exception as exc:
                logger.warning("WebSocket broadcast failed: %s", exc)
                disconnected.add(websocket)

        self._active_connections -= disconnected

    async def send_command_status(self, command) -> None:
        await self.broadcast("command_status", command.to_dict())

    async def send_alert(
        self,
        alert_type: str,
        severity: str,
        title: str,
        description: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        await self.broadcast("alert", {
            "alert_type": alert_type,
            "severity": severity,
            "title": title,
            "description": description,
            "metadata": metadata or {},
        })

    async def send_connection_status(self, connected: bool, error_msg: Optional[str] = None) -> None:
        await self.broadcast("connection_status", {
            "connected": connected,
            "error": error_msg,
        })

    def get_connection_count(self) -> int:
        return len(self._active_connections)


ws_manager = WebSocketManager()
