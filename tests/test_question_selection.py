"""Tests for anti-repetition, difficulty/subtopic variety, and bounded history."""

from __future__ import annotations

import json
import random

from backend.app import create_app
from backend.config import QUESTION_HISTORY_WINDOW, QUESTIONS_PER_MATCH
from backend.questions import QuestionBank
from tests.conftest import ApiClient, FakeClock


def _round_question_ids(client: ApiClient, match_id: str) -> list[str]:
    conn = client.raw
    with conn.application.app_context():
        from backend.db import get_db

        rows = get_db().execute(
            "SELECT question_id FROM match_rounds WHERE match_id = ? ORDER BY round_number ASC",
            (match_id,),
        ).fetchall()
        return [row["question_id"] for row in rows]


def _round_rows(client: ApiClient, match_id: str) -> list[tuple[str, str]]:
    with client.raw.application.app_context():
        from backend.db import get_db

        rows = get_db().execute(
            "SELECT question_id, options_order_json FROM match_rounds WHERE match_id = ? ORDER BY round_number ASC",
            (match_id,),
        ).fetchall()
        return [(row["question_id"], row["options_order_json"]) for row in rows]


def test_within_match_uniqueness_and_balanced_variety():
    bank = QuestionBank.load_from_file()
    rng = random.Random(2026)

    for _ in range(100):
        rounds = bank.sample_match_rounds("geography", count=QUESTIONS_PER_MATCH, rng=rng)
        qids = [r["question_id"] for r in rounds]
        assert len(qids) == 7
        assert len(set(qids)) == 7

        diffs = {bank.get(qid)["difficulty"] for qid in qids}
        subtopics = {bank.get(qid)["subtopic"] for qid in qids}
        assert diffs == {"Easy", "Medium", "Hard"}
        assert len(subtopics) >= 5


def test_50_consecutive_solo_matches_zero_repeats_and_isolation(tmp_path):
    clock = FakeClock()
    app = create_app(database_path=tmp_path / "repeat_test.sqlite3", now_ms_fn=clock)
    client = ApiClient(app.test_client())
    res = client.post("/api/session/setup", {"nickname": "SoloRunner", "avatar_id": "compass"})
    assert res.status_code == 201
    player_id = res.get_json()["player"]["id"]

    seen_cs: list[str] = []
    for _ in range(50):
        practice = client.post("/api/practice", {"topic_id": "computer-science"})
        assert practice.status_code == 201
        match_id = practice.get_json()["match_id"]
        qids = _round_question_ids(client, match_id)
        assert len(qids) == 7
        seen_cs.extend(qids)
        # Abandon solo practice cleanly so next practice match can start
        assert client.post(f"/api/matches/{match_id}/leave", {}).status_code == 200
        clock.advance(1000)

    # 50 consecutive matches * 7 = 350 questions out of 400 -> 0 repeats!
    assert len(seen_cs) == 350
    assert len(set(seen_cs)) == 350

    # Category isolation: switching to India starts cleanly with unseen India pool
    india_match = client.post("/api/practice", {"topic_id": "india"})
    assert india_match.status_code == 201
    india_qids = _round_question_ids(client, india_match.get_json()["match_id"])
    assert all(qid.startswith("in-") for qid in india_qids)
    assert set(india_qids).isdisjoint(set(seen_cs))

    # History stored cleanly per category
    with app.app_context():
        from backend.db import get_db

        db = get_db()
        cs_hist = db.execute(
            "SELECT COUNT(*) FROM player_question_history WHERE player_id = ? AND topic_id = 'computer-science'",
            (player_id,),
        ).fetchone()[0]
        in_hist = db.execute(
            "SELECT COUNT(*) FROM player_question_history WHERE player_id = ? AND topic_id = 'india'",
            (player_id,),
        ).fetchone()[0]
        assert cs_hist == 350
        assert in_hist == 7


