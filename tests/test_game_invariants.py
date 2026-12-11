"""Authoritative scoring, answer rules, XP/tier awards, and practice isolation tests."""

from __future__ import annotations

import sqlite3

from backend.config import (
    COUNTDOWN_MS,
    QUESTION_DURATION_MS,
    QUESTIONS_PER_MATCH,
    REVEAL_DURATION_MS,
)
from backend.db import connect_db
from backend.game import compute_points
from backend.rankings import tier_for_xp


def _correct_option_for_state(app, state: dict) -> int:
    bank = app.config["QUESTION_BANK"]
    qid = state["round"]["question"]["id"]
    opts = state["round"]["question"]["options"]
    q_full = bank.get(qid)
    return opts.index(q_full["options"][q_full["correct_index"]])


def test_scoring_formula_and_tier_thresholds():
    assert compute_points(False, 15000) == 0
    assert compute_points(False, 0) == 0
    assert compute_points(True, 15000) == 150
    assert compute_points(True, 7500) == 125
    assert compute_points(True, 0) == 100
    assert compute_points(True, -500) == 100
    assert compute_points(True, 20000) == 150

    assert tier_for_xp(0)["name"] == "Bronze"
    assert tier_for_xp(99)["name"] == "Bronze"
    assert tier_for_xp(100)["name"] == "Silver"
    assert tier_for_xp(249)["name"] == "Silver"
    assert tier_for_xp(250)["name"] == "Gold"
    assert tier_for_xp(499)["name"] == "Gold"
    assert tier_for_xp(500)["name"] == "Platinum"


def test_answer_edge_cases_and_identical_match_questions(app, clock, make_player):
    p1 = make_player("Kabir", "prism")
    p2 = make_player("Meera", "wave")

    p1.post("/api/queue/join", {"topic_id": "geography"})
    match_id = p2.post("/api/queue/join", {"topic_id": "geography"}).get_json()["match_id"]

    # Early answer during countdown rejected.
    early = p1.post(
        f"/api/matches/{match_id}/answer",
        {"round_number": 1, "selected_option": 0},
    )
    assert early.status_code == 409
    assert early.get_json()["error"]["code"] == "ROUND_NOT_ACTIVE"

    clock.advance(COUNTDOWN_MS)
    s1 = p1.get(f"/api/matches/{match_id}").get_json()
    s2 = p2.get(f"/api/matches/{match_id}").get_json()
    assert s1["round"]["question"] == s2["round"]["question"]
    assert s1["phase_deadline_ms"] == s2["phase_deadline_ms"]

    # Future round rejected.
    future = p1.post(
        f"/api/matches/{match_id}/answer",
        {"round_number": 2, "selected_option": 0},
    )
    assert future.status_code == 409
    assert future.get_json()["error"]["code"] == "FUTURE_ROUND"

    # P1 answers round 1, retries same option (idempotent), then tries different option (rejected).
    correct_idx = _correct_option_for_state(app, s1)
    wrong_idx = (correct_idx + 1) % 4

    clock.advance(3000)  # remaining = 12000ms -> 100 + floor(50 * 12000 / 15000) = 140
    first_ans = p1.post(
        f"/api/matches/{match_id}/answer",
        {"round_number": 1, "selected_option": correct_idx, "request_id": "req-1"},
    )
    assert first_ans.status_code == 200
    assert first_ans.get_json()["answer_acceptance"]["duplicate"] is False

    retry_ans = p1.post(
        f"/api/matches/{match_id}/answer",
        {"round_number": 1, "selected_option": correct_idx, "request_id": "req-1"},
    )
    assert retry_ans.status_code == 200
    assert retry_ans.get_json()["answer_acceptance"]["duplicate"] is True

    second_diff = p1.post(
        f"/api/matches/{match_id}/answer",
        {"round_number": 1, "selected_option": wrong_idx, "request_id": "req-2"},
    )
    assert second_diff.status_code == 409
    assert second_diff.get_json()["error"]["code"] == "ANSWER_ALREADY_LOCKED"

    # P2 does not answer before deadline -> expires to reveal; late answer rejected.
    clock.advance(QUESTION_DURATION_MS - 3000 + 1)
    late = p2.post(
        f"/api/matches/{match_id}/answer",
        {"round_number": 1, "selected_option": correct_idx},
    )
    assert late.status_code == 409
    assert late.get_json()["error"]["code"] == "ROUND_CLOSED"

    rev_p1 = p1.get(f"/api/matches/{match_id}").get_json()
    assert rev_p1["status"] == "reveal"
    assert rev_p1["reveal"]["correct_option"] == correct_idx
    assert rev_p1["me"]["score"] == 140
    assert rev_p1["opponent"]["score"] == 0


