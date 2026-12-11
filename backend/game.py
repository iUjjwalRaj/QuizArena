"""Authoritative server-side game engine, scoring, state machine, and recovery."""

from __future__ import annotations

import json
import math
import sqlite3
from typing import Any
import uuid

from backend.config import (
    ACTIVE_MATCH_STATUSES,
    BASE_CORRECT_POINTS,
    COUNTDOWN_MS,
    MATCH_RECONNECT_GRACE_MS,
    MAX_SPEED_BONUS,
    PRACTICE_IDLE_TTL_MS,
    QUESTION_DURATION_MS,
    QUESTION_HISTORY_WINDOW,
    QUESTIONS_PER_MATCH,
    REVEAL_DURATION_MS,
    TOPICS_BY_ID,
    XP_DRAW,
    XP_LOSS,
    XP_NON_COMPLETED,
    XP_WIN,
)
from backend.db import run_in_write_tx
from backend.errors import ApiError
from backend.questions import QuestionBank
from backend.rankings import get_topic_with_progress, tier_for_xp

RECONNECT_WARNING_MS = 4000


def compute_points(is_correct: bool, remaining_ms: int) -> int:
    """Compute authoritative round score from correctness and remaining server ms."""
    if not is_correct:
        return 0
    clamped_ms = max(0, min(QUESTION_DURATION_MS, int(remaining_ms)))
    bonus = math.floor((MAX_SPEED_BONUS * clamped_ms) / QUESTION_DURATION_MS)
    bonus = max(0, min(MAX_SPEED_BONUS, bonus))
    return BASE_CORRECT_POINTS + bonus


def _load_player_question_histories(
    conn: sqlite3.Connection,
    player_ids: list[str],
    topic_id: str,
    limit: int = QUESTION_HISTORY_WINDOW,
) -> list[dict[str, dict[str, int]]]:
    """Load bounded recent question history maps for match participants in one topic."""
    histories: list[dict[str, dict[str, int]]] = []
    for player_id in player_ids:
        rows = conn.execute(
            """
            SELECT question_id, times_seen, last_seen_ms
            FROM player_question_history
            WHERE player_id = ? AND topic_id = ?
            ORDER BY last_seen_ms DESC
            LIMIT ?
            """,
            (player_id, topic_id, int(limit)),
        ).fetchall()
        histories.append(
            {
                row["question_id"]: {
                    "times_seen": int(row["times_seen"]),
                    "last_seen_ms": int(row["last_seen_ms"]),
                }
                for row in rows
            }
        )
    return histories


def _record_player_question_history(
    conn: sqlite3.Connection,
    player_ids: list[str],
    topic_id: str,
    question_ids: list[str],
    now_ms: int,
    max_rows: int = QUESTION_HISTORY_WINDOW,
) -> None:
    """Upsert match question encounters and keep each player/topic window bounded."""
    for player_id in player_ids:
        for question_id in question_ids:
            conn.execute(
                """
                INSERT INTO player_question_history (
                    player_id, topic_id, question_id, times_seen, last_seen_ms
                )
                VALUES (?, ?, ?, 1, ?)
                ON CONFLICT(player_id, topic_id, question_id)
                DO UPDATE SET
                    times_seen = times_seen + 1,
                    last_seen_ms = excluded.last_seen_ms
                """,
                (player_id, topic_id, question_id, now_ms),
            )
        conn.execute(
            """
            DELETE FROM player_question_history
            WHERE player_id = ? AND topic_id = ?
              AND question_id NOT IN (
                  SELECT question_id FROM player_question_history
                  WHERE player_id = ? AND topic_id = ?
                  ORDER BY last_seen_ms DESC, question_id ASC
                  LIMIT ?
              )
            """,
            (player_id, topic_id, player_id, topic_id, int(max_rows)),
        )


