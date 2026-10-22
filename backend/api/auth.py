"""
Operator authentication for privileged operations.

shortcut: one shared operator token (OPERATOR_TOKEN) for a single ground-station team;
move to per-user accounts with roles before more than one team uses the station.
"""

import hmac
import time
from collections import defaultdict, deque
from typing import Deque, Dict, Optional

from fastapi import Header, HTTPException, Request, status

from config.settings import settings

FAIL_WINDOW_S = 300
FAIL_LIMIT = 10
_failures: Dict[str, Deque[float]] = defaultdict(deque)


def _throttled(ip: str) -> bool:
    q = _failures[ip]
    while q and time.monotonic() - q[0] > FAIL_WINDOW_S:
        q.popleft()
    return len(q) >= FAIL_LIMIT


def check_token(token: str, ip: str = "?") -> bool:
    """Constant-time token check with a per-client lockout after repeated failures."""
    if _throttled(ip):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many failed sign-in attempts; wait 5 minutes")
    ok = bool(settings.operator_token) and hmac.compare_digest(token.encode(), settings.operator_token.encode())
    if not ok:
        _failures[ip].append(time.monotonic())
    return ok


def require_operator(request: Request, authorization: Optional[str] = Header(None)) -> str:
    if not settings.operator_token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "OPERATOR_TOKEN is not configured on the backend")
    token = (authorization or "").removeprefix("Bearer ").strip()
    if not check_token(token, request.client.host if request.client else "?"):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Operator sign-in required for this action")
    return "operator"
