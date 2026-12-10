"""Friend rooms, random matchmaking, race/expiry, and atomic mode-switching tests."""

from __future__ import annotations

from backend.config import QUEUE_HEARTBEAT_TTL_MS, ROOM_TTL_MS


def test_friend_room_lifecycle_and_error_states(clock, make_player):
    host = make_player("HostUser", "crest")
    guest = make_player("GuestUser", "lotus")
    third = make_player("ThirdUser", "owl")

    room = host.post("/api/rooms", {"topic_id": "world-history"}).get_json()
    code = room["code"]
    assert len(code) == 6
    assert room["invite_path"] == f"/?invite={code}"

    # Invalid code.
    bad = guest.post("/api/rooms/ZZZZZZ/join")
    assert bad.status_code == 404
    assert bad.get_json()["error"]["code"] == "ROOM_NOT_FOUND"

    # Guest joins and toggles ready.
    joined = guest.post(f"/api/rooms/{code}/join").get_json()
    assert joined["guest"]["nickname"] == "GuestUser"

    # Third player rejected as full.
    full = third.post(f"/api/rooms/{code}/join")
    assert full.status_code == 409
    assert full.get_json()["error"]["code"] == "ROOM_FULL"

    # Host ready alone does not start match.
    r_host = host.post(f"/api/rooms/{code}/ready", {"ready": True}).get_json()
    assert r_host["status"] == "waiting"
    assert r_host["match_id"] is None

    # Guest ready triggers match start atomically.
    r_guest = guest.post(f"/api/rooms/{code}/ready", {"ready": True}).get_json()
    assert r_guest["status"] == "started"
    assert r_guest["match_id"] is not None

    # Host cannot rejoin started room as second player.
    self_join = host.post(f"/api/rooms/{code}/join")
    assert self_join.status_code == 409
    assert self_join.get_json()["error"]["code"] in ("ACTIVE_MATCH_EXISTS", "ROOM_SELF_JOIN")


def test_expired_room_is_rejected(clock, make_player):
    host = make_player("EarlyHost", "compass")
    guest = make_player("LateGuest", "fox")
    code = host.post("/api/rooms", {"topic_id": "india"}).get_json()["code"]

    clock.advance(ROOM_TTL_MS + 1)
    expired = guest.post(f"/api/rooms/{code}/join")
    assert expired.status_code == 410
    assert expired.get_json()["error"]["code"] == "ROOM_EXPIRED"


def test_random_queue_pairing_topic_isolation_and_cancel_race(clock, make_player):
    p1 = make_player("QueueA", "prism")
    p2 = make_player("QueueB", "wave")
    p3 = make_player("QueueC", "bolt")

    # Different topics do not pair.
    q1 = p1.post("/api/queue/join", {"topic_id": "india"}).get_json()
    q3 = p3.post("/api/queue/join", {"topic_id": "japan"}).get_json()
    assert q1["status"] == "searching"
    assert q3["status"] == "searching"

    # Same session joining queue again does not pair with itself.
    q1_again = p1.post("/api/queue/join", {"topic_id": "india"}).get_json()
    assert q1_again["status"] == "searching"

    # Second distinct player in same topic pairs immediately.
    q2 = p2.post("/api/queue/join", {"topic_id": "india"}).get_json()
    assert q2["status"] == "matched"
    match_id = q2["match_id"]

    # Cancel-vs-pair race: P1 calls cancel after P2 already paired them -> returns matched!
    cancel_race = p1.post("/api/queue/cancel").get_json()
    assert cancel_race["status"] == "matched"
    assert cancel_race["match_id"] == match_id

    # Joining a new room while in active match is blocked.
    blocked = p1.post("/api/rooms", {"topic_id": "india"})
    assert blocked.status_code == 409
    assert blocked.get_json()["error"]["code"] == "ACTIVE_MATCH_EXISTS"


def test_queue_expiry_and_atomic_mode_switch(clock, make_player):
    ghost = make_player("GhostTab", "owl")
    live = make_player("LivePlayer", "fox")

    ghost.post("/api/queue/join", {"topic_id": "computer-science"})
    # Ghost closes browser (stops heartbeats) -> expires after 10s.
    clock.advance(QUEUE_HEARTBEAT_TTL_MS + 1)

    q_live = live.post("/api/queue/join", {"topic_id": "computer-science"}).get_json()
    assert q_live["status"] == "searching"

    # Switching from queue to friend room atomically removes queue ticket.
    room = live.post("/api/rooms", {"topic_id": "computer-science"}).get_json()
    assert room["status"] == "waiting"
    assert live.get("/api/queue/status").get_json()["status"] == "idle"
