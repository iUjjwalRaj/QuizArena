"""Tests for genuine two-player rematch consent and opponent tier payload."""

from __future__ import annotations

from backend.config import (
    COUNTDOWN_MS,
    QUESTIONS_PER_MATCH,
    REMATCH_TTL_MS,
    REVEAL_DURATION_MS,
)


def _complete_duel(app, clock, p1, p2, topic_id: str = "india") -> str:
    p1.post("/api/queue/join", {"topic_id": topic_id})
    match_id = p2.post("/api/queue/join", {"topic_id": topic_id}).get_json()["match_id"]
    clock.advance(COUNTDOWN_MS)
    bank = app.config["QUESTION_BANK"]
    for rn in range(1, QUESTIONS_PER_MATCH + 1):
        st = p1.get(f"/api/matches/{match_id}").get_json()
        qid = st["round"]["question"]["id"]
        opts = st["round"]["question"]["options"]
        q = bank.get(qid)
        c_idx = opts.index(q["options"][q["correct_index"]])
        p1.post(f"/api/matches/{match_id}/answer", {"round_number": rn, "selected_option": c_idx})
        p2.post(f"/api/matches/{match_id}/answer", {"round_number": rn, "selected_option": (c_idx + 1) % 4})
        clock.advance(REVEAL_DURATION_MS)
    return match_id


def test_mutual_rematch_consent_creates_new_match_and_preserves_old(app, clock, make_player):
    p1 = make_player("RematchA", "crest")
    p2 = make_player("RematchB", "lotus")
    match_1 = _complete_duel(app, clock, p1, p2, topic_id="india")

    res_1 = p1.get(f"/api/matches/{match_1}/results").get_json()
    assert res_1["opponent_topic_progress"]["xp"] == 10
    assert res_1["opponent_topic_progress"]["tier"]["name"] == "Bronze"

    # P1 requests rematch -> stays pending until P2 consents.
    req = p1.post(f"/api/matches/{match_1}/rematch", {"action": "request"}).get_json()
    assert req["match_id"] is None
    assert req["rematch"]["status"] == "pending"
    assert req["rematch"]["is_requester"] is True

    # P2 polls rematch state -> sees pending request from P1.
    p2_poll = p2.get(f"/api/matches/{match_1}/rematch").get_json()
    assert p2_poll["status"] == "pending"
    assert p2_poll["is_requester"] is False
    assert p2_poll["requester_nickname"] == "RematchA"

    # P2 accepts -> new match created, previous match preserved intact.
    acc = p2.post(f"/api/matches/{match_1}/rematch", {"action": "accept"}).get_json()
    match_2 = acc["match_id"]
    assert match_2 is not None and match_2 != match_1
    assert acc["rematch"]["status"] == "accepted"

    # P1 polls rematch state -> sees accepted + same new_match_id.
    p1_poll = p1.get(f"/api/matches/{match_1}/rematch").get_json()
    assert p1_poll["status"] == "accepted"
    assert p1_poll["new_match_id"] == match_2

    # Previous match results & XP remain preserved.
    old_res = p1.get(f"/api/matches/{match_1}/results").get_json()
    assert old_res["status"] == "finished"
    assert old_res["me"]["xp_earned"] == 30


def test_rematch_decline_cancel_expiry_and_opponent_busy(app, clock, make_player):
    p1 = make_player("DeclineA", "fox")
    p2 = make_player("DeclineB", "owl")
    p3 = make_player("ThirdPlayer", "prism")
    m1 = _complete_duel(app, clock, p1, p2, topic_id="japan")

    # Request and decline
    p1.post(f"/api/matches/{m1}/rematch", {"action": "request"})
    dec = p2.post(f"/api/matches/{m1}/rematch", {"action": "decline"}).get_json()
    assert dec["rematch"]["status"] == "declined"
    assert dec["match_id"] is None

    # Request again and cancel
    p1.post(f"/api/matches/{m1}/rematch", {"action": "request"})
    can = p1.post(f"/api/matches/{m1}/rematch", {"action": "cancel"}).get_json()
    assert can["rematch"]["status"] == "canceled"

    # Request and expire after 60s
    p1.post(f"/api/matches/{m1}/rematch", {"action": "request"})
    clock.advance(REMATCH_TTL_MS + 1)
    exp = p2.get(f"/api/matches/{m1}/rematch").get_json()
    assert exp["status"] == "expired"

    # P2 enters another match -> P1 rematch request sees opponent unavailable
    p2.post("/api/queue/join", {"topic_id": "japan"})
    p3.post("/api/queue/join", {"topic_id": "japan"})
    busy = p1.post(f"/api/matches/{m1}/rematch", {"action": "request"})
    assert busy.status_code == 409
    assert busy.get_json()["error"]["code"] == "OPPONENT_UNAVAILABLE"


def test_practice_match_rejects_rematch(app, clock, make_player):
    solo = make_player("SoloRematch", "compass")
    mid = solo.post("/api/practice", {"topic_id": "russia"}).get_json()["match_id"]
    clock.advance(COUNTDOWN_MS)
    for rn in range(1, QUESTIONS_PER_MATCH + 1):
        solo.post(f"/api/matches/{mid}/answer", {"round_number": rn, "selected_option": 0})
        clock.advance(REVEAL_DURATION_MS)
    res = solo.post(f"/api/matches/{mid}/rematch", {"action": "request"})
    assert res.status_code == 409
    assert res.get_json()["error"]["code"] == "REMATCH_UNSUPPORTED"
