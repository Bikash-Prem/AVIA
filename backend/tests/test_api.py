"""API contract, permission and link tests. A test double plays the vehicle on /ws/drone."""

import base64
import json

import pytest
from fastapi.testclient import TestClient

from config.settings import settings
from llm.mission_planner import mission_planner
from api import auth
from services import drone_link as link_module
from services.drone_link import drone_link, sign

TOKEN = "test-operator-token"
KEY = "test-signing-key"
LINK = "test-link-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
PLAN = {"goal": "Find every student in the classroom", "environment": "indoor", "targets": ["student"],
        "required_capabilities": ["takeoff", "search", "return", "land"],
        "steps": [{"skill": "takeoff", "params": {"altitude_m": 1.5}},
                  {"skill": "search", "params": {"target": "student", "radius_m": 8}},
                  {"skill": "return", "params": {}}, {"skill": "land", "params": {}}]}


@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(link_module, "STORE", tmp_path / "missions.json")
    auth._failures.clear()
    monkeypatch.setattr(settings, "operator_token", TOKEN)
    monkeypatch.setattr(settings, "mission_signing_key", KEY)
    monkeypatch.setattr(settings, "drone_link_token", LINK)
    monkeypatch.setattr(settings, "plan_min_interval_sec", 0.0)

    async def fake_plan(task, context=None, airborne=False, capabilities=None):
        if "unclear" in task:
            return {"clarification": "Which room?"}
        return {"plan": PLAN}

    monkeypatch.setattr(mission_planner, "plan", fake_plan)
    import main

    with TestClient(main.app) as c:
        drone_link._missions.clear()
        drone_link.reset_vehicle_state()
        yield c


def send(ws, **msg):
    ws.send_json(sign(msg, KEY))


def connect_vehicle(client, capabilities=("takeoff", "search", "inspect", "return", "land")):
    ws = client.websocket_connect(f"/ws/drone?token={LINK}")
    ws.__enter__()
    send(ws, type="hello", platform="sitl", vehicle_id="x500-gz-1", capabilities=list(capabilities))
    return ws


def test_contract_endpoints_exist(client):
    for path in ["/api/missions/current", "/api/system/status", "/api/map/current", "/api/perception/observations",
                 "/api/detections", "/api/skills", "/api/logs", "/api/system/config", "/api/camera/latest"]:
        r = client.get(path)
        assert r.status_code == 200, (path, r.text)


def test_removed_demo_endpoints_are_gone(client):
    for path in ["/api/sim/state", "/api/experiments", "/api/planner/candidates", "/api/persons"]:
        assert client.get(path).status_code == 404


def test_config_never_returns_secrets(client):
    cfg = client.get("/api/system/config").json()
    assert cfg["security"]["operator_token"] is True
    assert TOKEN not in str(cfg) and KEY not in str(cfg)


@pytest.mark.parametrize("method,path,body", [
    ("post", "/api/missions/approve", {"mission_id": "x"}),
    ("post", "/api/missions/cancel", {"mission_id": "x"}),
    ("post", "/api/drone/request", {"action": "hold"}),
    ("post", "/api/skills/execute", {"skill": "land"}),
    ("post", "/api/flight/takeoff", {"altitude_m": 1.5}),
    ("post", "/api/detections/D-1/verify", {"verdict": "verified"}),
])
def test_privileged_operations_require_auth(client, method, path, body):
    assert getattr(client, method)(path, json=body).status_code == 401
    assert getattr(client, method)(path, json=body, headers={"Authorization": "Bearer wrong"}).status_code == 401


def test_vehicle_link_rejects_bad_token(client):
    with pytest.raises(Exception):
        with client.websocket_connect("/ws/drone?token=wrong") as ws:
            ws.receive_json()


def test_plan_clarification_and_draft(client):
    assert client.post("/api/missions/plan", headers=AUTH, json={"text": "unclear"}).json()["status"] == "needs_clarification"
    r = client.post("/api/missions/plan", headers=AUTH, json={"text": "search the classroom for students"}).json()
    assert r["status"] == "draft"
    assert r["mission"]["targets"] == ["student"] and r["mission"]["limits"]["max_altitude_m"] == 3.0