def test_pool_exhaustion_recycles_oldest_before_recent():
    # Small 21-question fixture -> 3 full 7-question matches exhaust the pool
    from backend.config import TOPIC_IDS

    diffs = ("Easy", "Medium", "Hard")
    synthetic = []
    for tid in TOPIC_IDS:
        for i in range(1, 22):
            synthetic.append(
                {
                    "id": f"{tid}-s{i:02d}",
                    "topic_id": tid,
                    "difficulty": diffs[(i - 1) % 3],
                    "subtopic": f"sub-{((i - 1) % 7) + 1}",
                    "prompt": f"Synthetic question {tid} number {i:02d} prompt?",
                    "options": ["Opt A", "Opt B", "Opt C", "Opt D"],
                    "correct_index": i % 4,
                    "explanation": "Synthetic explanation long enough for schema.",
                    "source": {"label": "Test Fixture", "reference": "Section 1"},
                }
            )
    small_bank = QuestionBank(synthetic)
    rng = random.Random(99)
    history: dict[str, dict[str, int]] = {}
    batches: list[set[str]] = []

    for match_idx in range(4):
        now_ms = (match_idx + 1) * 10000
        rounds = small_bank.sample_match_rounds(
            "japan", count=7, rng=rng, player_histories=[history]
        )
        chosen_ids = {r["question_id"] for r in rounds}
        assert len(chosen_ids) == 7
        batches.append(chosen_ids)
        for qid in chosen_ids:
            prev = history.get(qid, {"times_seen": 0, "last_seen_ms": 0})
            history[qid] = {"times_seen": prev["times_seen"] + 1, "last_seen_ms": now_ms}

    # Matches 1, 2, and 3 cover all 21 questions with 0 overlap
    assert len(batches[0] | batches[1] | batches[2]) == 21
    # Match 4 must recycle ONLY oldest (Match 1), never Match 2 or Match 3!
    assert batches[3] == batches[0]
    assert batches[3].isdisjoint(batches[1])
    assert batches[3].isdisjoint(batches[2])


def test_two_player_multiplayer_avoids_both_histories_and_stays_identical(tmp_path):
    clock = FakeClock()
    app = create_app(database_path=tmp_path / "mp_history.sqlite3", now_ms_fn=clock)
    p1 = ApiClient(app.test_client())
    p2 = ApiClient(app.test_client())
    p1.post("/api/session/setup", {"nickname": "PlayerOne", "avatar_id": "fox"})
    p2.post("/api/session/setup", {"nickname": "PlayerTwo", "avatar_id": "owl"})

    seen_by_p1: set[str] = set()
    seen_by_p2: set[str] = set()

    # Player 1 plays 15 solo matches, Player 2 plays 15 solo matches (30 * 7 = 210 questions out of 400)
    for _ in range(15):
        m1 = p1.post("/api/practice", {"topic_id": "russia"}).get_json()["match_id"]
        seen_by_p1.update(_round_question_ids(p1, m1))
        p1.post(f"/api/matches/{m1}/leave", {})
        clock.advance(500)

        m2 = p2.post("/api/practice", {"topic_id": "russia"}).get_json()["match_id"]
        seen_by_p2.update(_round_question_ids(p2, m2))
        p2.post(f"/api/matches/{m2}/leave", {})
        clock.advance(500)

    either_seen = seen_by_p1 | seen_by_p2
    assert len(either_seen) <= 210

    # Now P1 and P2 duel each other 10 consecutive times in Russia: >= 190 unseen remain -> 0 repeats!
    duel_seen: list[str] = []
    for _ in range(10):
        p1.post("/api/queue/join", {"topic_id": "russia"})
        match_id = p2.post("/api/queue/join", {"topic_id": "russia"}).get_json()["match_id"]

        rows_p1 = _round_rows(p1, match_id)
        rows_p2 = _round_rows(p2, match_id)
        assert rows_p1 == rows_p2

        qids = [row[0] for row in rows_p1]
        assert set(qids).isdisjoint(either_seen)
        duel_seen.extend(qids)

        p1.post(f"/api/matches/{match_id}/leave", {})
        clock.advance(500)

    assert len(duel_seen) == 70
    assert len(set(duel_seen)) == 70


def test_player_question_history_respects_window_cap(tmp_path):
    clock = FakeClock()
    app = create_app(database_path=tmp_path / "window_cap.sqlite3", now_ms_fn=clock)
    client = ApiClient(app.test_client())
    player_id = client.post(
        "/api/session/setup", {"nickname": "CapTester", "avatar_id": "prism"}
    ).get_json()["player"]["id"]

    # Seed slightly over QUESTION_HISTORY_WINDOW via _record_player_question_history
    from backend.db import get_db, run_in_write_tx
    from backend.game import _record_player_question_history

    with app.app_context():
        db = get_db()
        run_in_write_tx(
            db,
            lambda tx: _record_player_question_history(
                tx,
                [player_id],
                "geography",
                [f"synthetic-{i:04d}" for i in range(QUESTION_HISTORY_WINDOW + 35)],
                clock(),
            ),
        )
        count = db.execute(
            "SELECT COUNT(*) FROM player_question_history WHERE player_id = ? AND topic_id = 'geography'",
            (player_id,),
        ).fetchone()[0]
        assert count == QUESTION_HISTORY_WINDOW