def test_complete_duel_xp_once_and_topic_independence(app, db_path, clock, make_player):
    p1 = make_player("WinnerPlayer", "crest")
    p2 = make_player("RunnerPlayer", "owl")

    p1.post("/api/queue/join", {"topic_id": "india"})
    match_id = p2.post("/api/queue/join", {"topic_id": "india"}).get_json()["match_id"]
    clock.advance(COUNTDOWN_MS)

    for round_no in range(1, QUESTIONS_PER_MATCH + 1):
        st = p1.get(f"/api/matches/{match_id}").get_json()
        assert st["status"] == "question_active"
        assert st["current_round"] == round_no
        correct_idx = _correct_option_for_state(app, st)
        wrong_idx = (correct_idx + 1) % 4

        clock.advance(1500)
        p1.post(
            f"/api/matches/{match_id}/answer",
            {"round_number": round_no, "selected_option": correct_idx},
        )
        p2.post(
            f"/api/matches/{match_id}/answer",
            {"round_number": round_no, "selected_option": wrong_idx},
        )
        # Both answered -> immediate reveal; advance past reveal to next round / finish.
        clock.advance(REVEAL_DURATION_MS)

    # Both players fetch results repeatedly; XP must only be awarded once.
    res_p1_a = p1.get(f"/api/matches/{match_id}/results").get_json()
    res_p1_b = p1.get(f"/api/matches/{match_id}/results").get_json()
    res_p2 = p2.get(f"/api/matches/{match_id}/results").get_json()

    assert res_p1_a["status"] == "finished"
    assert res_p1_a["end_reason"] == "completed"
    assert res_p1_a["me"]["result"] == "win"
    assert res_p1_a["me"]["xp_earned"] == 30
    assert res_p1_b["topic_progress"]["xp"] == 30
    assert res_p2["me"]["result"] == "loss"
    assert res_p2["me"]["xp_earned"] == 10
    assert res_p2["topic_progress"]["xp"] == 10
    assert len(res_p1_a["review"]) == 7

    # Topic independence: Computer Science XP remains 0.
    topics_p1 = p1.get("/api/topics").get_json()["topics"]
    by_id = {t["topic_id"]: t for t in topics_p1}
    assert by_id["india"]["xp"] == 30
    assert by_id["computer-science"]["xp"] == 0

    # Leaderboard reflects real records.
    lb = p1.get("/api/rankings/india").get_json()
    assert len(lb["entries"]) == 2
    assert lb["entries"][0]["nickname"] == "WinnerPlayer"
    assert lb["entries"][0]["xp"] == 30
    assert lb["entries"][1]["nickname"] == "RunnerPlayer"
    assert lb["entries"][1]["xp"] == 10

    # Verify DB xp_awarded flag is 1.
    conn = connect_db(db_path)
    row = conn.execute("SELECT xp_awarded FROM matches WHERE id = ?", (match_id,)).fetchone()
    conn.close()
    assert row["xp_awarded"] == 1