def test_approve_without_vehicle_fails_clearly(client):
    mid = client.post("/api/missions/plan", headers=AUTH, json={"text": "find students"}).json()["mission"]["mission_id"]
    r = client.post("/api/missions/approve", json={"mission_id": mid}, headers=AUTH)
    assert r.status_code == 503 and "not connected" in r.json()["detail"]


def test_full_mission_round_trip_with_vehicle(client):
    ws = connect_vehicle(client)
    try:
        status = client.get("/api/system/status").json()
        assert status["link"]["platform"] == "sitl" and "search" in status["link"]["capabilities"]

        mid = client.post("/api/missions/plan", headers=AUTH, json={"text": "find students"}).json()["mission"]["mission_id"]
        assert client.post("/api/missions/approve", json={"mission_id": mid}, headers=AUTH).status_code == 200
        msg = ws.receive_json()
        assert msg["type"] == "mission" and msg["mission"]["mission_id"] == mid
        assert msg["mission"]["steps"][1]["params"]["target"] == "student"

        send(ws, type="ack", mission_id=mid, accepted=True)
        send(ws, type="mission_status", mission_id=mid, state="EXECUTING", active_step=1, detail="searching")
        send(ws, type="telemetry", pose={"x": 1.0, "y": 2.0, "z": 1.5, "yaw": 0.3}, battery_pct=87, in_air=True,
             flight_mode="OFFBOARD", localization={"confidence": 0.9, "sigma_m": 0.1})
        grid = base64.b64encode(bytes([0, 100, 255, 0])).decode()  # 255 == -1 unknown as int8
        send(ws, type="map_update", grid={"resolution_m": 0.5, "width": 2, "height": 2,
                                           "origin": {"x": -0.5, "y": -0.5}, "data": grid})
        send(ws, type="detection", id="D-0001", target="student", confidence=0.71,
             position={"x": 3.0, "y": -1.0, "z": 0.0})
        send(ws, type="camera_frame", jpeg=base64.b64encode(b"\xff\xd8fake\xff\xd9").decode(), width=640,
             height=480, boxes=[{"label": "student", "confidence": 0.71, "bbox": [0.4, 0.3, 0.2, 0.4]}])
        send(ws, type="observation", observation={"scene": "classroom", "targets_visible": ["student"]},
             summary="Classroom with desks; one student visible near the window.")
        send(ws, type="mission_status", mission_id=mid, state="COMPLETE", evidence={"detections": 1})
        ws.send_json({"type": "fault", "message": "unsigned, must be ignored", "sig": "bad"})
        # A last signed message guarantees everything above has been processed.
        send(ws, type="system_status", components={"px4": "ok", "gazebo": "ok"})
        for _ in range(50):
            if client.get("/api/system/status").json()["components"][1]["state"] == "ok":
                break

        mission = client.get(f"/api/missions/{mid}").json()
        assert [h["state"] for h in mission["history"]][-3:] == ["ACKED", "EXECUTING", "COMPLETE"]
        assert mission["evidence"] == {"detections": 1}
        m = client.get("/api/map/current").json()
        assert m["source"] == "sitl" and m["telemetry"]["pose"]["x"] == 1.0 and m["map"]["grid"]["width"] == 2
        det = client.get("/api/detections").json()
        assert det["targets"] == ["student"] and det["detections"][0]["verification"] == "unverified"
        assert client.get("/api/camera/latest").json()["frame"]["boxes"][0]["label"] == "student"
        assert client.get("/api/perception/observations").json()["observations"][0]["structured"]["scene"] == "classroom"
        assert not any(e["message"].startswith("Vehicle fault") for e in client.get("/api/logs").json()["events"])

        r = client.post("/api/detections/D-0001/verify", json={"verdict": "verified"}, headers=AUTH)
        assert r.json()["verification"] == "verified"
    finally:
        ws.__exit__(None, None, None)


def test_requests_and_skill_eligibility_follow_vehicle(client):
    ws = connect_vehicle(client, capabilities=("takeoff", "land"))
    try:
        client.get("/api/system/status")
        skills = {s["name"]: s for s in client.get("/api/skills").json()["skills"]}
        assert skills["land"]["eligible"] and not skills["search"]["eligible"]
        assert client.post("/api/skills/execute", json={"skill": "search", "params": {}},
                           headers=AUTH).status_code == 403
        assert client.post("/api/drone/request", json={"action": "hold"}, headers=AUTH).status_code == 200
        msg = ws.receive_json()
        assert msg["type"] == "request" and msg["action"] == "hold"
        assert client.post("/api/drone/request", json={"action": "emergency"}, headers=AUTH).status_code == 200
        assert ws.receive_json()["action"] == "abort"
    finally:
        ws.__exit__(None, None, None)


