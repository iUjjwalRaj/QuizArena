"""Session, validation, CSRF, authorization, and anti-leak tests."""

from __future__ import annotations

from backend.config import COUNTDOWN_MS, SESSION_COOKIE_NAME


def test_guest_setup_validation_and_persistence(app, make_player):
    anon = app.test_client()
    r0 = anon.get("/api/session")
    assert r0.status_code == 200
    assert r0.get_json()["authenticated"] is False

    bad_short = anon.post(
        "/api/session/setup",
        json={"nickname": "A", "avatar_id": "compass"},
        headers={"X-QuizArena-Request": "1"},
    )
    assert bad_short.status_code == 400
    assert bad_short.get_json()["error"]["code"] == "INVALID_NICKNAME"

    bad_avatar = anon.post(
        "/api/session/setup",
        json={"nickname": "Arjun", "avatar_id": "hacker"},
        headers={"X-QuizArena-Request": "1"},
    )
    assert bad_avatar.status_code == 400
    assert bad_avatar.get_json()["error"]["code"] == "INVALID_AVATAR"

    bad_long = anon.post(
        "/api/session/setup",
        json={"nickname": "A" * 21, "avatar_id": "compass"},
        headers={"X-QuizArena-Request": "1"},
    )
    assert bad_long.status_code == 400
    assert bad_long.get_json()["error"]["code"] == "INVALID_NICKNAME"

    p1 = make_player("<b>Aarav&Co</b>", "owl")
    session_res = p1.get("/api/session")
    data = session_res.get_json()
    assert data["authenticated"] is True
    assert data["player"]["nickname"] == "<b>Aarav&Co</b>"
    assert data["player"]["avatar_id"] == "owl"

    cookie = p1.raw.get_cookie(SESSION_COOKIE_NAME)
    assert cookie is not None
    assert cookie.http_only is True


def test_csrf_protection_rejects_missing_header_and_cross_origin(app, make_player):
    p1 = make_player("Neha", "fox")

    no_hdr = p1.raw.post(
        "/api/rooms",
        json={"topic_id": "india"},
    )
    assert no_hdr.status_code == 403
    assert no_hdr.get_json()["error"]["code"] == "CSRF_REQUIRED"

    cross_origin = p1.raw.post(
        "/api/rooms",
        json={"topic_id": "india"},
        headers={
            "X-QuizArena-Request": "1",
            "Origin": "https://evil.example",
        },
    )
    assert cross_origin.status_code == 403
    assert cross_origin.get_json()["error"]["code"] == "ORIGIN_MISMATCH"


def test_foreign_match_denied_and_no_answer_or_score_leak_before_reveal(
    app, clock, make_player
):
    p1 = make_player("Aarav", "compass")
    p2 = make_player("Diya", "lotus")
    outsider = make_player("Rohan", "bolt")

    p1.post("/api/queue/join", {"topic_id": "computer-science"})
    match_res = p2.post("/api/queue/join", {"topic_id": "computer-science"}).get_json()
    match_id = match_res["match_id"]

    # Outsider cannot read match state or submit answer.
    assert outsider.get(f"/api/matches/{match_id}").status_code == 403
    assert (
        outsider.post(
            f"/api/matches/{match_id}/answer",
            {"round_number": 1, "selected_option": 0},
        ).status_code
        == 403
    )

    clock.advance(COUNTDOWN_MS)
    state_p1 = p1.get(f"/api/matches/{match_id}").get_json()
    assert state_p1["status"] == "question_active"
    assert state_p1["reveal"] is None
    assert "correct_option" not in state_p1["round"]
    assert "explanation" not in state_p1["round"]

    # Determine the actual correct display option on the server just for testing.
    bank = app.config["QUESTION_BANK"]
    qid = state_p1["round"]["question"]["id"]
    opts = state_p1["round"]["question"]["options"]
    q_full = bank.get(qid)
    correct_idx = opts.index(q_full["options"][q_full["correct_index"]])

    # P1 submits the right answer while P2 has not answered yet.
    clock.advance(2000)
    ans_res = p1.post(
        f"/api/matches/{match_id}/answer",
        {"round_number": 1, "selected_option": correct_idx, "request_id": "r1-p1"},
    )
    assert ans_res.status_code == 200
    ans_data = ans_res.get_json()
    assert ans_data["status"] == "question_active"
    assert ans_data["reveal"] is None
    # CRITICAL: score must still be 0 before reveal so polling cannot leak correctness!
    assert ans_data["me"]["score"] == 0

    # P2 polls: sees opponent_answered=True, but NOT opponent's choice or score increase!
    p2_poll = p2.get(f"/api/matches/{match_id}").get_json()
    assert p2_poll["round"]["opponent_answered"] is True
    assert p2_poll["opponent"]["score"] == 0
    assert p2_poll["reveal"] is None