def create_match(
    conn: sqlite3.Connection,
    topic_id: str,
    mode: str,
    players: list[sqlite3.Row],
    question_bank: QuestionBank,
    now_ms: int,
    room_code: str | None = None,
) -> str:
    """Create a new match and its 7 rounds inside an active write transaction."""
    if topic_id not in TOPICS_BY_ID:
        raise ApiError("INVALID_TOPIC", "Unknown topic.", status_code=400)
    if mode not in ("random", "friend", "practice"):
        raise ApiError("INVALID_MODE", "Unknown match mode.", status_code=400)
    if mode == "practice" and len(players) != 1:
        raise ValueError("Practice match requires exactly 1 player.")
    if mode in ("random", "friend") and len(players) != 2:
        raise ValueError("Multiplayer duel requires exactly 2 players.")

    match_id = str(uuid.uuid4())
    countdown_deadline = now_ms + COUNTDOWN_MS
    player_ids = [p["id"] for p in players]
    histories = _load_player_question_histories(conn, player_ids, topic_id)
    sampled_rounds = question_bank.sample_match_rounds(
        topic_id,
        QUESTIONS_PER_MATCH,
        player_histories=histories,
    )

    conn.execute(
        """
        INSERT INTO matches (
            id, topic_id, mode, room_code, status, end_reason,
            winner_player_id, current_round, phase_started_at_ms,
            phase_deadline_ms, state_version, xp_awarded, created_at_ms, finished_at_ms
        )
        VALUES (?, ?, ?, ?, 'countdown', NULL, NULL, 1, ?, ?, 1, 0, ?, NULL)
        """,
        (match_id, topic_id, mode, room_code, now_ms, countdown_deadline, now_ms),
    )

    for slot, player in enumerate(players, start=1):
        conn.execute(
            """
            INSERT INTO match_participants (
                match_id, player_id, slot, nickname_snapshot, avatar_snapshot,
                score, connected, left_at_ms, last_seen_ms, xp_earned, result
            )
            VALUES (?, ?, ?, ?, ?, 0, 1, NULL, ?, 0, NULL)
            """,
            (
                match_id,
                player["id"],
                slot,
                player["nickname"],
                player["avatar_id"],
                now_ms,
            ),
        )

    for round_number, round_spec in enumerate(sampled_rounds, start=1):
        conn.execute(
            """
            INSERT INTO match_rounds (
                match_id, round_number, question_id, options_order_json,
                started_at_ms, deadline_ms, revealed_at_ms
            )
            VALUES (?, ?, ?, ?, NULL, NULL, NULL)
            """,
            (
                match_id,
                round_number,
                round_spec["question_id"],
                json.dumps(round_spec["options_order"]),
            ),
        )

    _record_player_question_history(
        conn,
        player_ids,
        topic_id,
        [round_spec["question_id"] for round_spec in sampled_rounds],
        now_ms,
    )

    return match_id