def test_draw_awards_20_xp_and_practice_awards_zero_xp(app, clock, make_player):
    p1 = make_player("DrawOne", "fox")
    p2 = make_player("DrawTwo", "bolt")

    p1.post("/api/queue/join", {"topic_id": "japan"})
    match_id = p2.post("/api/queue/join", {"topic_id": "japan"}).get_json()["match_id"]
    clock.advance(COUNTDOWN_MS)

    for round_no in range(1, QUESTIONS_PER_MATCH + 1):
        st = p1.get(f"/api/matches/{match_id}").get_json()
        correct_idx = _correct_option_for_state(app, st)
        clock.advance(1000)
        # Same timestamp + same answer -> identical score -> draw.
        p1.post(f"/api/matches/{match_id}/answer", {"round_number": round_no, "selected_option": correct_idx})
        p2.post(f"/api/matches/{match_id}/answer", {"round_number": round_no, "selected_option": correct_idx})
        clock.advance(REVEAL_DURATION_MS)

    r1 = p1.get(f"/api/matches/{match_id}/results").get_json()
    r2 = p2.get(f"/api/matches/{match_id}/results").get_json()
    assert r1["me"]["result"] == "draw"
    assert r1["me"]["xp_earned"] == 20
    assert r2["me"]["result"] == "draw"
    assert r2["me"]["xp_earned"] == 20

    # Solo practice in Russia awards 0 ranked XP and does not enter leaderboard.
    solo = make_player("SoloLearner", "compass")
    prac = solo.post("/api/practice", {"topic_id": "russia"}).get_json()
    pid = prac["match_id"]
    clock.advance(COUNTDOWN_MS)
    for round_no in range(1, QUESTIONS_PER_MATCH + 1):
        st = solo.get(f"/api/matches/{pid}").get_json()
        correct_idx = _correct_option_for_state(app, st)
        clock.advance(500)
        solo.post(f"/api/matches/{pid}/answer", {"round_number": round_no, "selected_option": correct_idx})
        clock.advance(REVEAL_DURATION_MS)

    prac_res = solo.get(f"/api/matches/{pid}/results").get_json()
    assert prac_res["status"] == "finished"
    assert prac_res["me"]["result"] == "practice"
    assert prac_res["me"]["xp_earned"] == 0
    assert prac_res["tier_promoted"] is False
    assert prac_res["topic_progress"]["xp"] == 0
    assert solo.get("/api/rankings/russia").get_json()["entries"] == []


def test_tier_promoted_flag_only_true_when_crossing_tier_boundary(app, clock, make_player):
    p1 = make_player("TierClimber", "crest")
    p2 = make_player("TierSpar", "fox")

    promo_flags: list[bool] = []
    # 4 wins * 30 XP = 120 XP -> crosses Bronze (<100) to Silver (>=100) strictly on match #4.
    for match_idx in range(4):
        p1.post("/api/queue/join", {"topic_id": "geography"})
        mid = p2.post("/api/queue/join", {"topic_id": "geography"}).get_json()["match_id"]
        clock.advance(COUNTDOWN_MS)
        for rn in range(1, QUESTIONS_PER_MATCH + 1):
            st = p1.get(f"/api/matches/{mid}").get_json()
            c_idx = _correct_option_for_state(app, st)
            clock.advance(1000)
            p1.post(f"/api/matches/{mid}/answer", {"round_number": rn, "selected_option": c_idx})
            p2.post(f"/api/matches/{mid}/answer", {"round_number": rn, "selected_option": (c_idx + 1) % 4})
            clock.advance(REVEAL_DURATION_MS)
        res = p1.get(f"/api/matches/{mid}/results").get_json()
        promo_flags.append(res["tier_promoted"])
        if match_idx == 3:
            assert res["previous_tier"]["id"] == "bronze"
            assert res["topic_progress"]["tier"]["id"] == "silver"
            assert res["topic_progress"]["xp"] == 120

    assert promo_flags == [False, False, False, True]
