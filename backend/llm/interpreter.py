"""
Natural-language drone command interpreter.

The interpreter prefers a local Ollama model when it is available, then falls
back to a deterministic parser so the dashboard remains usable during setup.
"""

import asyncio
import json
import logging
import math
import re
from datetime import datetime
from typing import Any, Dict, Optional, Tuple

from config.settings import settings

logger = logging.getLogger(__name__)


class LLMInterpreter:
    """Convert user text into structured GPS-denied drone actions."""

    def __init__(self):
        self._model_name = settings.ollama_model
        self._base_url = settings.ollama_base_url
        self._timeout = settings.ollama_timeout
        self._ollama_available = False
        self._initialized = False
        self._interpretation_history: list[dict[str, Any]] = []

    async def initialize(self) -> bool:
        """Check whether Ollama is reachable."""
        if self._initialized:
            return self._ollama_available

        self._initialized = True
        try:
            import requests

            response = await asyncio.to_thread(
                requests.get,
                f"{self._base_url}/api/tags",
                timeout=3,
            )
            self._ollama_available = response.status_code == 200
            if self._ollama_available:
                logger.info("Connected to Ollama at %s", self._base_url)
            else:
                logger.warning("Ollama returned status %s", response.status_code)
        except Exception as exc:
            self._ollama_available = False
            logger.warning("Ollama unavailable, using local parser: %s", exc)

        return self._ollama_available

    async def interpret_command(self, user_input: str) -> Tuple[Optional[Dict[str, Any]], float, str]:
        """Interpret text as a command dictionary, confidence, and explanation."""
        text = user_input.strip()
        if not text:
            return None, 0.0, "Empty command"

        await self.initialize()

        action: Optional[Dict[str, Any]] = None
        confidence = 0.0
        explanation = ""

        if self._ollama_available:
            try:
                response = await self._call_ollama(self._create_prompt(text))
                if response:
                    action, confidence, explanation = self._parse_llm_response(response)
            except Exception as exc:
                logger.warning("Ollama interpretation failed, using fallback parser: %s", exc)

        if not action:
            action, confidence, explanation = self._fallback_parse(text)

        self._interpretation_history.append({
            "timestamp": datetime.utcnow().isoformat(),
            "input": text,
            "action": action,
            "confidence": confidence,
            "explanation": explanation,
        })

        return action, confidence, explanation

    def _create_prompt(self, user_input: str) -> str:
        return f"""You are a GPS-denied drone command translator.

Convert this natural-language command into JSON only:
"{user_input}"

Use local odometry coordinates in meters. Positive x is forward, positive y is right, positive z is up.

Supported command types:
- takeoff: {{"altitude_m": number}}
- land: {{}}
- hover: {{}}
- move: {{"x": number, "y": number, "z": number}}
- rotate: {{"heading_deg": number}}
- follow_path: {{"path_type": "circle"|"square"|"line"|"grid", "radius_m": number, "side_m": number, "altitude_m": number, "waypoints": [{{"x": number, "y": number, "z": number}}]}}
- scan_area: {{"pattern": "grid"|"spiral", "area_size_m": number}}
- rth: {{}}
- emergency_stop: {{}}

Return exactly:
{{"type":"move","parameters":{{"x":1,"y":0,"z":0}},"confidence":0.9}}"""

    async def _call_ollama(self, prompt: str) -> Optional[str]:
        import requests

        payload = {
            "model": self._model_name,
            "prompt": prompt,
            "stream": False,
            "temperature": 0.2,
            "top_p": 0.9,
        }

        response = await asyncio.to_thread(
            requests.post,
            f"{self._base_url}/api/generate",
            json=payload,
            timeout=self._timeout,
        )

        if response.status_code != 200:
            logger.error("Ollama generate failed with status %s", response.status_code)
            return None

        return response.json().get("response", "").strip()

    def _parse_llm_response(self, response: str) -> Tuple[Optional[Dict[str, Any]], float, str]:
        try:
            match = re.search(r"\{.*\}", response, re.DOTALL)
            if not match:
                return None, 0.0, "No JSON found in LLM response"

            parsed = json.loads(match.group(0))
            command_type = parsed.get("type") or parsed.get("command_type")
            if not command_type:
                return None, 0.0, "Missing command type"

            action = {
                "type": self._normalize_type(str(command_type)),
                "parameters": parsed.get("parameters") or {},
            }
            confidence = float(parsed.get("confidence", 0.6))
            return action, confidence, f"Interpreted as {action['type']}"
        except Exception as exc:
            logger.warning("Failed to parse LLM response: %s", exc)
            return None, 0.0, f"Parse error: {exc}"

    def _fallback_parse(self, text: str) -> Tuple[Optional[Dict[str, Any]], float, str]:
        lower = text.lower()

        if any(word in lower for word in ["emergency", "stop now", "kill"]):
            return {"type": "emergency_stop", "parameters": {}}, 0.9, "Emergency stop"

        if "takeoff" in lower or "take off" in lower:
            return {"type": "takeoff", "parameters": {"altitude_m": self._first_number(lower, 1.5)}}, 0.85, "Take off"

        if "land" in lower:
            return {"type": "land", "parameters": {}}, 0.9, "Land"

        if "hover" in lower or "hold" in lower:
            return {"type": "hover", "parameters": {}}, 0.85, "Hover in place"

        if "return" in lower or "home" in lower or "rtl" in lower:
            return {"type": "rth", "parameters": {}}, 0.8, "Return home"

        if "square" in lower:
            side = self._number_after(lower, ["side", "of"], self._first_number(lower, 2.0))
            altitude = self._number_after(lower, ["altitude", "height"], 1.5)
            waypoints = [
                {"x": side, "y": 0.0, "z": altitude},
                {"x": side, "y": side, "z": altitude},
                {"x": 0.0, "y": side, "z": altitude},
                {"x": 0.0, "y": 0.0, "z": altitude},
            ]
            return {
                "type": "follow_path",
                "parameters": {"path_type": "square", "side_m": side, "altitude_m": altitude, "waypoints": waypoints},
            }, 0.75, "Fly a square path"

        if "circle" in lower:
            radius = self._number_after(lower, ["radius"], self._first_number(lower, 2.0))
            altitude = self._number_after(lower, ["altitude", "height"], 1.5)
            return {
                "type": "follow_path",
                "parameters": {"path_type": "circle", "radius_m": radius, "altitude_m": altitude},
            }, 0.75, "Fly a circle path"

        if "scan" in lower or "map" in lower:
            size = self._first_number(lower, 5.0)
            return {"type": "scan_area", "parameters": {"pattern": "grid", "area_size_m": size}}, 0.7, "Scan area"

        if any(word in lower for word in ["forward", "back", "backward", "left", "right", "up", "down", "move", "fly"]):
            distance = self._first_number(lower, 1.0)
            x = y = z = 0.0
            if "forward" in lower:
                x = distance
            elif "back" in lower:
                x = -distance
            elif "right" in lower:
                y = distance
            elif "left" in lower:
                y = -distance
            elif "up" in lower:
                z = distance
            elif "down" in lower:
                z = -distance
            else:
                x = distance
            return {"type": "move", "parameters": {"x": x, "y": y, "z": z}}, 0.7, "Move in local odometry frame"

        return None, 0.0, "Could not understand command"

    def _normalize_type(self, command_type: str) -> str:
        aliases = {
            "return_home": "rth",
            "rtl": "rth",
            "return_to_launch": "rth",
            "circle": "follow_path",
            "square": "follow_path",
        }
        return aliases.get(command_type.strip().lower(), command_type.strip().lower())

    def _first_number(self, text: str, default: float) -> float:
        match = re.search(r"-?\d+(?:\.\d+)?", text)
        return float(match.group(0)) if match else default

    def _number_after(self, text: str, words: list[str], default: float) -> float:
        for word in words:
            match = re.search(rf"{re.escape(word)}\D+(-?\d+(?:\.\d+)?)", text)
            if match:
                return float(match.group(1))
        return default

    async def generate_description(self, action: Dict[str, Any]) -> str:
        command_type = action.get("type", "unknown")
        params = action.get("parameters", {})

        descriptions = {
            "takeoff": f"Takeoff to {params.get('altitude_m', 1.5)} m",
            "land": "Land at current position",
            "hover": "Hover in place",
            "move": f"Move x={params.get('x', 0)} m, y={params.get('y', 0)} m, z={params.get('z', 0)} m",
            "rotate": f"Rotate to heading {params.get('heading_deg', 0)} deg",
            "follow_path": f"Follow {params.get('path_type', 'path')} trajectory",
            "scan_area": f"Scan {params.get('area_size_m', 0)} m area",
            "rth": "Return home",
            "emergency_stop": "Emergency stop",
        }
        return descriptions.get(command_type, f"Execute {command_type}")

    def get_interpretation_history(self, limit: int = 50) -> list:
        return self._interpretation_history[-limit:]


llm_interpreter = LLMInterpreter()
