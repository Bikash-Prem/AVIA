"""
WebSocket endpoints.

/ws/events  browser -> backend, receive-only live updates (mission, telemetry, detections, ...)
/ws/drone   vehicle -> backend, the signed mission link (see services/drone_link.py)
"""

import hmac
import json
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from config.settings import settings
from services.drone_link import drone_link
from websocket.manager import ws_manager

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/ws", tags=["websocket"])
MAX_BROWSER_CLIENTS = 50


@router.websocket("/events")
async def websocket_events(websocket: WebSocket):
    """Live updates for the website. Read-only: anything the browser sends except 'ping' is ignored."""
    if ws_manager.get_connection_count() >= MAX_BROWSER_CLIENTS:
        await websocket.close(code=1013)
        return
    await ws_manager.connect(websocket)
    try:
        while True:
            message = await websocket.receive_text()
            if message == "ping":
                await ws_manager.send(websocket, "pong", {})
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        logger.warning("Events WebSocket closed: %s", exc)
    finally:
        ws_manager.disconnect(websocket)


@router.websocket("/drone")
async def websocket_drone(websocket: WebSocket):
    """Link for the vehicle's mission executor. Messages are HMAC-signed (see services/drone_link.py)."""
    token = websocket.query_params.get("token", "")
    if not settings.drone_link_token or not hmac.compare_digest(token.encode(), settings.drone_link_token.encode()):
        await websocket.close(code=4401)
        return

    await websocket.accept()
    await drone_link.attach(websocket)
    logger.info("Vehicle mission executor connected")
    try:
        while True:
            raw = await websocket.receive_text()
            try:
                message = json.loads(raw)
            except ValueError:
                drone_link.reject("Non-JSON message from vehicle ignored")
                continue
            if isinstance(message, dict):
                await drone_link.handle(message)
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        logger.error("Vehicle WebSocket error: %s", exc)
    finally:
        await drone_link.detach(websocket)
        logger.info("Vehicle mission executor disconnected")
