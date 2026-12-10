"""Mid-match recovery, grace timeout forfeit, both-absent cancel, and restart cleanup."""

from __future__ import annotations

from backend.app import create_app
from backend.config import (
    COUNTDOWN_MS,
    MATCH_RECONNECT_GRACE_MS,
    QUESTION_DURATION_MS,
    QUESTIONS_PER_MATCH,
    REVEAL_DURATION_MS,
)


def _start_duel(clock, make_player, topic_id: str = "computer-science"):
    p1 = make_player("PlayerOne", "compass")
    p2 = make_player("PlayerTwo", "owl")
    p1.post("/api/queue/join", {"topic_id": topic_id})
    match_id = p2.post("/api/queue/join", {"topic_id": topic_id}).get_json()["match_id"]
    clock.advance(COUNTDOWN_MS)
    return p1, p2, match_id


def test_refresh_and_short_disconnect_recover_same_match(clock, make_player):
    p1, p2, match_id = _start_duel(clock, make_player)

    # P1 answers round 1, then stops polling for 10 seconds (within 20s grace).
    p1.post(f"/api/matches/{match_id}/answer", {"round_number": 1, "selected_option": 0})
    clock.advance(10_000)
    # P2 keeps polling; sees P1 is reconnecting, match continues!
    p2_state = p2.get(f"/api/matches/{match_id}").get_json()
    assert p2_state["status"] == "question_active"
    assert p2_state["opponent"]["connection_state"] == "reconnecting"

    # P1 returns (e.g. page refresh -> /api/session + /api/matches/<id>).
    sess = p1.get("/api/session").get_json()
    assert sess["active"]["active_match_id"] == match_id

    p1_recovered = p1.get(f"/api/matches/{match_id}").get_json()
    assert p1_recovered["status"] == "question_active"
    assert p1_recovered["round"]["my_answer_locked"] is True
    assert p1_recovered["round"]["my_selected_option"] == 0


def test_expired_grace_triggers_forfeit_and_both_absent_cancels(clock, make_player):
    p1, p2, match_id = _start_duel(clock, make_player)

    # P1 stops polling for >20s while P2 stays active -> P1 forfeits, 0 XP.
    clock.advance(11_000)
    p2.get(f"/api/matches/{match_id}")
    clock.advance(11_000)

    res = p2.get(f"/api/matches/{match_id}/results").get_json()
    assert res["status"] == "finished"
    assert res["end_reason"] == "forfeit"
    assert res["me"]["result"] == "forfeit_win"
    assert res["me"]["xp_earned"] == 0
    assert res["topic_progress"]["xp"] == 0

    # New match where BOTH players vanish >20s -> canceled, no winner, 0 XP.
    a, b, mid2 = _start_duel(clock, make_player, topic_id="geography")
    clock.advance(MATCH_RECONNECT_GRACE_MS + 500)
    canceled = a.get(f"/api/matches/{mid2}/results").get_json()
    assert canceled["status"] == "canceled"
    assert canceled["end_reason"] == "both_absent"
    assert canceled["winner_player_id"] is None
    assert canceled["me"]["xp_earned"] == 0


def test_voluntary_leave_and_server_restart_cleanup(app, db_path, clock, make_player):
    # Complete one match first so we verify completed progress survives restart.
    w, l, done_id = _start_duel(clock, make_player, topic_id="india")
    bank = app.config["QUESTION_BANK"]
    for rn in range(1, QUESTIONS_PER_MATCH + 1):
        st = w.get(f"/api/matches/{done_id}").get_json()
        qid = st["round"]["question"]["id"]
        opts = st["round"]["question"]["options"]
        q = bank.get(qid)
        c_idx = opts.index(q["options"][q["correct_index"]])
        w.post(f"/api/matches/{done_id}/answer", {"round_number": rn, "selected_option": c_idx})
        l.post(f"/api/matches/{done_id}/answer", {"round_number": rn, "selected_option": (c_idx + 1) % 4})
        clock.advance(REVEAL_DURATION_MS)
    assert w.get(f"/api/matches/{done_id}/results").get_json()["me"]["xp_earned"] == 30

    # Voluntary leave ends match as forfeit without XP.
    a, b, leave_id = _start_duel(clock, make_player, topic_id="japan")
    left_state = a.post(f"/api/matches/{leave_id}/leave").get_json()
    assert left_state["status"] == "finished"
    assert left_state["end_reason"] == "leave"
    assert left_state["me"]["result"] == "forfeit_loss"
    assert left_state["me"]["xp_earned"] == 0

    # Start another active match and simulate an explicit local restart cleanup.
    c, d, active_id = _start_duel(clock, make_player, topic_id="russia")
    restarted_app = create_app(database_path=db_path, now_ms_fn=clock, cleanup_on_start=True)

    # Completed India rankings survived restart.
    lb = w.get("/api/rankings/india").get_json()
    assert len(lb["entries"]) == 2
    assert lb["entries"][0]["xp"] == 30

    # Unfinished Russia match was explicitly canceled on restart without XP.
    c_client = restarted_app.test_client()
    # Reuse c's session cookie on restarted app.
    cookie_val = c.raw.get_cookie("qa_session").value
    c_client.set_cookie("qa_session", cookie_val)
    res_after = c_client.get(f"/api/matches/{active_id}/results").get_json()
    assert res_after["status"] == "canceled"
    assert res_after["end_reason"] == "server_restart"
    assert res_after["me"]["xp_earned"] == 0