def _load_match(conn: sqlite3.Connection, match_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM matches WHERE id = ?", (match_id,)).fetchone()
    if row is None:
        raise ApiError("MATCH_NOT_FOUND", "Match not found.", status_code=404)
    return row


def _load_participants(conn: sqlite3.Connection, match_id: str) -> list[sqlite3.Row]:
    return conn.execute(
        """
        SELECT *
        FROM match_participants
        WHERE match_id = ?
        ORDER BY slot ASC
        """,
        (match_id,),
    ).fetchall()


def _assert_participant(
    participants: list[sqlite3.Row], player_id: str
) -> sqlite3.Row:
    for row in participants:
        if row["player_id"] == player_id:
            return row
    raise ApiError("FORBIDDEN", "You are not a participant in this match.", status_code=403)


def _recompute_total_scores(
    conn: sqlite3.Connection, match_id: str, participants: list[sqlite3.Row]
) -> dict[str, int]:
    totals = {p["player_id"]: 0 for p in participants}
    rows = conn.execute(
        """
        SELECT player_id, COALESCE(SUM(points_awarded), 0) AS total_points
        FROM match_answers
        WHERE match_id = ?
        GROUP BY player_id
        """,
        (match_id,),
    ).fetchall()
    for row in rows:
        totals[row["player_id"]] = int(row["total_points"])
    return totals


def _finalize_completed_match(
    conn: sqlite3.Connection,
    match: sqlite3.Row,
    finished_at_ms: int,
) -> None:
    """Idempotently finalize scores, match outcome, and category XP once."""
    match_id = match["id"]
    if match["status"] not in ACTIVE_MATCH_STATUSES:
        return

    participants = _load_participants(conn, match_id)
    totals = _recompute_total_scores(conn, match_id, participants)

    if match["mode"] == "practice":
        cursor = conn.execute(
            """
            UPDATE matches
            SET status = 'finished',
                end_reason = 'completed',
                winner_player_id = NULL,
                xp_awarded = 0,
                finished_at_ms = ?,
                state_version = state_version + 1
            WHERE id = ? AND status IN ('countdown', 'question_active', 'reveal')
            """,
            (finished_at_ms, match_id),
        )
        if cursor.rowcount == 0:
            return
        for participant in participants:
            pid = participant["player_id"]
            conn.execute(
                """
                UPDATE match_participants
                SET score = ?, xp_earned = 0, result = 'practice'
                WHERE match_id = ? AND player_id = ?
                """,
                (totals[pid], match_id, pid),
            )
        return

    # Multiplayer duel ('random' or 'friend')
    p1, p2 = participants[0], participants[1]
    s1, s2 = totals[p1["player_id"]], totals[p2["player_id"]]

    if s1 > s2:
        winner_id: str | None = p1["player_id"]
        outcomes = {
            p1["player_id"]: ("win", XP_WIN, 1, 0, 0),
            p2["player_id"]: ("loss", XP_LOSS, 0, 1, 0),
        }
    elif s2 > s1:
        winner_id = p2["player_id"]
        outcomes = {
            p1["player_id"]: ("loss", XP_LOSS, 0, 1, 0),
            p2["player_id"]: ("win", XP_WIN, 1, 0, 0),
        }
    else:
        winner_id = None
        outcomes = {
            p1["player_id"]: ("draw", XP_DRAW, 0, 0, 1),
            p2["player_id"]: ("draw", XP_DRAW, 0, 0, 1),
        }

    cursor = conn.execute(
        """
        UPDATE matches
        SET status = 'finished',
            end_reason = 'completed',
            winner_player_id = ?,
            xp_awarded = 1,
            finished_at_ms = ?,
            state_version = state_version + 1
        WHERE id = ?
          AND xp_awarded = 0
          AND status IN ('countdown', 'question_active', 'reveal')
        """,
        (winner_id, finished_at_ms, match_id),
    )
    if cursor.rowcount == 0:
        return

    topic_id = match["topic_id"]
    for participant in participants:
        pid = participant["player_id"]
        result_label, xp_earned, win_inc, loss_inc, draw_inc = outcomes[pid]
        conn.execute(
            """
            UPDATE match_participants
            SET score = ?, xp_earned = ?, result = ?
            WHERE match_id = ? AND player_id = ?
            """,
            (totals[pid], xp_earned, result_label, match_id, pid),
        )
        conn.execute(
            """
            INSERT INTO category_stats (
                player_id, topic_id, xp, wins, losses, draws,
                completed_matches, first_completed_at_ms, updated_at_ms
            )
            VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?)
            ON CONFLICT(player_id, topic_id) DO UPDATE SET
                xp = category_stats.xp + excluded.xp,
                wins = category_stats.wins + excluded.wins,
                losses = category_stats.losses + excluded.losses,
                draws = category_stats.draws + excluded.draws,
                completed_matches = category_stats.completed_matches + 1,
                first_completed_at_ms = COALESCE(
                    category_stats.first_completed_at_ms,
                    excluded.first_completed_at_ms
                ),
                updated_at_ms = excluded.updated_at_ms
            """,
            (
                pid,
                topic_id,
                xp_earned,
                win_inc,
                loss_inc,
                draw_inc,
                finished_at_ms,
                finished_at_ms,
            ),
        )


def _check_presence_termination(
    conn: sqlite3.Connection, match: sqlite3.Row, now_ms: int
) -> bool:
    """Terminate an active match if reconnect grace expired or players left.

    Returns True if the match was terminated.
    """
    if match["status"] not in ACTIVE_MATCH_STATUSES:
        return False

    match_id = match["id"]
    participants = _load_participants(conn, match_id)

    if match["mode"] == "practice":
        p = participants[0]
        if p["left_at_ms"] is not None or (now_ms - int(p["last_seen_ms"])) > PRACTICE_IDLE_TTL_MS:
            totals = _recompute_total_scores(conn, match_id, participants)
            conn.execute(
                """
                UPDATE matches
                SET status = 'canceled',
                    end_reason = 'abandoned',
                    winner_player_id = NULL,
                    xp_awarded = 0,
                    finished_at_ms = ?,
                    state_version = state_version + 1
                WHERE id = ? AND status IN ('countdown', 'question_active', 'reveal')
                """,
                (now_ms, match_id),
            )
            conn.execute(
                """
                UPDATE match_participants
                SET score = ?, connected = 0, xp_earned = 0, result = 'canceled'
                WHERE match_id = ? AND player_id = ?
                """,
                (totals[p["player_id"]], match_id, p["player_id"]),
            )
            return True
        return False

    absent: list[sqlite3.Row] = []
    present: list[sqlite3.Row] = []
    for p in participants:
        is_absent = (
            p["left_at_ms"] is not None
            or (now_ms - int(p["last_seen_ms"])) > MATCH_RECONNECT_GRACE_MS
        )
        if is_absent:
            absent.append(p)
        else:
            present.append(p)

    if not absent:
        return False

    totals = _recompute_total_scores(conn, match_id, participants)

    if len(absent) >= 2:
        conn.execute(
            """
            UPDATE matches
            SET status = 'canceled',
                end_reason = 'both_absent',
                winner_player_id = NULL,
                xp_awarded = 0,
                finished_at_ms = ?,
                state_version = state_version + 1
            WHERE id = ? AND status IN ('countdown', 'question_active', 'reveal')
            """,
            (now_ms, match_id),
        )
        for p in participants:
            conn.execute(
                """
                UPDATE match_participants
                SET score = ?, connected = 0, xp_earned = 0, result = 'canceled'
                WHERE match_id = ? AND player_id = ?
                """,
                (totals[p["player_id"]], match_id, p["player_id"]),
            )
        return True

    # Exactly one absent -> forfeit win for the remaining participant (0 XP).
    loser = absent[0]
    winner = present[0]
    end_reason = "leave" if loser["left_at_ms"] is not None else "forfeit"
    conn.execute(
        """
        UPDATE matches
        SET status = 'finished',
            end_reason = ?,
            winner_player_id = ?,
            xp_awarded = 0,
            finished_at_ms = ?,
            state_version = state_version + 1
        WHERE id = ? AND status IN ('countdown', 'question_active', 'reveal')
        """,
        (end_reason, winner["player_id"], now_ms, match_id),
    )
    conn.execute(
        """
        UPDATE match_participants
        SET score = ?, connected = 1, xp_earned = 0, result = 'forfeit_win'
        WHERE match_id = ? AND player_id = ?
        """,
        (totals[winner["player_id"]], match_id, winner["player_id"]),
    )
    conn.execute(
        """
        UPDATE match_participants
        SET score = ?, connected = 0, xp_earned = 0, result = 'forfeit_loss'
        WHERE match_id = ? AND player_id = ?
        """,
        (totals[loser["player_id"]], match_id, loser["player_id"]),
    )
    return True


def advance_match(conn: sqlite3.Connection, match_id: str, now_ms: int) -> sqlite3.Row:
    """Deterministically advance elapsed phases and expired presence for a match."""
    match = _load_match(conn, match_id)
    if match["status"] not in ACTIVE_MATCH_STATUSES:
        return match

    if _check_presence_termination(conn, match, now_ms):
        return _load_match(conn, match_id)

    expected_answers = 1 if match["mode"] == "practice" else 2

    while match["status"] in ACTIVE_MATCH_STATUSES:
        status = match["status"]
        current_round = int(match["current_round"])
        phase_deadline_ms = int(match["phase_deadline_ms"])

        if status == "countdown":
            if now_ms < phase_deadline_ms:
                break
            round_start = phase_deadline_ms
            round_deadline = round_start + QUESTION_DURATION_MS
            conn.execute(
                """
                UPDATE matches
                SET status = 'question_active',
                    current_round = 1,
                    phase_started_at_ms = ?,
                    phase_deadline_ms = ?,
                    state_version = state_version + 1
                WHERE id = ? AND status = 'countdown'
                """,
                (round_start, round_deadline, match_id),
            )
            conn.execute(
                """
                UPDATE match_rounds
                SET started_at_ms = ?, deadline_ms = ?
                WHERE match_id = ? AND round_number = 1
                """,
                (round_start, round_deadline, match_id),
            )
            match = _load_match(conn, match_id)

        elif status == "question_active":
            ans_stats = conn.execute(
                """
                SELECT COUNT(*) AS cnt, MAX(received_at_ms) AS max_received_ms
                FROM match_answers
                WHERE match_id = ? AND round_number = ?
                """,
                (match_id, current_round),
            ).fetchone()
            answer_count = int(ans_stats["cnt"])
            all_answered = answer_count >= expected_answers

            if all_answered:
                reveal_start = min(int(ans_stats["max_received_ms"]), phase_deadline_ms)
            elif now_ms >= phase_deadline_ms:
                reveal_start = phase_deadline_ms
            else:
                break

            reveal_deadline = reveal_start + REVEAL_DURATION_MS
            conn.execute(
                """
                UPDATE matches
                SET status = 'reveal',
                    phase_started_at_ms = ?,
                    phase_deadline_ms = ?,
                    state_version = state_version + 1
                WHERE id = ? AND status = 'question_active' AND current_round = ?
                """,
                (reveal_start, reveal_deadline, match_id, current_round),
            )
            conn.execute(
                """
                UPDATE match_rounds
                SET revealed_at_ms = ?
                WHERE match_id = ? AND round_number = ?
                """,
                (reveal_start, match_id, current_round),
            )
            # Persist revealed cumulative scores on match_participants for consistency.
            participants = _load_participants(conn, match_id)
            totals = _recompute_total_scores(conn, match_id, participants)
            for p in participants:
                conn.execute(
                    """
                    UPDATE match_participants
                    SET score = ?
                    WHERE match_id = ? AND player_id = ?
                    """,
                    (totals[p["player_id"]], match_id, p["player_id"]),
                )
            match = _load_match(conn, match_id)

        elif status == "reveal":
            if now_ms < phase_deadline_ms:
                break
            if current_round < QUESTIONS_PER_MATCH:
                next_round = current_round + 1
                next_start = phase_deadline_ms
                next_deadline = next_start + QUESTION_DURATION_MS
                conn.execute(
                    """
                    UPDATE matches
                    SET status = 'question_active',
                        current_round = ?,
                        phase_started_at_ms = ?,
                        phase_deadline_ms = ?,
                        state_version = state_version + 1
                    WHERE id = ? AND status = 'reveal' AND current_round = ?
                    """,
                    (next_round, next_start, next_deadline, match_id, current_round),
                )
                conn.execute(
                    """
                    UPDATE match_rounds
                    SET started_at_ms = ?, deadline_ms = ?
                    WHERE match_id = ? AND round_number = ?
                    """,
                    (next_start, next_deadline, match_id, next_round),
                )
                match = _load_match(conn, match_id)
            else:
                _finalize_completed_match(conn, match, phase_deadline_ms)
                match = _load_match(conn, match_id)
                break

    return match


def poll_match_state(
    conn: sqlite3.Connection,
    match_id: str,
    viewer_player_id: str,
    question_bank: QuestionBank,
    now_ms: int,
) -> dict[str, Any]:
    """Touch viewer presence, advance elapsed phases, and return safe match payload."""
    def _tx(tx):
        match = _load_match(tx, match_id)
        participants = _load_participants(tx, match_id)
        viewer = _assert_participant(participants, viewer_player_id)

        if match["status"] in ACTIVE_MATCH_STATUSES and viewer["left_at_ms"] is None:
            tx.execute(
                """
                UPDATE match_participants
                SET last_seen_ms = ?, connected = 1
                WHERE match_id = ? AND player_id = ?
                """,
                (now_ms, match_id, viewer_player_id),
            )
            match = advance_match(tx, match_id, now_ms)
        elif match["status"] in ACTIVE_MATCH_STATUSES:
            match = advance_match(tx, match_id, now_ms)

        return serialize_match_state(
            tx, match["id"], viewer_player_id, question_bank, now_ms
        )

    return run_in_write_tx(conn, _tx)


def submit_answer(
    conn: sqlite3.Connection,
    match_id: str,
    player_id: str,
    round_number: int,
    selected_option: int,
    request_id: str | None,
    question_bank: QuestionBank,
    now_ms: int,
) -> dict[str, Any]:
    """Validate, score, and record one answer, returning updated match state."""
    if not isinstance(round_number, int) or isinstance(round_number, bool):
        raise ApiError("INVALID_ROUND", "round_number must be an integer.", status_code=400)
    if (
        not isinstance(selected_option, int)
        or isinstance(selected_option, bool)
        or selected_option not in (0, 1, 2, 3)
    ):
        raise ApiError("INVALID_OPTION", "selected_option must be 0, 1, 2, or 3.", status_code=400)

    def _tx(tx):
        match = _load_match(tx, match_id)
        participants = _load_participants(tx, match_id)
        viewer = _assert_participant(participants, player_id)

        if match["status"] in ACTIVE_MATCH_STATUSES and viewer["left_at_ms"] is None:
            tx.execute(
                """
                UPDATE match_participants
                SET last_seen_ms = ?, connected = 1
                WHERE match_id = ? AND player_id = ?
                """,
                (now_ms, match_id, player_id),
            )

        match = advance_match(tx, match_id, now_ms)

        if match["status"] not in ACTIVE_MATCH_STATUSES:
            raise ApiError(
                "MATCH_ENDED",
                "This match has already ended.",
                status_code=409,
                details={"status": match["status"], "end_reason": match["end_reason"]},
            )

        current_round = int(match["current_round"])
        existing = tx.execute(
            """
            SELECT selected_option, request_id, received_at_ms
            FROM match_answers
            WHERE match_id = ? AND round_number = ? AND player_id = ?
            """,
            (match_id, round_number, player_id),
        ).fetchone()

        if existing is not None:
            if int(existing["selected_option"]) == selected_option:
                # Idempotent retry for already-accepted answer.
                payload = serialize_match_state(
                    tx, match_id, player_id, question_bank, now_ms
                )
                payload["answer_acceptance"] = {
                    "accepted": True,
                    "duplicate": True,
                    "round_number": round_number,
                    "selected_option": selected_option,
                }
                return payload
            raise ApiError(
                "ANSWER_ALREADY_LOCKED",
                "Your answer for this round is already locked.",
                status_code=409,
            )

        if match["status"] == "countdown":
            raise ApiError(
                "ROUND_NOT_ACTIVE",
                "The countdown is still running.",
                status_code=409,
            )

        if round_number > current_round:
            raise ApiError(
                "FUTURE_ROUND",
                "You cannot answer a future round.",
                status_code=409,
            )

        if round_number < current_round or match["status"] != "question_active":
            raise ApiError(
                "ROUND_CLOSED",
                "Time expired for this round.",
                status_code=409,
            )

        deadline_ms = int(match["phase_deadline_ms"])
        if now_ms > deadline_ms:
            match = advance_match(tx, match_id, now_ms)
            raise ApiError(
                "ROUND_EXPIRED",
                "Time expired for this round.",
                status_code=409,
            )

        round_row = tx.execute(
            """
            SELECT question_id, options_order_json
            FROM match_rounds
            WHERE match_id = ? AND round_number = ?
            """,
            (match_id, round_number),
        ).fetchone()
        options_order = json.loads(round_row["options_order_json"])
        correct_display_idx = question_bank.correct_display_index(
            round_row["question_id"], options_order
        )
        is_correct = selected_option == correct_display_idx
        remaining_ms = max(0, deadline_ms - now_ms)
        points = compute_points(is_correct, remaining_ms)

        tx.execute(
            """
            INSERT INTO match_answers (
                match_id, round_number, player_id, selected_option,
                request_id, received_at_ms, is_correct, points_awarded
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                match_id,
                round_number,
                player_id,
                selected_option,
                request_id,
                now_ms,
                1 if is_correct else 0,
                points,
            ),
        )

        # Bump state_version so opponent polling sees "opponent answered" immediately.
        tx.execute(
            "UPDATE matches SET state_version = state_version + 1 WHERE id = ?",
            (match_id,),
        )
        # Advance immediately to reveal if all participants have now answered.
        advance_match(tx, match_id, now_ms)

        payload = serialize_match_state(
            tx, match_id, player_id, question_bank, now_ms
        )
        payload["answer_acceptance"] = {
            "accepted": True,
            "duplicate": False,
            "round_number": round_number,
            "selected_option": selected_option,
        }
        return payload

    return run_in_write_tx(conn, _tx)


def leave_match(
    conn: sqlite3.Connection,
    match_id: str,
    player_id: str,
    question_bank: QuestionBank,
    now_ms: int,
) -> dict[str, Any]:
    """Voluntarily leave an active match (forfeit for duels, cancel for practice)."""
    def _tx(tx):
        match = _load_match(tx, match_id)
        participants = _load_participants(tx, match_id)
        _assert_participant(participants, player_id)

        if match["status"] in ACTIVE_MATCH_STATUSES:
            tx.execute(
                """
                UPDATE match_participants
                SET left_at_ms = ?, connected = 0
                WHERE match_id = ? AND player_id = ? AND left_at_ms IS NULL
                """,
                (now_ms, match_id, player_id),
            )
            advance_match(tx, match_id, now_ms)

        return serialize_match_state(
            tx, match_id, player_id, question_bank, now_ms
        )

    return run_in_write_tx(conn, _tx)


def serialize_match_state(
    conn: sqlite3.Connection,
    match_id: str,
    viewer_player_id: str,
    question_bank: QuestionBank,
    now_ms: int,
) -> dict[str, Any]:
    """Build phase-safe match state JSON without leaking unrevealed keys or scores."""
    match = _load_match(conn, match_id)
    participants = _load_participants(conn, match_id)
    _assert_participant(participants, viewer_player_id)

    topic = TOPICS_BY_ID[match["topic_id"]]
    status = match["status"]
    current_round = int(match["current_round"])

    # CRITICAL ANTI-LEAK: During question_active of round R, only include points
    # from strictly earlier rounds (< R). During reveal or terminal states, include <= R.
    if status == "countdown":
        max_scored_round = 0
    elif status == "question_active":
        max_scored_round = current_round - 1
    else:
        max_scored_round = QUESTIONS_PER_MATCH if status in ("finished", "canceled") else current_round

    visible_scores = {p["player_id"]: 0 for p in participants}
    if max_scored_round > 0:
        score_rows = conn.execute(
            """
            SELECT player_id, COALESCE(SUM(points_awarded), 0) AS pts
            FROM match_answers
            WHERE match_id = ? AND round_number <= ?
            GROUP BY player_id
            """,
            (match_id, max_scored_round),
        ).fetchall()
        for row in score_rows:
            visible_scores[row["player_id"]] = int(row["pts"])

    round_answers_rows = conn.execute(
        """
        SELECT player_id, selected_option, is_correct, points_awarded
        FROM match_answers
        WHERE match_id = ? AND round_number = ?
        """,
        (match_id, current_round),
    ).fetchall()
    answers_by_player = {row["player_id"]: row for row in round_answers_rows}

    me_payload: dict[str, Any] | None = None
    opponent_payload: dict[str, Any] | None = None
    serialized_participants: list[dict[str, Any]] = []

    for p in participants:
        pid = p["player_id"]
        is_me = pid == viewer_player_id
        age_ms = max(0, now_ms - int(p["last_seen_ms"]))
        if p["left_at_ms"] is not None:
            conn_state = "left"
        elif age_ms <= RECONNECT_WARNING_MS:
            conn_state = "connected"
        elif age_ms <= MATCH_RECONNECT_GRACE_MS:
            conn_state = "reconnecting"
        else:
            conn_state = "disconnected"

        ans_row = answers_by_player.get(pid)
        entry = {
            "player_id": pid,
            "slot": int(p["slot"]),
            "nickname": p["nickname_snapshot"],
            "avatar_id": p["avatar_snapshot"],
            "is_me": is_me,
            "score": visible_scores[pid],
            "connection_state": conn_state,
            "has_answered": ans_row is not None,
            "xp_earned": int(p["xp_earned"]) if status in ("finished", "canceled") else 0,
            "result": p["result"] if status in ("finished", "canceled") else None,
        }
        serialized_participants.append(entry)
        if is_me:
            me_payload = entry
        else:
            opponent_payload = entry

    round_payload: dict[str, Any] | None = None
    reveal_payload: dict[str, Any] | None = None

    if status in ("question_active", "reveal"):
        round_row = conn.execute(
            """
            SELECT question_id, options_order_json, started_at_ms, deadline_ms, revealed_at_ms
            FROM match_rounds
            WHERE match_id = ? AND round_number = ?
            """,
            (match_id, current_round),
        ).fetchone()
        options_order = json.loads(round_row["options_order_json"])
        public_q = question_bank.project_public_question(
            round_row["question_id"], options_order
        )
        my_ans = answers_by_player.get(viewer_player_id)

        round_payload = {
            "round_number": current_round,
            "total_rounds": QUESTIONS_PER_MATCH,
            "question": public_q,
            "started_at_ms": round_row["started_at_ms"],
            "deadline_ms": round_row["deadline_ms"],
            "my_answer_locked": my_ans is not None,
            "my_selected_option": int(my_ans["selected_option"]) if my_ans is not None else None,
            "opponent_answered": opponent_payload["has_answered"] if opponent_payload else False,
        }

        if status == "reveal":
            q_full = question_bank.get(round_row["question_id"])
            correct_opt = question_bank.correct_display_index(
                round_row["question_id"], options_order
            )
            opp_ans = (
                answers_by_player.get(opponent_payload["player_id"])
                if opponent_payload is not None
                else None
            )
            reveal_payload = {
                "correct_option": correct_opt,
                "explanation": q_full["explanation"],
                "my_is_correct": bool(my_ans["is_correct"]) if my_ans is not None else False,
                "my_points_awarded": int(my_ans["points_awarded"]) if my_ans is not None else 0,
                "opponent_selected_option": (
                    int(opp_ans["selected_option"]) if opp_ans is not None else None
                ),
                "opponent_is_correct": bool(opp_ans["is_correct"]) if opp_ans is not None else False,
                "opponent_points_awarded": (
                    int(opp_ans["points_awarded"]) if opp_ans is not None else 0
                ),
            }

    return {
        "match_id": match_id,
        "topic": {
            "id": topic["id"],
            "name": topic["name"],
            "accent": topic["accent"],
        },
        "mode": match["mode"],
        "room_code": match["room_code"],
        "status": status,
        "end_reason": match["end_reason"],
        "winner_player_id": match["winner_player_id"],
        "current_round": current_round,
        "total_rounds": QUESTIONS_PER_MATCH,
        "server_time_ms": now_ms,
        "phase_started_at_ms": int(match["phase_started_at_ms"]),
        "phase_deadline_ms": int(match["phase_deadline_ms"]),
        "state_version": int(match["state_version"]),
        "participants": serialized_participants,
        "me": me_payload,
        "opponent": opponent_payload,
        "round": round_payload,
        "reveal": reveal_payload,
        "xp_rule_note": (
            "Practice matches are unranked and award 0 category XP."
            if match["mode"] == "practice"
            else (
                "Canceled or forfeited matches award 0 category XP."
                if status in ("canceled",) or (status == "finished" and match["end_reason"] != "completed")
                else None
            )
        ),
    }


def get_match_results(
    conn: sqlite3.Connection,
    match_id: str,
    viewer_player_id: str,
    question_bank: QuestionBank,
    now_ms: int,
) -> dict[str, Any]:
    """Advance match if overdue and return complete results + 7-question answer review."""
    def _tx(tx):
        match = _load_match(tx, match_id)
        participants = _load_participants(tx, match_id)
        _assert_participant(participants, viewer_player_id)
        if match["status"] in ACTIVE_MATCH_STATUSES:
            match = advance_match(tx, match_id, now_ms)

        state = serialize_match_state(
            tx, match_id, viewer_player_id, question_bank, now_ms
        )

        if match["status"] in ACTIVE_MATCH_STATUSES:
            state["pending"] = True
            state["review"] = []
            state["topic_progress"] = get_topic_with_progress(
                tx, match["topic_id"], viewer_player_id
            )
            return state

        rounds = tx.execute(
            """
            SELECT round_number, question_id, options_order_json
            FROM match_rounds
            WHERE match_id = ?
            ORDER BY round_number ASC
            """,
            (match_id,),
        ).fetchall()
        all_answers = tx.execute(
            """
            SELECT round_number, player_id, selected_option, is_correct, points_awarded
            FROM match_answers
            WHERE match_id = ?
            """,
            (match_id,),
        ).fetchall()

        ans_map: dict[tuple[int, str], sqlite3.Row] = {
            (int(r["round_number"]), r["player_id"]): r for r in all_answers
        }
        opp_id = state["opponent"]["player_id"] if state["opponent"] else None

        review: list[dict[str, Any]] = []
        for r in rounds:
            rn = int(r["round_number"])
            options_order = json.loads(r["options_order_json"])
            q_full = question_bank.get(r["question_id"])
            public_q = question_bank.project_public_question(
                r["question_id"], options_order
            )
            correct_opt = question_bank.correct_display_index(
                r["question_id"], options_order
            )
            my_ans = ans_map.get((rn, viewer_player_id))
            opp_ans = ans_map.get((rn, opp_id)) if opp_id else None

            review.append(
                {
                    "round_number": rn,
                    "question_id": q_full["id"],
                    "prompt": public_q["prompt"],
                    "options": public_q["options"],
                    "correct_option": correct_opt,
                    "explanation": q_full["explanation"],
                    "source": q_full["source"],
                    "my_selected_option": (
                        int(my_ans["selected_option"]) if my_ans is not None else None
                    ),
                    "my_is_correct": bool(my_ans["is_correct"]) if my_ans is not None else False,
                    "my_points_awarded": int(my_ans["points_awarded"]) if my_ans is not None else 0,
                    "opponent_selected_option": (
                        int(opp_ans["selected_option"]) if opp_ans is not None else None
                    ),
                    "opponent_is_correct": (
                        bool(opp_ans["is_correct"]) if opp_ans is not None else False
                    ),
                    "opponent_points_awarded": (
                        int(opp_ans["points_awarded"]) if opp_ans is not None else 0
                    ),
                }
            )

        state["pending"] = False
        state["review"] = review
        state["topic_progress"] = get_topic_with_progress(
            tx, match["topic_id"], viewer_player_id
        )
        after_xp = int(state["topic_progress"]["xp"])
        earned_xp = int(state["me"]["xp_earned"] or 0)
        before_xp = max(0, after_xp - earned_xp)
        prev_tier = (
            tier_for_xp(before_xp)
            if earned_xp > 0
            else state["topic_progress"]["tier"]
        )
        state["previous_tier"] = prev_tier
        state["tier_promoted"] = bool(
            match["mode"] != "practice"
            and match["end_reason"] == "completed"
            and earned_xp > 0
            and prev_tier["id"] != state["topic_progress"]["tier"]["id"]
        )
        state["opponent_topic_progress"] = (
            get_topic_with_progress(tx, match["topic_id"], opp_id)
            if opp_id
            else None
        )
        return state

    return run_in_write_tx(conn, _tx)


def cleanup_unfinished_on_startup(conn: sqlite3.Connection, now_ms: int) -> dict[str, int]:
    """Explicit server-startup cleanup: clear ephemeral queues, expire rooms, cancel unfinished matches."""
    def _tx(tx):
        q_deleted = tx.execute("DELETE FROM queue_tickets").rowcount
        r_expired = tx.execute(
            """
            UPDATE rooms
            SET status = 'expired', updated_at_ms = ?
            WHERE status = 'waiting'
            """,
            (now_ms,),
        ).rowcount

        unfinished = tx.execute(
            """
            SELECT id
            FROM matches
            WHERE status IN ('countdown', 'question_active', 'reveal')
            """
        ).fetchall()

        canceled_matches = 0
        for row in unfinished:
            mid = row["id"]
            participants = _load_participants(tx, mid)
            totals = _recompute_total_scores(tx, mid, participants)
            tx.execute(
                """
                UPDATE matches
                SET status = 'canceled',
                    end_reason = 'server_restart',
                    winner_player_id = NULL,
                    xp_awarded = 0,
                    finished_at_ms = ?,
                    state_version = state_version + 1
                WHERE id = ?
                """,
                (now_ms, mid),
            )
            for p in participants:
                tx.execute(
                    """
                    UPDATE match_participants
                    SET score = ?, connected = 0, xp_earned = 0, result = 'canceled'
                    WHERE match_id = ? AND player_id = ?
                    """,
                    (totals[p["player_id"]], mid, p["player_id"]),
                )
            canceled_matches += 1

        return {
            "queue_tickets_cleared": int(q_deleted),
            "rooms_expired": int(r_expired),
            "matches_canceled": canceled_matches,
        }

    return run_in_write_tx(conn, _tx)
