import asyncio

from config.settings import settings
from services import drone_link as link_module
from services.drone_link import DroneLink, sign, verify
from services.mission_validator import validate_mission

GOOD = {
    "goal": "Fly a 2 m square and land",
    "steps": [
        {"skill": "takeoff", "params": {"altitude_m": 1.5}},
        {"skill": "square", "params": {"side_m": 2}},
        {"skill": "return", "params": {}},
        {"skill": "land", "params": {}},
    ],
    "success_criteria": ["returned within 0.5 m of start"],
}


def test_valid_mission_passes():
    assert validate_mission(GOOD) == []


def test_rejects_unknown_skill_gps_and_limits():
    plan = {
        "goal": "x",
        "steps": [
            {"skill": "takeoff", "params": {"altitude_m": 50}},
            {"skill": "goto", "params": {"lat": 1, "lon": 2}},
            {"skill": "move", "params": {"dx_m": 100, "dy_m": 0}},
        ],
        "success_criteria": [],
    }
    errors = " | ".join(validate_mission(plan))
    assert "altitude 50.0 m outside" in errors
    assert "unknown params ['lat', 'lon']" in errors  # GPS fields are never accepted
    assert "geofence" in errors


def test_requires_takeoff_unless_airborne():
    plan = {"goal": "x", "steps": [{"skill": "hold", "params": {"duration_s": 3}}], "success_criteria": []}
    assert any("take off first" in e for e in validate_mission(plan))
    assert validate_mission(plan, start_airborne=True) == []


def test_rejects_bad_param_types():
    plan = {"goal": "x", "steps": [{"skill": "takeoff", "params": {"altitude_m": "high"}}], "success_criteria": []}
    assert any("must be a number" in e for e in validate_mission(plan))


def test_sign_verify_detects_tamper():
    msg = sign({"type": "ack", "mission_id": "m1", "accepted": True}, "k")
    assert verify(msg, "k")
    assert not verify({**msg, "accepted": False}, "k")
    assert not verify(msg, "other")


class FakeSocket:
    def __init__(self):
        self.sent = []

    async def send_json(self, data):
        self.sent.append(data)


def test_approve_sends_signed_mission_and_ack_updates_state(monkeypatch):
    monkeypatch.setattr(settings, "mission_signing_key", "k")
    monkeypatch.setattr(settings, "mission_ack_timeout_sec", 0.01)

    async def no_broadcast(*_a, **_k):
        pass

    monkeypatch.setattr(link_module.ws_manager, "broadcast", no_broadcast)

    async def run():
        link = DroneLink()
        sock = FakeSocket()
        await link.attach(sock)
        mission = link.create_draft("square", GOOD, [])
        await link.approve(mission["mission_id"])

        wire = sock.sent[0]
        assert wire["type"] == "mission" and verify(wire, "k")
        assert wire["mission"]["expires_at"] and "task" not in wire["mission"]

        await link.handle(sign({"type": "ack", "mission_id": mission["mission_id"], "accepted": True}, "k"))
        assert link.get(mission["mission_id"])["state"] == "ACKED"

        await link.handle({"type": "mission_status", "mission_id": mission["mission_id"], "state": "COMPLETE", "sig": "bad"})
        assert link.get(mission["mission_id"])["state"] == "ACKED"  # unsigned status dropped

        await link.handle(sign({"type": "mission_status", "mission_id": mission["mission_id"], "state": "EXECUTING"}, "k"))
        assert link.get(mission["mission_id"])["state"] == "EXECUTING"

    asyncio.run(run())


def test_ack_timeout(monkeypatch):
    monkeypatch.setattr(settings, "mission_signing_key", "k")
    monkeypatch.setattr(settings, "mission_ack_timeout_sec", 0.01)

    async def no_broadcast(*_a, **_k):
        pass

    monkeypatch.setattr(link_module.ws_manager, "broadcast", no_broadcast)

    async def run():
        link = DroneLink()
        await link.attach(FakeSocket())
        mission = link.create_draft("square", GOOD, [])
        await link.approve(mission["mission_id"])
        await asyncio.sleep(0.05)
        assert link.get(mission["mission_id"])["state"] == "ACK_TIMEOUT"

    asyncio.run(run())


def test_capability_gap_and_spec_fields():
    plan = {**GOOD, "objectives": ["map the room"], "required_capabilities": ["takeoff", "teleport"],
            "return_requirement": "land at takeoff point"}
    errors = validate_mission(plan)
    assert any("Capability gap" in e and "teleport" in e for e in errors)
    plan["required_capabilities"] = ["takeoff", "search", "land"]
    assert validate_mission(plan) == []
    assert any("must be a list" in e for e in validate_mission({**GOOD, "objectives": "not a list"}))


def test_open_ended_targets_are_accepted():
    for target, env, alt, radius in [("student", "indoor", 1.5, 6), ("tree", "outdoor", 8, 60),
                                      ("red backpack", "indoor", 1.2, 10)]:
        plan = {"goal": f"Find every {target}", "environment": env, "targets": [target], "steps": [
            {"skill": "takeoff", "params": {"altitude_m": alt}},
            {"skill": "search", "params": {"target": target, "radius_m": radius, "pattern": "auto"}},
            {"skill": "inspect", "params": {"target": target, "max_count": 5}},
            {"skill": "return", "params": {}}, {"skill": "land", "params": {}}]}
        assert validate_mission(plan) == [], (target, validate_mission(plan))


def test_environment_limits_apply():
    outdoor_alt = {"goal": "g", "environment": "indoor",
                   "steps": [{"skill": "takeoff", "params": {"altitude_m": 8}}]}
    assert any("indoor limits" in e for e in validate_mission(outdoor_alt))
    outdoor_alt["environment"] = "outdoor"
    assert validate_mission(outdoor_alt) == []
    far = {"goal": "g", "environment": "outdoor", "steps": [
        {"skill": "takeoff", "params": {"altitude_m": 5}},
        {"skill": "search", "params": {"target": "tree", "radius_m": 500}}]}
    assert any("geofence" in e for e in validate_mission(far))


def test_rejects_empty_target_and_bad_pattern():
    plan = {"goal": "g", "steps": [{"skill": "takeoff", "params": {"altitude_m": 1}},
                                   {"skill": "search", "params": {"target": " ", "radius_m": 5, "pattern": "zigzag"}}]}
    errors = " | ".join(validate_mission(plan))
    assert "'target' must be a short non-empty string" in errors


def test_vehicle_capabilities_restrict_steps():
    errors = validate_mission(GOOD, vehicle_capabilities=["takeoff", "land", "return"])
    assert any("does not support 'square'" in e for e in errors)