def test_privileged_actions_are_audited(client):
    client.post("/api/drone/request", json={"action": "hold"}, headers=AUTH)
    events = client.get("/api/logs", params={"category": "audit"}).json()["events"]
    assert any("flight action hold" in e["message"] for e in events)


def test_project_files_are_not_served(client):
    for path in ["/backend/.env", "/backend/data/audit.jsonl", "/.git/config", "/package.json",
                 "/legacy/dashboard.html", "/node_modules/tailwindcss/package.json", "/docs", "/openapi.json",
                 "/../backend/.env", "/scripts/../backend/.env"]:
        assert client.get(path).status_code == 404, path
    for path in ["/", "/index.html", "/dashboard.html", "/scripts/aeris-core.js", "/styles/aeris.css",
                 "/vendor/gsap.min.js"]:
        assert client.get(path).status_code == 200, path


def test_security_headers(client):
    r = client.get("/dashboard.html")
    assert r.headers["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]
    assert r.headers["X-Content-Type-Options"] == "nosniff"


def test_planning_requires_operator(client):
    assert client.post("/api/missions/plan", json={"text": "find students"}).status_code == 401


def test_removed_legacy_control_endpoints(client):
    for method, path in [("post", "/api/emergency-stop"), ("post", "/api/connect"), ("post", "/api/disconnect"),
                         ("put", "/api/settings/general"), ("post", "/api/quick-action"), ("post", "/api/commands")]:
        assert getattr(client, method)(path, json={}).status_code in (404, 405), path


def test_sign_in_lockout(client):
    for _ in range(10):
        assert client.post("/api/auth/check", json={"token": "wrong"}).status_code == 401
    assert client.post("/api/auth/check", json={"token": TOKEN}).status_code == 429


def test_cancel_without_vehicle_is_local_and_explicit(client):
    ws = connect_vehicle(client)
    mid = client.post("/api/missions/plan", headers=AUTH, json={"text": "find students"}).json()["mission"]["mission_id"]
    client.post("/api/missions/approve", json={"mission_id": mid}, headers=AUTH)
    ws.receive_json()
    send(ws, type="ack", mission_id=mid, accepted=True)
    send(ws, type="system_status", components={"px4": "ok"})
    ws.__exit__(None, None, None)
    for _ in range(50):
        if not client.get("/api/system/status").json()["link"]["connected"]:
            break
    r = client.post("/api/missions/cancel", json={"mission_id": mid}, headers=AUTH)
    assert r.status_code == 200 and "NOT delivered" in r.json()["history"][-1]["detail"]
    assert any("link lost" in h["detail"] for h in r.json()["history"])


def test_missions_survive_restart_as_interrupted(client, tmp_path):
    ws = connect_vehicle(client)
    try:
        mid = client.post("/api/missions/plan", headers=AUTH, json={"text": "find students"}).json()["mission"]["mission_id"]
        client.post("/api/missions/approve", json={"mission_id": mid}, headers=AUTH)
    finally:
        ws.__exit__(None, None, None)
    stored = json.loads((tmp_path / "missions.json").read_text())
    assert any(m["mission_id"] == mid for m in stored)
    fresh = link_module.DroneLink()
    assert fresh.get(mid)["state"] == "INTERRUPTED"
    assert fresh.current() is None  # an interrupted mission must not block new approvals


def test_bad_thumbnail_is_rejected(client):
    ws = connect_vehicle(client)
    try:
        send(ws, type="detection", id="D-9", target="tree", confidence=0.5, thumbnail_jpeg='"><img src=x onerror=alert(1)>')
        send(ws, type="system_status", components={"px4": "ok"})
        for _ in range(50):
            if client.get("/api/system/status").json()["components"][1]["state"] == "ok":
                break
        assert client.get("/api/detections").json()["detections"] == []
    finally:
        ws.__exit__(None, None, None)
